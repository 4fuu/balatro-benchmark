"""Verify pi transcripts that span several invocations of one game.

The container harness may restart pi in the same session after a provider
failure or an abnormal process exit. Each invocation writes its own log
(``agent.log``, ``agent.resume-1.log``, ...) and exit-code file. This module is
the single verifier for that archive: it proves every segment belongs to the
same pi session, that every segment ended at a safe boundary, and that the
completed game actions appear exactly once across the segments.

The running game is still authoritative. A recovery decision only succeeds
while ``events.jsonl`` is a complete, non-terminal prefix whose run token
matches the harness, and it never accepts a voluntary stop, an abort, a
terminal game, a pending tool call, or an exhausted restart budget.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping, Sequence

from . import pi_client
from .events import (
    INITIAL_EVENT,
    RESULT_EVENT,
    is_lifecycle,
    live_captured,
    read_event_stream,
)

MAX_RESUMES = 3

_SEGMENT_NAME = re.compile(r"^agent\.resume-(\d+)\.log$")
_SESSION_ID = re.compile(
    r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-"
    r"[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"
)
_EXIT_CODE = re.compile(r"^\d{1,3}$")

#: Exit statuses that mean the process was killed or crashed, not that pi
#: itself chose to stop. SIGINT (130) is a cancellation and is excluded.
_ABNORMAL_EXITS = frozenset({134, 137, 139, 143})
_TERMINAL_PHASES = frozenset({"game_over", "won"})


class RecoveryError(RuntimeError):
    """The archive does not prove a safe recovery."""


@dataclass(frozen=True)
class Segment:
    """One pi invocation and the evidence it left behind."""

    log: Path
    exit_code: int
    events: tuple[dict[str, Any], ...]
    session_id: str
    cwd: str
    timestamp: str
    ending: pi_client.PiExit
    status: str
    recoverable: bool

    @property
    def name(self) -> str:
        return self.log.name

    @property
    def voluntary(self) -> bool:
        return self.ending.status == pi_client.AGENT_EXIT

    @property
    def summary(self) -> dict[str, Any]:
        return {"log": self.name, "exit": self.exit_code, "status": self.status}


@dataclass(frozen=True)
class Archive:
    """Every pi invocation for one game, in order."""

    segments: tuple[Segment, ...]
    session_id: str

    @property
    def resumed(self) -> int:
        return len(self.segments) - 1


def _session_header(events: Sequence[Mapping[str, Any]]) -> Mapping[str, Any]:
    positions = [
        index for index, event in enumerate(events) if event.get("type") == "session"
    ]
    if positions != [0]:
        raise RecoveryError("a segment does not start with exactly one pi session header")
    header = events[0]
    session_id = header.get("id")
    if not isinstance(session_id, str) or not _SESSION_ID.fullmatch(session_id):
        raise RecoveryError("a segment has no valid pi session id")
    cwd = header.get("cwd")
    timestamp = header.get("timestamp")
    if not isinstance(cwd, str) or not cwd:
        raise RecoveryError("a segment has no session working directory")
    if not isinstance(timestamp, str) or not timestamp:
        raise RecoveryError("a segment has no session timestamp")
    return header


def reject_orphan_resume_exits(directory: Path) -> None:
    """Reject an exit-code file whose resume log is missing."""
    for path in Path(directory).iterdir():
        if (
            path.is_file()
            and path.name.startswith("agent.resume-")
            and path.name.endswith(".log.exit")
        ):
            log = path.with_name(path.name[:-5])
            if not log.is_file():
                raise RecoveryError("a resume exit code has no segment log")


def has_recovery_evidence(directory: Path) -> bool:
    """True when any artifact proves this run used more than one pi process.

    The check is deliberately broader than the resume logs: a leftover exit
    file, transcript segment list, session id, or a second session header in
    ``agent.log`` must not let a damaged archive pass as a single segment.
    """
    directory = Path(directory)
    reject_orphan_resume_exits(directory)
    for path in directory.iterdir():
        if (
            path.is_file()
            and path.name.startswith("agent.resume-")
            and path.name.endswith(".log")
        ):
            return True

    transcript_path = directory / "transcript.json"
    if transcript_path.is_file():
        try:
            transcript = json.loads(transcript_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return True
        if isinstance(transcript, dict):
            segments = transcript.get("segments")
            if isinstance(segments, list) and len(segments) > 1:
                return True
            if transcript.get("session_id"):
                return True

    log = directory / "agent.log"
    if log.is_file():
        events = pi_client._events(log.read_text(encoding="utf-8", errors="replace"))
        if sum(1 for event in events if event.get("type") == "session") > 1:
            return True
    return False


def segment_paths(first_log: Path) -> list[Path]:
    first = Path(first_log)
    if not first.is_file():
        raise RecoveryError("the initial agent log is missing")
    if first.name != "agent.log":
        return [first]
    reject_orphan_resume_exits(first.parent)

    resumes: list[tuple[int, Path]] = []
    for path in sorted(first.parent.iterdir()):
        if not path.is_file() or not path.name.startswith("agent.resume-"):
            continue
        if not path.name.endswith(".log"):
            continue
        match = _SEGMENT_NAME.fullmatch(path.name)
        if match is None or path.name != f"agent.resume-{int(match.group(1))}.log":
            raise RecoveryError("the archive has an unrecognized resume segment")
        resumes.append((int(match.group(1)), path))
    resumes.sort()
    numbers = [number for number, _ in resumes]
    if numbers != list(range(1, len(numbers) + 1)):
        raise RecoveryError("the archive is missing a resume segment")
    if len(resumes) > MAX_RESUMES:
        raise RecoveryError("the game used more than three pi restarts")
    return [first, *(path for _, path in resumes)]


def exit_path(log: Path) -> Path:
    return Path(str(log) + ".exit")


def read_exit_code(path: Path, fallback: int | None) -> int:
    if not path.is_file():
        if fallback is None:
            raise RecoveryError(f"the exit code for {path.name} is missing")
        return fallback
    try:
        text = path.read_text(encoding="utf-8").strip()
    except OSError as exc:
        raise RecoveryError(f"could not read the exit code for {path.name}") from exc
    if not _EXIT_CODE.fullmatch(text):
        raise RecoveryError(f"the exit code for {path.name} is not an integer")
    value = int(text)
    if not 0 <= value <= 255:
        raise RecoveryError(f"the exit code for {path.name} is out of range")
    return value


def _aborted(events: Sequence[Mapping[str, Any]]) -> bool:
    for event in reversed(events):
        kind = event.get("type")
        if kind == "agent_settled":
            return event.get("aborted") is True
        if kind == "message_end":
            message = event.get("message")
            if isinstance(message, Mapping) and message.get("stopReason") == "aborted":
                return True
        if kind == "turn_end":
            message = event.get("message")
            if isinstance(message, Mapping) and message.get("stopReason") == "aborted":
                return True
    return False


def _tool_state(
    events: Sequence[Mapping[str, Any]],
) -> list[tuple[str, str, dict[str, Any]]]:
    """Every model tool call in order, with a check that none is unresolved."""
    calls: list[tuple[str, str, dict[str, Any]]] = []
    seen: set[str] = set()
    results: set[str] = set()
    starts: dict[str, int] = {}
    ends: set[str] = set()

    for index, event in enumerate(events):
        kind = event.get("type")
        if kind == "message_end":
            message = event.get("message")
            if not isinstance(message, Mapping):
                raise RecoveryError("a pi message event has no message")
            role = message.get("role")
            if role == "assistant":
                content = message.get("content")
                if isinstance(content, list):
                    for block in content:
                        if not isinstance(block, Mapping) or block.get("type") != "toolCall":
                            continue
                        identity = block.get("id")
                        name = block.get("name")
                        arguments = block.get("arguments")
                        if not isinstance(identity, str) or not identity:
                            raise RecoveryError("a pi tool call has no id")
                        if not isinstance(name, str) or not name:
                            raise RecoveryError("a pi tool call has no name")
                        if not isinstance(arguments, Mapping):
                            raise RecoveryError("a pi tool call has no argument object")
                        if identity in seen:
                            raise RecoveryError("a pi tool call id appears twice")
                        seen.add(identity)
                        calls.append((identity, name, dict(arguments)))
            elif role == "toolResult":
                identity = message.get("toolCallId")
                if isinstance(identity, str):
                    results.add(identity)
        elif kind == "turn_end":
            tool_results = event.get("toolResults")
            if isinstance(tool_results, list):
                for message in tool_results:
                    if isinstance(message, Mapping):
                        identity = message.get("toolCallId")
                        if isinstance(identity, str):
                            results.add(identity)
        elif kind == "tool_execution_start":
            identity = event.get("toolCallId")
            if not isinstance(identity, str) or not identity:
                raise RecoveryError("a pi tool execution has no id")
            if identity in starts or identity in ends:
                raise RecoveryError("a pi tool execution id appears twice")
            starts[identity] = index
        elif kind == "tool_execution_end":
            identity = event.get("toolCallId")
            if not isinstance(identity, str) or not identity:
                raise RecoveryError("a pi tool execution has no id")
            if identity in starts:
                if starts[identity] >= index:
                    raise RecoveryError("a pi tool execution ended before it started")
            elif identity in ends:
                raise RecoveryError("a pi tool execution id appears twice")
            else:
                raise RecoveryError("a pi tool execution ended without starting")
            ends.add(identity)

    if set(starts) != ends:
        raise RecoveryError("a pi tool call was still running when the process ended")
    if any(identity not in results for identity, _, _ in calls):
        raise RecoveryError("a pi tool call has no result")
    return calls


def _action_calls(
    events: Sequence[Mapping[str, Any]],
) -> list[dict[str, Any]]:
    calls = _tool_state(events)
    actions: list[dict[str, Any]] = []
    for _, name, arguments in calls:
        if name in pi_client.TABLE_TOOLS:
            actions.append({"name": name, "arguments": arguments})
    return actions


def _event_actions(events: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    actions: list[dict[str, Any]] = []
    for event in events:
        if event.get("kind") != "tool":
            continue
        name = event.get("name")
        if not isinstance(name, str) or not name.startswith("balatro_"):
            continue
        action = name[len("balatro_") :]
        if action not in pi_client.TABLE_TOOLS:
            continue
        arguments = event.get("arguments")
        if not isinstance(arguments, Mapping):
            raise RecoveryError("a game action event has no argument object")
        actions.append({"name": action, "arguments": dict(arguments)})
    return actions


def _final_stop_reason(events: Sequence[Mapping[str, Any]]) -> str | None:
    for event in reversed(events):
        if event.get("type") != "message_end":
            continue
        message = event.get("message")
        if isinstance(message, Mapping) and message.get("role") == "assistant":
            reason = message.get("stopReason")
            return reason if isinstance(reason, str) else None
    return None


def _explicit_provider_failure(events: Sequence[Mapping[str, Any]]) -> bool:
    """True only when pi recorded an explicit failed provider attempt."""
    for event in events:
        if event.get("type") == "auto_retry_end" and event.get("success") is False:
            return True
        if event.get("type") == "agent_end":
            messages = event.get("messages")
            if not isinstance(messages, list):
                continue
            for message in messages:
                if (
                    isinstance(message, Mapping)
                    and message.get("role") == "assistant"
                    and message.get("stopReason") == "error"
                ):
                    return True
    return False


def _classify_segment(
    events: Sequence[Mapping[str, Any]], exit_code: int
) -> tuple[pi_client.PiExit, bool, str]:
    ending = pi_client.classify_exit(events, exit_code)
    if ending.status == pi_client.PROVIDER_ERROR:
        return ending, True, pi_client.PROVIDER_ERROR
    if ending.status == pi_client.AGENT_EXIT:
        return ending, False, pi_client.AGENT_EXIT
    if _aborted(events):
        return ending, False, pi_client.ABORTED
    stop = _final_stop_reason(events)
    if stop == "length":
        return ending, False, pi_client.LENGTH
    if stop == "aborted":
        return ending, False, pi_client.ABORTED
    if stop == "stop":
        return ending, False, pi_client.INCOMPLETE
    try:
        _tool_state(events)
    except RecoveryError:
        return ending, False, ending.status
    if exit_code == 0:
        if ending.status == pi_client.TRUNCATED and _explicit_provider_failure(events):
            return ending, True, pi_client.PROVIDER_ERROR
        return ending, False, ending.status
    if exit_code not in _ABNORMAL_EXITS:
        return ending, False, ending.status
    return ending, True, pi_client.CRASHED


def _load_segment(log: Path, exit_code: int) -> Segment:
    try:
        text = log.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        raise RecoveryError(f"could not read {log.name}") from exc
    events = pi_client._events(text)
    if not events:
        raise RecoveryError(f"{log.name} has no pi event stream")
    header = _session_header(events)
    ending, recoverable, status = _classify_segment(events, exit_code)
    return Segment(
        log=log,
        exit_code=exit_code,
        events=tuple(events),
        session_id=str(header["id"]),
        cwd=str(header["cwd"]),
        timestamp=str(header["timestamp"]),
        ending=ending,
        status=status,
        recoverable=recoverable,
    )


def _same_session(segments: Sequence[Segment]) -> str:
    first = segments[0]
    for segment in segments[1:]:
        if (
            segment.session_id != first.session_id
            or segment.cwd != first.cwd
            or segment.timestamp != first.timestamp
        ):
            raise RecoveryError("the pi segments do not belong to one session")
    return first.session_id


def load_archive(
    first_log: Path, *, fallback_exit: int | None = None
) -> Archive:
    """Load every segment without judging the recovery policy."""
    paths = segment_paths(first_log)
    codes: list[int] = []
    for index, path in enumerate(paths):
        last = index == len(paths) - 1
        fallback = fallback_exit if last and len(paths) == 1 else None
        codes.append(read_exit_code(exit_path(path), fallback))
    if fallback_exit is not None and len(paths) > 1 and codes[-1] != fallback_exit:
        raise RecoveryError("the final exit code does not match the last segment")
    segments = tuple(_load_segment(path, code) for path, code in zip(paths, codes))
    return Archive(segments=segments, session_id=_same_session(segments))


def _match_actions(segments: Sequence[Segment], events: Sequence[Mapping[str, Any]]) -> None:
    expected = _event_actions(events)
    cursor = 0
    for segment in segments:
        actions = _action_calls(segment.events)
        if expected[cursor : cursor + len(actions)] != actions:
            raise RecoveryError("the pi action history does not match the game log")
        cursor += len(actions)
    if cursor != len(expected):
        raise RecoveryError("a completed game action is missing from the pi logs")


def _prefix_events(run_dir: Path, run_token: str | None) -> list[dict[str, Any]]:
    if not run_token:
        raise RecoveryError("BALATRO_BENCH_RUN_TOKEN is not set")
    events = read_event_stream(run_dir / "events.jsonl")
    if events is None:
        raise RecoveryError("the live game event stream is missing or incomplete")
    if not is_lifecycle(events[0], INITIAL_EVENT):
        raise RecoveryError("the game event stream has no start frame")
    if any(is_lifecycle(event, RESULT_EVENT) for event in events):
        raise RecoveryError("the game is already over")
    if [event.get("seq") for event in events] != list(range(1, len(events) + 1)):
        raise RecoveryError("the game event stream is not contiguous")
    initial_state = events[0].get("state")
    if (
        not isinstance(initial_state, Mapping)
        or initial_state.get("steps") != 0
        or not isinstance(events[0].get("replay"), Mapping)
    ):
        raise RecoveryError("the game event stream has no initial state")
    run = events[0].get("run")
    if not isinstance(run, Mapping) or run.get("token") != run_token:
        raise RecoveryError("the game event stream belongs to a different run")
    for field in ("seed", "deck", "stake"):
        if field not in run:
            raise RecoveryError("the game event stream has no start credentials")
    final_state = events[-1].get("state")
    if not isinstance(final_state, Mapping):
        raise RecoveryError("the last game event has no state")
    if final_state.get("phase") in _TERMINAL_PHASES or final_state.get("won") is True:
        raise RecoveryError("the game has already reached a terminal state")
    return events


def recovery_session(run_dir: Path, run_token: str | None) -> str:
    """Return the session id when a restart can safely continue this game."""
    directory = Path(run_dir)
    events = _prefix_events(directory, run_token)
    archive = load_archive(directory / "agent.log")
    if archive.resumed >= MAX_RESUMES:
        raise RecoveryError("the game already used its three pi restarts")
    for segment in archive.segments:
        if not segment.recoverable:
            raise RecoveryError("the last pi invocation did not end at a recoverable boundary")
        if segment.voluntary:
            raise RecoveryError("the agent stopped on its own")
    _match_actions(archive.segments, events)
    return archive.session_id


def _transcript(directory: Path) -> dict[str, Any]:
    path = directory / "transcript.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise RecoveryError("the recovered run has no readable transcript") from exc
    if not isinstance(data, dict):
        raise RecoveryError("the recovered run transcript is not an object")
    return data


def verify_recovered_archive(directory: Path) -> Archive | None:
    """Verify a completed multi-invocation archive, or return ``None``.

    ``None`` means the run is an ordinary single-segment archive. Any resume
    log makes the whole archive subject to this verifier, including the final
    voluntary stop and the transcript that must reproduce the segments exactly.
    """
    directory = Path(directory)
    if not has_recovery_evidence(directory):
        return None
    archive = load_archive(directory / "agent.log")
    if archive.resumed == 0:
        raise RecoveryError("the recovered archive has no resume segment")
    for segment in archive.segments[:-1]:
        if not segment.recoverable:
            raise RecoveryError("a pi continuation did not end at a safe boundary")
        if segment.voluntary:
            raise RecoveryError("a pi continuation stopped on its own")
    final = archive.segments[-1]
    if not final.voluntary:
        raise RecoveryError("the final pi invocation did not stop voluntarily")

    events = read_event_stream(directory / "events.jsonl")
    if events is None or not live_captured(events):
        raise RecoveryError("the recovered run has no complete live event stream")
    _match_actions(archive.segments, events)

    transcript = _transcript(directory)
    if transcript.get("client") != "pi":
        raise RecoveryError("the recovered run transcript is not from pi")
    if transcript.get("error"):
        raise RecoveryError("the recovered run transcript records an agent error")
    combined = [event for segment in archive.segments for event in segment.events]
    if transcript.get("raw_events") != combined:
        raise RecoveryError("the transcript does not reproduce the pi segments")
    expected_meta = [segment.summary for segment in archive.segments]
    if transcript.get("segments") != expected_meta:
        raise RecoveryError("the transcript segment list does not match the archive")
    if transcript.get("session_id") != archive.session_id:
        raise RecoveryError("the transcript session does not match the archive")
    final_text, tool_calls, usage = pi_client._collect(combined)
    if (
        transcript.get("final_text") != final_text
        or transcript.get("tool_calls") != tool_calls
        or transcript.get("usage") != usage
    ):
        raise RecoveryError("the transcript usage or actions do not match the archive")
    return archive
