"""dimcode (dima) agent adapter.

Runs the dimcode CLI as the agent and lets it reach the benchmark through an
MCP server entry added with ``dim mcp add-json``. dimcode stable keeps its
sessions in a v2 SQLite store under ``$HOME/.dimcode/v2``, which cairn's
DimAgent adapter reads, so earlier nights stay queryable when the home persists.

The model connection is a provider added from the environment:

``BALATRO_BENCH_DIMA_BIN``        path to the ``dim`` executable (default: ``dim``)
``BALATRO_BENCH_DIMA_MODEL``      model id
``BALATRO_BENCH_DIMA_BASE_URL``   API base URL for a custom endpoint
``BALATRO_BENCH_DIMA_API_KEY``    one-off key, passed to ``dim provider add``
``BALATRO_BENCH_DIMA_EFFORT``     reasoning effort, only when set: some providers
                                 reject an explicit effort and already default
                                 to their maximum
``BALATRO_BENCH_DIMA_TIMEOUT``    seconds before the run is abandoned
``BALATRO_BENCH_DIMA_HOME``       private product home (default: a temp directory)

A caller-supplied configuration directory (``--client-config``) is copied into
that home untouched; the adapter only adds the provider and the MCP entry.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Mapping, Sequence

from .clients import Transcript, register_adapter

SERVER_KEY = "balatro-bench"


class DimaConfigError(RuntimeError):
    """The adapter is missing the environment it needs to start dimcode."""


def _required(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        raise DimaConfigError(f"{name} is required for the dima adapter; set it in the environment")
    return value


def _optional(name: str, default: str = "") -> str:
    return os.environ.get(name, "").strip() or default


def _quiet(argv: Sequence[str], cwd: Path, env: Mapping[str, str]) -> None:
    subprocess.run(
        list(argv), cwd=str(cwd), env=dict(env), capture_output=True, text=True, check=False
    )


def _prepare_home(
    root: Path,
    supplied: Path | None,
    server_command: Sequence[str],
    env: Mapping[str, str],
    cwd: Path,
    binary: str,
    model: str,
    base_url: str,
    api_key: str,
) -> Path:
    home = root / "dima-home"
    if supplied is not None:
        shutil.copytree(supplied, home)
    else:
        home.mkdir(parents=True)
    home.chmod(0o700)
    child_env = {**os.environ, **env, "HOME": str(home)}

    _quiet(
        [binary, "provider", "add", "bench", "--api-key", api_key, "--base-url", base_url,
         "--model", model, "--adapter", "openai"],
        cwd, child_env,
    )
    _quiet([binary, "provider", "enable", "bench"], cwd, child_env)

    server_url = _optional("BALATRO_BENCH_SERVER_URL")
    if server_url:
        entry: dict[str, Any] = {"type": "http", "url": server_url}
    else:
        command, *arguments = (str(part) for part in server_command)
        entry = {
            "command": command,
            "args": arguments,
            "env": {str(key): str(value) for key, value in env.items()},
            "cwd": str(cwd),
        }
    _quiet([binary, "mcp", "add-json", SERVER_KEY, json.dumps(entry)], cwd, child_env)
    _quiet([binary, "mcp", "toggle", SERVER_KEY, "--enabled", "true"], cwd, child_env)
    return home


def _events(stdout: str) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []
    for line in stdout.splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            parsed = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(parsed, dict):
            events.append(parsed)
    return events


def _collect(events: list[dict[str, Any]]) -> tuple[str, list[dict[str, Any]], dict[str, Any]]:
    """Read the client's JSON stream: every tool call, its text, and its usage.

    dimcode reaches MCP tools through its codemode tool, so the game calls appear
    inside codemode scripts; the server's own event log remains the authority.
    """
    text_parts: list[str] = []
    usage: dict[str, Any] = {}
    calls: dict[str, dict[str, Any]] = {}
    order: list[str] = []
    for envelope in events:
        if envelope.get("method") != "session.event":
            continue
        event = (envelope.get("params") or {}).get("event") or {}
        data = event.get("data") or {}
        kind, name = event.get("type"), event.get("name")
        if kind == "model" and name == "usage" and isinstance(data.get("usage"), Mapping):
            usage = dict(data["usage"])
        elif kind == "step" and name == "text" and isinstance(data.get("delta"), str):
            text_parts.append(data["delta"])
        elif kind == "step" and name == "tool-use":
            call = data.get("call") or {}
            call_id = str(call.get("id") or len(order))
            calls[call_id] = {
                "name": call.get("name", ""),
                "arguments": call.get("input") if isinstance(call.get("input"), dict) else {},
                "ok": True,
            }
            order.append(call_id)
        elif kind == "step" and name == "tool-result":
            for result in data.get("results") or []:
                call_id = str(result.get("call_id") or "")
                if call_id in calls:
                    payload = result.get("result") or {}
                    calls[call_id]["ok"] = not bool(
                        result.get("isError") or payload.get("isError")
                    )
    return "".join(text_parts), [calls[key] for key in order], usage


class DimaClient:
    """The dimcode CLI, driven once per benchmark run."""

    name = "dima"
    description = "dimcode agent CLI (dimcode stable, v2 session store) over its MCP client"

    def run(
        self,
        server_command: Sequence[str],
        env: Mapping[str, str],
        cwd: Path,
        prompt: str,
        client_config: Path | None = None,
    ) -> Transcript:
        if not server_command:
            return Transcript(error="server_command must not be empty")

        binary = _optional("BALATRO_BENCH_DIMA_BIN", "dim")
        timeout_raw = _optional("BALATRO_BENCH_DIMA_TIMEOUT", "3600")
        try:
            timeout = float(timeout_raw)
        except ValueError:
            return Transcript(error=f"BALATRO_BENCH_DIMA_TIMEOUT is not a number: {timeout_raw!r}")

        try:
            model = _required("BALATRO_BENCH_DIMA_MODEL")
            base_url = _required("BALATRO_BENCH_DIMA_BASE_URL")
            api_key = _required("BALATRO_BENCH_DIMA_API_KEY")
        except DimaConfigError as exc:
            return Transcript(error=str(exc))

        supplied = client_config or (
            Path(_optional("BALATRO_BENCH_DIMA_HOME"))
            if _optional("BALATRO_BENCH_DIMA_HOME")
            else None
        )
        if supplied is not None and not supplied.is_dir():
            return Transcript(error=f"dima configuration directory not found: {supplied}")

        with tempfile.TemporaryDirectory(prefix="balatro-bench-dima-") as root:
            try:
                home = _prepare_home(
                    Path(root), supplied, server_command, env, cwd, binary, model, base_url, api_key
                )
            except (ValueError, OSError) as exc:
                return Transcript(error=f"could not prepare dima's home: {exc}")

            child_env = {**os.environ, "HOME": str(home)}
            argv = [
                binary,
                "exec",
                "--provider", "bench",
                "--model", model,
                "--permission", "full-access",
                "--json",
            ]
            effort = _optional("BALATRO_BENCH_DIMA_EFFORT")
            if effort:
                argv += ["--effort", effort]
            argv.append(prompt)

            try:
                completed = subprocess.run(
                    argv,
                    cwd=str(cwd),
                    env=child_env,
                    capture_output=True,
                    text=True,
                    timeout=timeout,
                    check=False,
                )
            except FileNotFoundError:
                return Transcript(
                    error=f"dimcode executable not found: {binary!r}; set BALATRO_BENCH_DIMA_BIN"
                )
            except subprocess.TimeoutExpired:
                return Transcript(error=f"dima did not finish within {timeout:.0f}s")

            events = _events(completed.stdout)
            final_text, tool_calls, usage = _collect(events)
            error: str | None = None
            if completed.returncode != 0:
                tail = (completed.stderr or completed.stdout or "").strip()[-800:]
                error = f"dima exited {completed.returncode}: {tail}"
            return Transcript(
                final_text=final_text,
                tool_calls=tool_calls,
                error=error,
                usage=usage,
                raw_events=events,
            )


register_adapter("dima", DimaClient)
