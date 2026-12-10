"""uat agent adapter.

Runs the uat CLI (github.com/4fuu/uri-agent, UAT runtime) as the agent and lets
it reach the benchmark through a uat MCP server entry. uat exposes MCP servers
as native modules inside ``code_exec``, so the game tools stay behind
``balatro.<tool>(args)`` and the agent reads ``balatro://`` resources with
``balatro.resources.get``.

A caller-supplied configuration directory (``--client-config``) is copied into
a private config directory; ``models.json`` is never read or rewritten. The
adapter only merges the ``balatro`` entry into ``mcp.json``, because wiring uat
to the game server is the adapter's job, not the caller's.

Without a supplied configuration, a one-model catalog is generated from the
environment:

``BALATRO_BENCH_UAT_BIN``       path to the ``uat`` executable (default: ``uat``)
``BALATRO_BENCH_UAT_PROVIDER``  provider id (required without a config; with a
                                config, selects a model together with _MODEL)
``BALATRO_BENCH_UAT_MODEL``     model id
``BALATRO_BENCH_UAT_BASE_URL``  API base URL for a custom endpoint
``BALATRO_BENCH_UAT_API_KEY``   one-off key, passed through the ``UAT_API_KEY``
                                environment variable so it never appears in a
                                config file or a command line
``BALATRO_BENCH_UAT_THINKING``  thinking level (default: ``max``)
``BALATRO_BENCH_UAT_TIMEOUT``   seconds before the run is abandoned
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

SERVER_NAME = "balatro"
SERVER_DESCRIPTION = (
    "The Balatro table. Play the night by calling its balatro_* tools "
    "(via code_exec) and reading balatro:// resources; read balatro://turn "
    "before every move."
)


class UatConfigError(RuntimeError):
    """The adapter is missing the environment it needs to start uat."""


def _required(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        raise UatConfigError(
            f"{name} is required for the uat adapter; set it in the environment"
        )
    return value


def _optional(name: str, default: str = "") -> str:
    return os.environ.get(name, "").strip() or default


def _api_key() -> str:
    direct = _optional("BALATRO_BENCH_UAT_API_KEY")
    if direct:
        return direct
    env_name = _optional("BALATRO_BENCH_UAT_API_KEY_ENV")
    if not env_name:
        return ""
    value = os.environ.get(env_name, "").strip()
    if not value:
        raise UatConfigError(
            f"the key variable {env_name} named by the config is not set in the environment"
        )
    return value


def _write_models_json(config_dir: Path) -> None:
    """Convenience mode only: the shipped catalog, with our transport on top.

    The entries come from models.dev / pi.dev (see docker/clients/uat/models.json);
    the adapter never invents model metadata. Only the base URL is ours.
    """
    catalog_path = Path(__file__).resolve().parents[2] / "docker" / "clients" / "uat" / "models.json"
    catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
    base_url = _optional("BALATRO_BENCH_UAT_BASE_URL")
    if base_url:
        catalog["providers"]["bench"]["baseUrl"] = base_url
    (config_dir / "models.json").write_text(json.dumps(catalog, indent=2) + "\n", encoding="utf-8")


def _prepare_config_dir(
    root: Path,
    supplied: Path | None,
    server_command: Sequence[str],
    env: Mapping[str, str],
    cwd: Path,
) -> Path:
    """Build uat's private config directory for one run.

    A supplied configuration is copied in untouched. The only file the adapter
    edits is ``mcp.json``: the ``balatro`` entry is merged in, keeping any other
    servers the caller configured.
    """
    config_dir = root / "uat-config"
    if supplied is not None:
        shutil.copytree(supplied, config_dir)
    else:
        config_dir.mkdir(parents=True)
        _write_models_json(config_dir)

    server_url = _optional("BALATRO_BENCH_SERVER_URL")
    if server_url:
        bench_entry: dict[str, Any] = {
            "description": SERVER_DESCRIPTION,
            "transport": "streamable-http",
            "url": server_url,
        }
    else:
        command, *arguments = (str(part) for part in server_command)
        bench_entry = {
            "description": SERVER_DESCRIPTION,
            "transport": "stdio",
            "command": command,
            "args": arguments,
            "environment": {str(key): str(key) for key in env},
        }
        (config_dir / "environment.json").write_text(
            json.dumps({str(key): str(value) for key, value in env.items()}, indent=2) + "\n",
            encoding="utf-8",
        )

    mcp_path = config_dir / "mcp.json"
    mcp: dict[str, Any] = {}
    if mcp_path.exists():
        mcp = json.loads(mcp_path.read_text(encoding="utf-8"))
    servers = mcp.setdefault("servers", {})
    servers[SERVER_NAME] = bench_entry
    mcp_path.write_text(json.dumps(mcp, indent=2) + "\n", encoding="utf-8")
    return config_dir


def _events(stdout: str) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []
    for line in stdout.splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            events.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return events


def _collect(events: Sequence[Mapping[str, Any]]) -> tuple[str, list[dict[str, Any]], dict[str, Any]]:
    """Pull the final text, the game tool calls, and the usage out of uat's events."""
    final_text = ""
    tool_calls: list[dict[str, Any]] = []
    failed: dict[str, bool] = {}
    usage = {"input": 0, "output": 0, "cacheRead": 0, "cacheWrite": 0, "totalTokens": 0}

    for event in events:
        kind = event.get("kind")
        if kind == "assistant_text":
            if event.get("text"):
                final_text = str(event["text"])
        elif kind == "tool_result":
            failed[str(event.get("call_id"))] = bool(event.get("failed"))
        elif kind == "usage":
            usage["input"] += int(event.get("input") or 0)
            usage["output"] += int(event.get("output") or 0)
            usage["cacheRead"] += int(event.get("cache_read") or 0)
            usage["cacheWrite"] += int(event.get("cache_write") or 0)
            usage["totalTokens"] += int(event.get("total") or 0)

    for event in events:
        if event.get("kind") != "tool_call":
            continue
        name = str(event.get("name", ""))
        if name != "code_exec" and not name.startswith("balatro"):
            continue
        arguments = event.get("arguments")
        tool_calls.append(
            {
                "name": name,
                "arguments": arguments if isinstance(arguments, dict) else {},
                "ok": not failed.get(str(event.get("call_id")), False),
            }
        )
    return final_text, tool_calls, usage


