"""pi agent adapter.

Runs the pi CLI (``@earendil-works/pi-coding-agent``) as the agent and lets it
reach the benchmark through a pi MCP server entry. pi keeps its default
``codemode`` exposure, so the server's long ``mcp__balatro__*`` names are never
declared to the model; the table extension in ``docker/clients/pi/extension``
is what the model calls, and it reaches the server tools underneath.

A caller-supplied configuration directory (``--client-config``) is copied into
a private agent directory; ``models.json`` is never read or rewritten. The
adapter only merges the ``balatro`` entry into ``mcp.json``, because
wiring pi to the game server is the adapter's job, not the caller's.

Without a supplied configuration, a one-model catalog is generated from the
environment:

``BALATRO_BENCH_PI_BIN``       path to the ``pi`` executable (default: ``pi``)
``BALATRO_BENCH_PI_PROVIDER``  provider id (default: ``bench``)
``BALATRO_BENCH_PI_MODEL``     model id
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
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping, Sequence

from .clients import Transcript, register_adapter

SERVER_NAME = "balatro"
SERVER_KEY = "balatro"
# The names the table extension registers. Nested calls to the server's own
# tools and resource reads are not model decisions and are not counted.
TABLE_TOOLS = frozenset({
    "select_blind", "skip_blind", "play_hand", "discard_hand", "sort_hand",
    "reorder_hand", "reorder_jokers", "cash_out", "next_round", "buy_card",
    "buy_and_use", "redeem_voucher", "open_booster", "reroll_shop",
    "reroll_boss", "sell_card", "use_consumable", "pick_pack_card", "skip_pack",
})
TABLE_READ_TOOLS = frozenset({
    "table_state", "read_hand", "read_jokers", "read_consumables", "read_shop",
    "read_pack", "read_deck", "read_ante", "read_run", "wiki_search",
    "read_wiki", "read_wiki_index",
})

#: pi's JSON mode exits 0 for a failed or aborted response, so the exit status
#: alone cannot tell a voluntary stop from a provider failure. These statuses
#: classify the transcript instead.
AGENT_EXIT = "agent_exit"
PROVIDER_ERROR = "provider_error"
ABORTED = "aborted"
LENGTH = "length"
CRASHED = "crashed"
TRUNCATED = "truncated"
INCOMPLETE = "incomplete"


@dataclass(frozen=True)
class PiExit:
    """What pi's process and event stream prove about how the run ended."""

    status: str
    reason: str

    @property
    def voluntary(self) -> bool:
        return self.status == AGENT_EXIT


def _last_assistant(events: Sequence[Mapping[str, Any]]) -> Mapping[str, Any] | None:
    for event in reversed(events):
        if event.get("type") != "message_end":
            continue
        message = event.get("message")
        if isinstance(message, Mapping) and message.get("role") == "assistant":
            return message
    return None


