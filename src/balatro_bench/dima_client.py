"""dimcode (dima) agent adapter.

Runs the dima CLI as the agent and lets it reach the benchmark through a
standard MCP server entry imported with ``dima mcp import``. dima declares MCP
tools to the model directly, so no codemode indirection is needed.

The model connection is dima's development profile, which is entirely
environment-driven:

``BALATRO_BENCH_DIMA_BIN``        path to the ``dima`` executable (default: ``dima``)
``BALATRO_BENCH_DIMA_MODEL``      model id, passed as ``DIM_MODEL``
``BALATRO_BENCH_DIMA_BASE_URL``   API base URL, passed as ``DIM_BASE_URL``
``BALATRO_BENCH_DIMA_API_FORMAT`` wire protocol (default: ``openai-chat``)
``BALATRO_BENCH_DIMA_API_KEY``    one-off key, passed as ``DIM_API_KEY``
``BALATRO_BENCH_DIMA_EFFORT``     reasoning effort, passed as ``DIM_EFFORT_LEVEL``
``BALATRO_BENCH_DIMA_TIMEOUT``    seconds before the run is abandoned
``BALATRO_BENCH_DIMA_HOME``       private product home (default: a temp directory)

A caller-supplied configuration directory (``--client-config``) is copied into
that home untouched; the adapter only imports the ``balatro-bench`` MCP entry.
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
    """The adapter is missing the environment it needs to start dima."""


def _required(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        raise DimaConfigError(f"{name} is required for the dima adapter; set it in the environment")
    return value


def _optional(name: str, default: str = "") -> str:
    return os.environ.get(name, "").strip() or default


def _prepare_home(
    root: Path,
    supplied: Path | None,
    server_command: Sequence[str],
    env: Mapping[str, str],
    cwd: Path,
    binary: str,
) -> Path:
    home = root / "dima-home"
    if supplied is not None:
        shutil.copytree(supplied, home)
    else:
        home.mkdir(parents=True)
    home.chmod(0o700)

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
    document = home / "balatro-mcp.json"
    document.write_text(
        json.dumps({"mcpServers": {SERVER_KEY: entry}}, indent=2) + "\n", encoding="utf-8"
    )
    imported = subprocess.run(
        [binary, "--home", str(home), "mcp", "import", str(document), "--yes", "--source", "user"],
        cwd=str(cwd),
        capture_output=True,
        text=True,
        check=False,
    )
    if imported.returncode != 0:
        tail = (imported.stderr or imported.stdout or "").strip()[-400:]
        raise DimaConfigError(f"dima mcp import failed: {tail}")
    enabled = subprocess.run(
        [binary, "--home", str(home), "mcp", "enable", SERVER_KEY, "--source", "user"],
        cwd=str(cwd),
        capture_output=True,
        text=True,
        check=False,
    )
    if enabled.returncode != 0:
        tail = (enabled.stderr or enabled.stdout or "").strip()[-400:]
        raise DimaConfigError(f"dima mcp enable failed: {tail}")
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
    """Read dima's JSON-RPC stream: every tool call, its text, and its usage.

    dima reaches MCP tools through its codemode tool, so the game calls appear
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
    """The dima CLI, driven once per benchmark run."""

    name = "dima"
    description = "dimcode agent CLI (dimcode-alpha) over its MCP client"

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

        binary = _optional("BALATRO_BENCH_DIMA_BIN", "dima")
        timeout_raw = _optional("BALATRO_BENCH_DIMA_TIMEOUT", "3600")
        try:
            timeout = float(timeout_raw)
        except ValueError:
            return Transcript(error=f"BALATRO_BENCH_DIMA_TIMEOUT is not a number: {timeout_raw!r}")

        supplied = client_config or (
            Path(_optional("BALATRO_BENCH_DIMA_HOME"))
            if _optional("BALATRO_BENCH_DIMA_HOME")
            else None
        )
        if supplied is not None and not supplied.is_dir():
            return Transcript(error=f"dima configuration directory not found: {supplied}")

        with tempfile.TemporaryDirectory(prefix="balatro-bench-dima-") as root:
            try:
                home = _prepare_home(Path(root), supplied, server_command, env, cwd, binary)
            except (DimaConfigError, ValueError, OSError) as exc:
                return Transcript(error=f"could not prepare dima's home: {exc}")

            child_env = dict(os.environ)
            try:
                child_env["DIM_MODEL"] = _required("BALATRO_BENCH_DIMA_MODEL")
                child_env["DIM_BASE_URL"] = _required("BALATRO_BENCH_DIMA_BASE_URL")
                child_env["DIM_API_KEY"] = _required("BALATRO_BENCH_DIMA_API_KEY")
            except DimaConfigError as exc:
                return Transcript(error=str(exc))
            child_env["DIM_API_FORMAT"] = _optional("BALATRO_BENCH_DIMA_API_FORMAT", "openai-chat")
            child_env["DIM_MAX_CONTEXT_TOKENS"] = _optional(
                "BALATRO_BENCH_DIMA_MAX_CONTEXT_TOKENS", "131072"
            )
            child_env["DIM_MAX_OUTPUT_TOKENS"] = _optional(
                "BALATRO_BENCH_DIMA_MAX_OUTPUT_TOKENS", "16384"
            )
            effort = _optional("BALATRO_BENCH_DIMA_EFFORT")
            if effort:
                child_env["DIM_EFFORT_LEVEL"] = effort

            argv = [
                binary,
                "--home", str(home),
                "--json",
                "exec",
                "-p", prompt,
                "--permission", "full-access",
            ]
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
                    error=f"dima executable not found: {binary!r}; set BALATRO_BENCH_DIMA_BIN"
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
