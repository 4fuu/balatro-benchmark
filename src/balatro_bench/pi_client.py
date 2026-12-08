"""pi agent adapter.

Runs the pi CLI (``@earendil-works/pi-coding-agent``) as the agent and lets it
reach the benchmark through a pi MCP server entry. pi keeps its default
``codemode`` exposure, so the game tools stay behind its ``codemode`` tool and
the agent reads ``balatro://`` resources with ``read_mcp_resource``.

Everything about the model comes from the environment, never from code:

``BALATRO_BENCH_PI_BIN``       path to the ``pi`` executable (default: ``pi``)
``BALATRO_BENCH_PI_PROVIDER``  provider id, required
``BALATRO_BENCH_PI_MODEL``     model id, required
``BALATRO_BENCH_PI_BASE_URL``  API base URL for a custom endpoint
``BALATRO_BENCH_PI_API``       API shape (default: ``openai-completions``)
``BALATRO_BENCH_PI_API_KEY``   one-off key, passed through ``models.json`` as
                               ``$BALATRO_BENCH_PI_API_KEY`` so it never
                               appears in a config file or a command line
``BALATRO_BENCH_PI_THINKING``  thinking level (default: ``high``)
``BALATRO_BENCH_PI_TIMEOUT``   seconds before the run is abandoned
"""

from __future__ import annotations

import json
import os
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Mapping, Sequence

from .clients import Transcript, register_adapter

SERVER_NAME = "balatro-bench"
SERVER_KEY = "balatro-bench"
TOOL_PREFIX = f"mcp__{SERVER_KEY}__"
RESOURCE_TOOLS = frozenset({"read_mcp_resource", "list_mcp_resources", "list_mcp_resource_templates"})


class PiConfigError(RuntimeError):
    """The adapter is missing the environment it needs to start pi."""


def _required(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        raise PiConfigError(
            f"{name} is required for the pi adapter; set it in the environment"
        )
    return value


def _optional(name: str, default: str = "") -> str:
    return os.environ.get(name, "").strip() or default


def _api_key() -> str:
    """The key, read from the variable the config names.

    A config file names the variable and never holds the key itself, so this is
    the one place the value is read.
    """
    direct = _optional("BALATRO_BENCH_PI_API_KEY")
    if direct:
        return direct
    env_name = _optional("BALATRO_BENCH_PI_API_KEY_ENV")
    if not env_name:
        return ""
    value = os.environ.get(env_name, "").strip()
    if not value:
        raise PiConfigError(
            f"the key variable {env_name} named by the config is not set in the environment"
        )
    return value


def _write_agent_dir(root: Path, server_command: Sequence[str], env: Mapping[str, str], cwd: Path) -> Path:
    """Write pi's MCP entry into a private agent directory.

    The model catalog is not written here: when a caller supplies pi's own
    configuration directory, that directory is used as it is, so ``models.json``
    stays exactly what the caller wrote.
    """
    agent_dir = root / "pi-agent"
    agent_dir.mkdir(parents=True, exist_ok=True)

    # In the container setup the game server is a separate service reached by
    # URL, so nothing about how it was launched reaches the agent.
    server_url = _optional("BALATRO_BENCH_SERVER_URL")
    if server_url:
        mcp_entry = {"mcpServers": {SERVER_KEY: {"url": server_url}}}
    else:
        command, *arguments = (str(part) for part in server_command)
        server_env = {str(key): str(value) for key, value in env.items()}
        mcp_entry = {
            "mcpServers": {
                SERVER_KEY: {
                    "command": command,
                    "args": arguments,
                    "env": server_env,
                    "cwd": str(cwd),
                }
            }
        }
    (agent_dir / "mcp.json").write_text(json.dumps(mcp_entry, indent=2) + "\n", encoding="utf-8")
    return agent_dir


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
    """Pull the final text, the game tool calls, and the usage out of pi's event stream."""
    final_text = ""
    tool_calls: list[dict[str, Any]] = []
    usage: dict[str, Any] = {}

    for event in events:
        kind = event.get("type")
        if kind == "message_end":
            message = event.get("message") or {}
            for block in message.get("content") or []:
                if block.get("type") == "text" and block.get("text"):
                    final_text = str(block["text"])
            if isinstance(message.get("usage"), Mapping):
                usage = dict(message["usage"])
        elif kind == "agent_end":
            for message in event.get("messages") or []:
                if message.get("role") != "assistant":
                    continue
                for block in message.get("content") or []:
                    if block.get("type") == "toolCall":
                        name = str(block.get("name", ""))
                        arguments = block.get("arguments")
                        if name.startswith(TOOL_PREFIX) or name in RESOURCE_TOOLS:
                            tool_calls.append(
                                {
                                    "name": name,
                                    "arguments": arguments if isinstance(arguments, dict) else {},
                                    "ok": True,
                                }
                            )
    return final_text, tool_calls, usage


class PiClient:
    """The pi CLI, driven once per benchmark run."""

    name = "pi"
    description = "pi agent CLI (@earendil-works/pi-coding-agent) over its MCP codemode"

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

        binary = _optional("BALATRO_BENCH_PI_BIN", "pi")
        thinking = _optional("BALATRO_BENCH_PI_THINKING", "high")
        timeout_raw = _optional("BALATRO_BENCH_PI_TIMEOUT", "3600")
        try:
            timeout = float(timeout_raw)
        except ValueError:
            return Transcript(error=f"BALATRO_BENCH_PI_TIMEOUT is not a number: {timeout_raw!r}")

        # A caller-supplied pi configuration directory is used as it is. Its
        # models.json names the provider, the model, the endpoint and the key
        # variable; none of that is parsed or rewritten here.
        supplied = client_config or (
            Path(_optional("BALATRO_BENCH_PI_AGENT_DIR")) if _optional("BALATRO_BENCH_PI_AGENT_DIR") else None
        )
        if supplied is not None and not supplied.is_dir():
            return Transcript(error=f"pi configuration directory not found: {supplied}")

        with tempfile.TemporaryDirectory(prefix="balatro-bench-pi-") as root:
            if supplied is not None:
                agent_dir = supplied
            else:
                agent_dir = _write_agent_dir(Path(root), server_command, env, cwd)

            child_env = dict(os.environ)

            argv = [
                binary,
                "--print",
                "--mode", "json",
                "--no-session",
                "--agent-dir", str(agent_dir),
                "--no-skills",
                "--no-prompt-templates",
                "--no-themes",
                "--no-extensions",
                "--approve",
            ]
            if thinking:
                argv += ["--thinking", thinking]

            # With a supplied config the model is whatever models.json offers, so
            # pi is left to choose it; the flags are only for a generated config.
            if supplied is None:
                provider = _required("BALATRO_BENCH_PI_PROVIDER")
                model = _required("BALATRO_BENCH_PI_MODEL")
                child_env["BALATRO_BENCH_PI_API_KEY"] = _api_key()
                argv += ["--provider", provider, "--model", model]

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
                    error=f"pi executable not found: {binary!r}; set BALATRO_BENCH_PI_BIN"
                )
            except subprocess.TimeoutExpired:
                return Transcript(error=f"pi did not finish within {timeout:.0f}s")

            events = _events(completed.stdout)
            final_text, tool_calls, usage = _collect(events)
            error: str | None = None
            if completed.returncode != 0:
                tail = (completed.stderr or completed.stdout or "").strip()[-800:]
                error = f"pi exited {completed.returncode}: {tail}"
            return Transcript(
                final_text=final_text,
                tool_calls=tool_calls,
                error=error,
                usage=usage,
                raw_events=events,
            )


register_adapter("pi", PiClient)
