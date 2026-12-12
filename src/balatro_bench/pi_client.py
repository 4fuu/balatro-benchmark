"""pi agent adapter.

Runs the pi CLI (``@earendil-works/pi-coding-agent``) as the agent and lets it
reach the benchmark through a pi MCP server entry. pi keeps its default
``codemode`` exposure, so the server's long ``mcp__balatro__*`` names are never
declared to the model; the table extension in ``docker/clients/pi/extension``
is what the model calls, and it reaches the server tools underneath.

A caller-supplied configuration directory (``--client-config``) is copied into
a private agent directory; ``models.json`` is never read or rewritten. The
adapter merges the ``balatro`` entry into ``mcp.json``, because wiring pi to the
game server is the adapter's job, not the caller's, and merges the retry budget
into ``settings.json``: ``retry.enabled`` is ``true`` and ``retry.maxRetries`` is
``30`` instead of pi's default three. Other settings, including other retry
fields, are preserved.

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


_LEGAL_NONE = "- none (the run is over)"


def _content_blocks(message: Mapping[str, Any], kind: str) -> list[Mapping[str, Any]]:
    content = message.get("content")
    if not isinstance(content, list):
        return []
    return [
        block
        for block in content
        if isinstance(block, Mapping) and block.get("type") == kind
    ]


def _text_content(message: Mapping[str, Any]) -> str:
    return "\n".join(
        block["text"]
        for block in _content_blocks(message, "text")
        if isinstance(block.get("text"), str)
    )


def _terminal_view(text: str, *, phase: str, ended: str, won: bool) -> bool:
    """True when a rendered move result proves the run is over.

    ``move()`` prefixes the server's outcome line to both extension renderings.
    The full view then has ``## Legal actions`` and ``## Run over``; the compact
    view carries the no-actions marker as ``Legal: - none (the run is over)``.
    """
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if not lines or not lines[0].startswith("OK:"):
        return False
    if [line for line in lines if line.startswith("Phase:")] != [f"Phase: {phase}"]:
        return False
    legal_lines = [line for line in lines if line.startswith("Legal:")]
    if lines[1] == "# Turn":
        if legal_lines or lines.count("## Legal actions") != 1:
            return False
        legal = lines.index("## Legal actions")
        if lines[legal + 1 : legal + 2] != [_LEGAL_NONE]:
            return False
        if legal + 2 >= len(lines) or not lines[legal + 2].startswith("## Hand ("):
            return False
        expected = f"Ended: {ended} · won: {'yes' if won else 'no'}"
        return lines[-2:] == ["## Run over", expected]
    return (
        lines[1] == f"Phase: {phase}"
        and legal_lines == [f"Legal: {_LEGAL_NONE}"]
        and lines[-1] == legal_lines[0]
        and any(line.startswith("## Hand (") for line in lines)
        and "## Legal actions" not in lines
    )


def is_verified_wrap_up(
    transcript: Mapping[str, Any],
    result: Mapping[str, Any],
    events: Sequence[Mapping[str, Any]],
) -> bool:
    """Whether a provider error is only a post-terminal wrap-up request.

    Only the final outer table call needs a complete success chain. Earlier
    rejected moves are allowed; the server already counts them as invalid tool
    calls. Evidence is read in event order, never from timestamps.
    """
    error = transcript.get("error")
    raw = transcript.get("raw_events")
    if not isinstance(raw, list) or not all(isinstance(event, Mapping) for event in raw):
        return False
    ended = result.get("ended")
    won = result.get("won")
    phase = result.get("phase")
    if ended not in ("won", "game_over") or won is not (ended == "won"):
        return False
    if phase != "game_over" and not (won and phase in ("round_eval", "won")):
        return False
    if len(events) < 3:
        return False
    for frame in events[-2:]:
        for field in ("state", "replay"):
            snapshot = frame.get(field)
            if not isinstance(snapshot, Mapping) or snapshot.get("phase") != phase:
                return False

    ending = classify_exit(raw)
    if ending.status != PROVIDER_ERROR or ending.reason != error:
        return False
    types = [str(event.get("type") or "") for event in raw]
    if any("retry" in kind.lower() for kind in types):
        return False
    if types.count("agent_end") != 1:
        return False
    if types.count("turn_start") != types.count("turn_end"):
        return False

    messages = [
        (index, event["message"])
        for index, event in enumerate(raw)
        if event.get("type") == "message_end"
        and isinstance(event.get("message"), Mapping)
    ]
    assistant = [
        (index, message)
        for index, message in messages
        if message.get("role") == "assistant"
    ]
    if not assistant:
        return False
    failure_index, failure = assistant[-1]
    if failure.get("stopReason") != "error":
        return False
    if any(message.get("stopReason") != "toolUse" for _, message in assistant[:-1]):
        return False
    if failure_index + 4 != len(raw):
        return False
    turn_end, agent_end, settled = raw[failure_index + 1 :]
    if turn_end.get("type") != "turn_end":
        return False
    turn_message = turn_end.get("message")
    if (
        not isinstance(turn_message, Mapping)
        or turn_message.get("role") != "assistant"
        or turn_message.get("stopReason") != "error"
    ):
        return False
    if agent_end.get("type") != "agent_end" or agent_end.get("willRetry") is not False:
        return False
    if settled.get("type") != "agent_settled" or settled.get("aborted") is not False:
        return False
    table_tools = TABLE_TOOLS | TABLE_READ_TOOLS
    if any(
        not isinstance(block.get("name"), str) or block["name"] in table_tools
        for block in _content_blocks(failure, "toolCall")
    ):
        return False

    action = events[-2]
    if action.get("kind") != "tool" or action.get("ok") is not True:
        return False
    action_name = action.get("name")
    if not isinstance(action_name, str) or not action_name.startswith("balatro_"):
        return False
    tool_name = action_name[len("balatro_") :]
    if tool_name not in TABLE_TOOLS:
        return False
    action_arguments = action.get("arguments")
    if not isinstance(action_arguments, Mapping):
        return False

    table_calls = [
        (index, block)
        for index, message in assistant[:-1]
        for block in _content_blocks(message, "toolCall")
        if isinstance(block.get("name"), str) and block["name"] in table_tools
    ]
    if not table_calls or any(
        not isinstance(call.get("id"), str) or not call["id"] for _, call in table_calls
    ):
        return False
    if len({block["id"] for _, block in table_calls}) != len(table_calls):
        return False
    call_index, call = table_calls[-1]
    call_id = call["id"]
    if call.get("name") != tool_name or call.get("arguments") != action_arguments:
        return False

    executions = [
        (index, event)
        for index, event in enumerate(raw)
        if event.get("type") in {"tool_execution_start", "tool_execution_end"}
    ]
    outer = [
        (index, event)
        for index, event in executions
        if event.get("toolCallId") == call_id
    ]
    if [event["type"] for _, event in outer] != ["tool_execution_start", "tool_execution_end"]:
        return False
    if any(event.get("toolName") != tool_name for _, event in outer):
        return False
    (start_index, _), (end_index, end) = outer
    completed = {}
    for index, message in messages:
        if message.get("role") != "toolResult":
            continue
        identity = message.get("toolCallId")
        if not isinstance(identity, str) or identity in completed:
            return False
        completed[identity] = (index, message)
    for index, block in table_calls:
        if block["id"] not in completed:
            return False
        position, response = completed[block["id"]]
        if position <= index or response.get("toolName") != block["name"]:
            return False
    result_index, result_message = completed[call_id]
    if not (call_index < start_index < end_index < result_index < failure_index):
        return False
    if any(position > result_index for position, _ in completed.values()):
        return False
    if end.get("isError") is not False or result_message.get("isError") is not False:
        return False
    payload = end.get("result")
    if not isinstance(payload, Mapping) or payload.get("content") != result_message.get("content"):
        return False
    details = payload.get("details")
    if not isinstance(details, Mapping):
        return False
    if details.get("ok") is not True or details.get("action") != tool_name:
        return False
    if any(index > result_index for index, _ in executions):
        return False
    return _terminal_view(
        _text_content(result_message), phase=phase, ended=ended, won=won
    )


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


def _write_retry_settings(agent_dir: Path) -> None:
    """Raise pi's native agent retry budget in the private copy.

    The caller's settings are already copied, so unrelated keys survive. Only
    the two retry keys that set the budget are replaced.
    """
    settings_path = agent_dir / "settings.json"
    settings: dict[str, Any] = {}
    if settings_path.exists():
        loaded = json.loads(settings_path.read_text(encoding="utf-8"))
        if not isinstance(loaded, dict):
            raise ValueError("settings.json must contain a JSON object")
        settings = loaded
    retry = settings.get("retry")
    if not isinstance(retry, dict):
        retry = {}
    retry["enabled"] = True
    retry["maxRetries"] = 30
    settings["retry"] = retry
    settings_path.write_text(json.dumps(settings, indent=2) + "\n", encoding="utf-8")


def _prepare_agent_dir(
    root: Path,
    supplied: Path | None,
    server_command: Sequence[str],
    env: Mapping[str, str],
    cwd: Path,
) -> Path:
    """Build pi's private agent directory for one run.

    A supplied configuration is copied in untouched, so pi never writes into
    the caller's directory. The adapter edits only two files in its own copy:
    ``mcp.json`` gets the ``balatro`` entry merged in, keeping any other servers
    the caller configured, and ``settings.json`` gets the benchmark's retry
    budget merged in, keeping every other setting.
    """
    agent_dir = root / "pi-agent"
    if supplied is not None:
        shutil.copytree(supplied, agent_dir)
    else:
        agent_dir.mkdir(parents=True)
        _write_models_json(agent_dir)

    _write_retry_settings(agent_dir)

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


def _event_segments(
    events: Sequence[Mapping[str, Any]],
) -> list[list[Mapping[str, Any]]]:
    """Split a concatenated pi stream at its session headers."""
    segments: list[list[Mapping[str, Any]]] = []
    current: list[Mapping[str, Any]] = []
    for event in events:
        if event.get("type") == "session" and current:
            segments.append(current)
            current = []
        current.append(event)
    if current:
        segments.append(current)
    return segments


def _collect_segment(
    events: Sequence[Mapping[str, Any]],
) -> tuple[str, list[dict[str, Any]], dict[str, Any]]:
    """Collect one invocation in its own event order.

    A killed invocation has no final ``agent_end``, so a completed tool call is
    recovered from its ``message_end`` when a result or execution end proves it
    ran. ``agent_end`` is the fallback for older streams without that proof.
    Tool-call ids are deduplicated only inside this invocation: a restarted
    process may reuse an id, and those are different actions.
    """
    final_text = ""
    tool_calls: list[dict[str, Any]] = []
    usage: dict[str, Any] = {field: 0 for field in USAGE_FIELDS}
    requests = 0
    completed_calls: set[str] = set()
    for event in events:
        kind = event.get("type")
        if kind == "tool_execution_end":
            identity = event.get("toolCallId")
            if isinstance(identity, str):
                completed_calls.add(identity)
        elif kind == "message_end":
            message = event.get("message")
            if isinstance(message, Mapping) and message.get("role") == "toolResult":
                identity = message.get("toolCallId")
                if isinstance(identity, str):
                    completed_calls.add(identity)
    seen_calls: set[str] = set()

    def add_call(block: Mapping[str, Any]) -> None:
        name = str(block.get("name", ""))
        if name not in TABLE_TOOLS and name not in TABLE_READ_TOOLS:
            return
        identity = block.get("id")
        if isinstance(identity, str):
            if identity in seen_calls:
                return
            seen_calls.add(identity)
        arguments = block.get("arguments")
        tool_calls.append(
            {
                "name": name,
                "arguments": arguments if isinstance(arguments, dict) else {},
                "ok": True,
            }
        )

    for event in events:
        kind = event.get("type")
        if kind == "message_end":
            message = event.get("message") or {}
            if message.get("role") != "assistant":
                continue
            for block in message.get("content") or []:
                if block.get("type") == "text" and block.get("text"):
                    final_text = str(block["text"])
                elif (
                    block.get("type") == "toolCall"
                    and isinstance(block.get("id"), str)
                    and block["id"] in completed_calls
                ):
                    add_call(block)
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
                        add_call(block)

    usage["requests"] = requests
    return final_text, tool_calls, usage


def _collect(events: Sequence[Mapping[str, Any]]) -> tuple[str, list[dict[str, Any]], dict[str, Any]]:
    """Pull the final text, the game tool calls, and the usage out of pi's event stream.

    Usage is summed over every assistant message: each one carries the tokens of
    one model request, and the last message's usage alone is only the final turn.
    Segments are collected in their original order so an action from a killed
    invocation stays before an action from the invocation that resumed it.
    """
    final_text = ""
    tool_calls: list[dict[str, Any]] = []
    usage: dict[str, Any] = {field: 0 for field in USAGE_FIELDS}
    requests = 0

    for segment in _event_segments(events):
        segment_text, segment_calls, segment_usage = _collect_segment(segment)
        if segment_text:
            final_text = segment_text
        tool_calls.extend(segment_calls)
        requests += int(segment_usage["requests"])
        for field in USAGE_FIELDS:
            usage[field] += int(segment_usage[field])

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