def classify_exit(
    events: Sequence[Mapping[str, Any]],
    returncode: int = 0,
    stderr: str = "",
) -> PiExit:
    """Classify one pi invocation from its exit code and JSON event stream.

    A confirmed voluntary exit needs all of: a zero exit status, a session
    header, a final ``agent_settled`` that is not aborted, and a final assistant
    message with ``stopReason == "stop"`` and no remaining tool call. pi writes
    ``agent_settled`` even after provider errors, so that frame alone is not a
    success signal.
    """
    if returncode != 0:
        tail = (stderr or "").strip()[-400:]
        detail = f": {tail}" if tail else ""
        return PiExit(CRASHED, f"pi exited {returncode}{detail}")

    events = list(events)
    if not events:
        return PiExit(TRUNCATED, "pi wrote no event stream")

    sessions = [index for index, event in enumerate(events) if event.get("type") == "session"]
    settled = [
        index for index, event in enumerate(events) if event.get("type") == "agent_settled"
    ]
    if sessions != [0]:
        return PiExit(TRUNCATED, "the event stream does not start with exactly one session header")
    if settled != [len(events) - 1]:
        return PiExit(TRUNCATED, "the event stream does not end with exactly one agent_settled")

    last = events[-1]
    if last.get("aborted"):
        return PiExit(ABORTED, "pi reported an aborted run")

    message = _last_assistant(events)
    if message is None:
        return PiExit(TRUNCATED, "the event stream has no completed assistant message")

    stop = message.get("stopReason")
    if stop == "error":
        detail = str(message.get("errorMessage") or "").strip()
        reason = f"the model request failed: {detail}" if detail else "the model request failed"
        return PiExit(PROVIDER_ERROR, reason)
    if stop == "aborted":
        return PiExit(ABORTED, "the final assistant response was aborted")
    if stop == "length":
        return PiExit(LENGTH, "the final assistant response hit its output token limit")
    if stop != "stop":
        return PiExit(INCOMPLETE, f"the final assistant response stopped with {stop!r}")

    blocks = message.get("content")
    if isinstance(blocks, list) and any(
        isinstance(block, Mapping) and block.get("type") == "toolCall" for block in blocks
    ):
        return PiExit(INCOMPLETE, "the final assistant message still contains a tool call")

    for event in reversed(events):
        if event.get("type") == "agent_end":
            if event.get("willRetry"):
                return PiExit(INCOMPLETE, "pi ended with an automatic retry still pending")
            break

    return PiExit(AGENT_EXIT, "the agent stopped on its own after a complete response")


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


def _write_models_json(agent_dir: Path) -> None:
    """Convenience mode only: the shipped catalog, with our transport on top.

    The entries come from models.dev / pi.dev (see docker/clients/pi/models.json);
    the adapter never invents model metadata. Only the base URL is ours.
    """
    catalog_path = Path(__file__).resolve().parents[2] / "docker" / "clients" / "pi" / "models.json"
    catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
    base_url = _optional("BALATRO_BENCH_PI_BASE_URL")
    if base_url:
        catalog["providers"]["bench"]["baseUrl"] = base_url
    (agent_dir / "models.json").write_text(json.dumps(catalog, indent=2) + "\n", encoding="utf-8")


def _prepare_agent_dir(
    root: Path,
    supplied: Path | None,
    server_command: Sequence[str],
    env: Mapping[str, str],
    cwd: Path,
) -> Path:
    """Build pi's private agent directory for one run.

    A supplied configuration is copied in untouched, so pi never writes into
    the caller's directory. The only file the adapter edits is ``mcp.json``:
    the ``balatro`` entry is merged in, keeping any other servers the
    caller configured.
    """
    agent_dir = root / "pi-agent"
    if supplied is not None:
        shutil.copytree(supplied, agent_dir)
    else:
        agent_dir.mkdir(parents=True)
        _write_models_json(agent_dir)

    # In the container setup the game server is a separate service reached by
    # URL, so nothing about how it was launched reaches the agent.
    server_url = _optional("BALATRO_BENCH_SERVER_URL")
    if server_url:
        bench_entry: dict[str, Any] = {
            "url": server_url,
            "description": "The Balatro table.",
        }
    else:
        command, *arguments = (str(part) for part in server_command)
        bench_entry = {
            "command": command,
            "args": arguments,
            "env": {str(key): str(value) for key, value in env.items()},
            "cwd": str(cwd),
        }

    mcp_path = agent_dir / "mcp.json"
    mcp: dict[str, Any] = {}
    if mcp_path.exists():
        mcp = json.loads(mcp_path.read_text(encoding="utf-8"))
    servers = mcp.setdefault("mcpServers", {})
    servers[SERVER_KEY] = bench_entry
    mcp_path.write_text(json.dumps(mcp, indent=2) + "\n", encoding="utf-8")
    return agent_dir


def _events(stdout: str) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []
    for line in stdout.splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(event, dict):
            events.append(event)
    return events


#: Per-request token fields pi reports on every assistant message.
USAGE_FIELDS = ("input", "output", "cacheRead", "cacheWrite", "reasoning", "totalTokens")


