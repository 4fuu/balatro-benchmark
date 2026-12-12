"""Verified event streams for scoring and publication.

A run is scoreable when its event stream carries authoritative engine state.
Live-captured runs embed a ``replay`` snapshot on every successful game tool
event in ``events.jsonl``. The live server also writes a ``lifecycle`` start
frame with the initial replay snapshot and a final result frame, so a run that
made no moves can still be verified. Legacy runs are backfilled into
``events.enriched.jsonl`` by :mod:`balatro_bench.replay`.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Mapping, Sequence

from .capture import GAME_TOOLS_SKIP

LIFECYCLE_KIND = "lifecycle"
INITIAL_EVENT = "start"
RESULT_EVENT = "result"


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    """Read a JSONL file, ignoring blank lines."""
    with Path(path).open(encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def read_event_stream(path: Path) -> list[dict[str, Any]] | None:
    """Read a complete JSONL event stream, or ``None`` when it is truncated.

    The live writer terminates every record with LF, so a file that does not
    end in LF was cut mid-write. A malformed record or a non-object record also
    makes the stream unusable: scoring must never guess around a partial log.
    """
    try:
        raw = Path(path).read_bytes()
    except OSError:
        return None
    if not raw or not raw.endswith(b"\n"):
        return None
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        return None
    events: list[dict[str, Any]] = []
    for line in text.splitlines():
        if not line.strip():
            continue
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            return None
        if not isinstance(event, dict):
            return None
        events.append(event)
    return events or None


def is_lifecycle(event: Mapping[str, Any], name: str) -> bool:
    """True for one of the server's own lifecycle frames."""
    return event.get("kind") == LIFECYCLE_KIND and event.get("name") == name


def is_game_tool_event(event: Mapping[str, Any]) -> bool:
    """True for a successful game tool call that must carry a snapshot."""
    return (
        event.get("kind") == "tool"
        and bool(event.get("ok"))
        and str(event.get("name") or "") not in GAME_TOOLS_SKIP
    )


def _ante(value: Any) -> int:
    return value if isinstance(value, int) and not isinstance(value, bool) else 0


def _int(value: Any) -> int | None:
    if isinstance(value, int) and not isinstance(value, bool):
        return value
    return None


def highest_ante(events: Sequence[Mapping[str, Any]]) -> int:
    """The highest Ante observed in state or replay frames.

    A later frame can show a lower Ante after a rollback. Ranking must use the
    peak, never the last frame. The result payload is deliberately excluded:
    it may not lower its own bar by naming a smaller Ante.
    """
    best = 0
    for event in events:
        for key in ("state", "replay"):
            block = event.get(key)
            if isinstance(block, Mapping):
                best = max(best, _ante(block.get("ante")))
    return best


def _initial_frame_ok(event: Mapping[str, Any]) -> bool:
    state = event.get("state")
    return (
        is_lifecycle(event, INITIAL_EVENT)
        and isinstance(event.get("replay"), Mapping)
        and isinstance(state, Mapping)
        and _int(state.get("steps")) == 0
    )


def _result_frame_ok(
    event: Mapping[str, Any],
    events: Sequence[Mapping[str, Any]],
    initial: Mapping[str, Any],
) -> bool:
    if not is_lifecycle(event, RESULT_EVENT):
        return False
    result = event.get("result")
    state = event.get("state")
    if not isinstance(result, Mapping) or not isinstance(state, Mapping):
        return False
    ended = result.get("ended")
    won = result.get("won")
    if not isinstance(ended, str) or not ended or not isinstance(won, bool):
        return False
    if won != (ended == "won"):
        return False
    if not isinstance(result.get("state_hash"), str) or not result["state_hash"]:
        return False
    if result.get("state_hash") != state.get("state_hash"):
        return False
    result_steps = _int(result.get("steps"))
    state_steps = _int(state.get("steps"))
    if result_steps is None or state_steps is None or result_steps != state_steps:
        return False
    max_ante = _int(result.get("max_ante"))
    if max_ante is None or max_ante < highest_ante(events):
        return False

    if len(events) < 2:
        return False
    previous = events[-2].get("state")
    if not isinstance(previous, Mapping):
        return False
    if _int(previous.get("steps")) != result_steps:
        return False
    if previous.get("state_hash") != result.get("state_hash"):
        return False

    run = initial.get("run")
    run = run if isinstance(run, Mapping) else {}
    for field in ("seed", "deck", "stake"):
        if field in run and result.get(field) != run[field]:
            return False

    tool_events = [item for item in events if item.get("kind") == "tool"]
    game_events = [item for item in tool_events if is_game_tool_event(item)]
    tool_calls = _int(result.get("tool_calls"))
    if tool_calls is None or not (len(game_events) <= tool_calls <= len(tool_events)):
        return False
    return True


def live_captured(events: Sequence[Mapping[str, Any]]) -> bool:
    """True when the stream carries a complete, authoritative live capture.

    A v2 stream has exactly one lifecycle start frame, exactly one lifecycle
    result frame, and contiguous sequence numbers. The result continues the
    previous frame's steps and state hash, so a dropped or mixed frame cannot
    pass. Legacy v1 streams have no lifecycle frames and still verify when every
    successful game tool event has a snapshot.
    """
    if not events:
        return False

    lifecycle = [
        index for index, event in enumerate(events) if event.get("kind") == LIFECYCLE_KIND
    ]
    if lifecycle:
        starts = [
            index for index, event in enumerate(events) if is_lifecycle(event, INITIAL_EVENT)
        ]
        results = [
            index for index, event in enumerate(events) if is_lifecycle(event, RESULT_EVENT)
        ]
        if len(lifecycle) != 2 or starts != [0] or results != [len(events) - 1]:
            return False
        if not _initial_frame_ok(events[0]):
            return False
        if not _result_frame_ok(events[-1], events, events[0]):
            return False
        sequences = [event.get("seq") for event in events]
        if sequences != list(range(1, len(events) + 1)):
            return False
        game_events = [event for event in events if is_game_tool_event(event)]
        return all(isinstance(event.get("replay"), Mapping) for event in game_events)

    game_events = [event for event in events if is_game_tool_event(event)]
    return bool(game_events) and all(
        isinstance(event.get("replay"), Mapping) for event in game_events
    )


def verified_events(run_dir: Path) -> list[dict[str, Any]] | None:
    """The authoritative event stream for a run, or ``None`` when unverified."""
    directory = Path(run_dir)
    enriched = directory / "events.enriched.jsonl"
    if enriched.is_file():
        # The replay backfill writes this file only after its hash chain
        # matches, so its snapshots are already authoritative. Still require a
        # complete file so a half-written log cannot be scored.
        return read_event_stream(enriched)
    plain = directory / "events.jsonl"
    if not plain.is_file():
        return None
    events = read_event_stream(plain)
    return events if events is not None and live_captured(events) else None