class UatClient:
    """The uat CLI, driven once per benchmark run."""

    name = "uat"
    description = "uat agent CLI (4fuu/uri-agent UAT runtime) over its MCP code_exec modules"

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

        binary = _optional("BALATRO_BENCH_UAT_BIN", "uat")
        thinking = _optional("BALATRO_BENCH_UAT_THINKING", "max")
        timeout_raw = _optional("BALATRO_BENCH_UAT_TIMEOUT", "3600")
        try:
            timeout = float(timeout_raw)
        except ValueError:
            return Transcript(error=f"BALATRO_BENCH_UAT_TIMEOUT is not a number: {timeout_raw!r}")

        supplied = client_config
        if supplied is not None and not supplied.is_dir():
            return Transcript(error=f"uat configuration directory not found: {supplied}")

        with tempfile.TemporaryDirectory(prefix="balatro-bench-uat-") as root:
            try:
                config_dir = _prepare_config_dir(Path(root), supplied, server_command, env, cwd)
            except (ValueError, OSError) as exc:
                return Transcript(error=f"could not prepare uat's config directory: {exc}")

            child_env = dict(os.environ)
            child_env["UAT_CONFIG_DIR"] = str(config_dir)
            child_env["UAT_OFFLINE"] = "1"
            child_env["UAT_THINKING"] = thinking

            argv = [binary, "--offline", "--jsonl", "-x", prompt]
            model = _optional("BALATRO_BENCH_UAT_MODEL")
            if model:
                argv += ["--provider", _optional("BALATRO_BENCH_UAT_PROVIDER", "bench"), "--model", model]
            if supplied is None:
                child_env["UAT_API_KEY"] = _api_key()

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
                    error=f"uat executable not found: {binary!r}; set BALATRO_BENCH_UAT_BIN"
                )
            except subprocess.TimeoutExpired:
                return Transcript(error=f"uat did not finish within {timeout:.0f}s")

            events = _events(completed.stdout)
            final_text, tool_calls, usage = _collect(events)
            error: str | None = None
            if completed.returncode != 0:
                tail = (completed.stderr or completed.stdout or "").strip()[-800:]
                error = f"uat exited {completed.returncode}: {tail}"
            return Transcript(
                final_text=final_text,
                tool_calls=tool_calls,
                error=error,
                usage=usage,
                raw_events=events,
            )


register_adapter("uat", UatClient)