def _collect(events: Sequence[Mapping[str, Any]]) -> tuple[str, list[dict[str, Any]], dict[str, Any]]:
    """Pull the final text, the game tool calls, and the usage out of pi's event stream.

    Usage is summed over every assistant message: each one carries the tokens of
    one model request, and the last message's usage alone is only the final turn.
    """
    final_text = ""
    tool_calls: list[dict[str, Any]] = []
    usage: dict[str, Any] = {field: 0 for field in USAGE_FIELDS}
    requests = 0

    for event in events:
        kind = event.get("type")
        if kind == "message_end":
            message = event.get("message") or {}
            if message.get("role") != "assistant":
                continue
            for block in message.get("content") or []:
                if block.get("type") == "text" and block.get("text"):
                    final_text = str(block["text"])
            reported = message.get("usage")
            if isinstance(reported, Mapping):
                requests += 1
                for field in USAGE_FIELDS:
                    usage[field] += int(reported.get(field) or 0)
        elif kind == "agent_end":
            for message in event.get("messages") or []:
                if message.get("role") != "assistant":
                    continue
                for block in message.get("content") or []:
                    if block.get("type") == "toolCall":
                        name = str(block.get("name", ""))
                        arguments = block.get("arguments")
                        if name in TABLE_TOOLS or name in TABLE_READ_TOOLS:
                            tool_calls.append(
                                {
                                    "name": name,
                                    "arguments": arguments if isinstance(arguments, dict) else {},
                                    "ok": True,
                                }
                            )
    usage["requests"] = requests
    return final_text, tool_calls, usage


class PiClient:
    """The pi CLI, driven once per benchmark run."""

    name = "pi"
    description = "pi agent CLI (@earendil-works/pi-coding-agent) with the Balatro table extension"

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
        thinking = _optional("BALATRO_BENCH_PI_THINKING", "max")
        timeout_raw = _optional("BALATRO_BENCH_PI_TIMEOUT", "3600")
        try:
            timeout = float(timeout_raw)
        except ValueError:
            return Transcript(error=f"BALATRO_BENCH_PI_TIMEOUT is not a number: {timeout_raw!r}")

        # A caller-supplied pi configuration directory is copied into a private
        # agent directory. Its models.json names the provider, the model, the
        # endpoint and the key variable; none of that is parsed or rewritten.
        supplied = client_config or (
            Path(_optional("BALATRO_BENCH_PI_AGENT_DIR")) if _optional("BALATRO_BENCH_PI_AGENT_DIR") else None
        )
        if supplied is not None and not supplied.is_dir():
            return Transcript(error=f"pi configuration directory not found: {supplied}")

        with tempfile.TemporaryDirectory(prefix="balatro-bench-pi-") as root:
            try:
                agent_dir = _prepare_agent_dir(Path(root), supplied, server_command, env, cwd)
            except (ValueError, OSError) as exc:
                return Transcript(error=f"could not prepare pi's agent directory: {exc}")

            child_env = dict(os.environ)

            argv = [
                binary,
                "--print",
                "--mode", "json",
                "--agent-dir", str(agent_dir),
                "--no-skills",
                "--no-prompt-templates",
                "--no-themes",
                "--approve",
            ]
            extension = Path(__file__).resolve().parents[2] / "docker" / "clients" / "pi" / "extension" / "src" / "index.ts"
            if extension.is_file():
                argv += ["--extension", str(extension)]
            if thinking:
                argv += ["--thinking", thinking]

            # With a supplied catalog pi picks the model itself, unless the
            # caller names one explicitly through the environment.
            model = _optional("BALATRO_BENCH_PI_MODEL")
            if model:
                argv += ["--provider", _optional("BALATRO_BENCH_PI_PROVIDER", "bench"), "--model", model]
            if supplied is None:
                child_env["BALATRO_BENCH_PI_API_KEY"] = _api_key()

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
            ending = classify_exit(events, completed.returncode, completed.stderr or "")
            error: str | None = None
            if completed.returncode != 0:
                tail = (completed.stderr or completed.stdout or "").strip()[-800:]
                error = f"pi exited {completed.returncode}: {tail}"
            elif not ending.voluntary:
                error = ending.reason
            return Transcript(
                final_text=final_text,
                tool_calls=tool_calls,
                error=error,
                usage=usage,
                raw_events=events,
            )


register_adapter("pi", PiClient)
