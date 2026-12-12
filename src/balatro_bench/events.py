"""Verified event streams for scoring and publication.

A run is scoreable when its event stream carries authoritative engine state.
Live-captured runs embed a ``replay`` snapshot on every successful game tool
event in ``events.jsonl``. Legacy runs are backfilled into
``events.enriched.jsonl`` by :mod:`balatro_bench.replay`.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Mapping, Sequence

from .capture import GAME_TOOLS_SKIP


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    """Read a JSONL file, ignoring blank lines."""
    with Path(path).open(encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def is_game_tool_event(event: Mapping[str, Any]) -> bool:
    """True for a successful game tool call that must carry a snapshot."""
    return (
        event.get("kind") == "tool"
        and bool(event.get("ok"))
        and str(event.get("name") or "") not in GAME_TOOLS_SKIP
    )


def live_captured(events: Sequence[Mapping[str, Any]]) -> bool:
    """True when every successful game tool event has a live replay snapshot."""
    game_events = [event for event in events if is_game_tool_event(event)]
    return bool(game_events) and all(
        isinstance(event.get("replay"), dict) for event in game_events
    )


def verified_events(run_dir: Path) -> list[dict[str, Any]] | None:
    """The authoritative event stream for a run, or ``None`` when unverified."""
    directory = Path(run_dir)
    enriched = directory / "events.enriched.jsonl"
    if enriched.is_file():
        return read_jsonl(enriched)
    plain = directory / "events.jsonl"
    if not plain.is_file():
        return None
    events = read_jsonl(plain)
    return events if live_captured(events) else None
