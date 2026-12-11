"""Build synthetic run directories shaped like recorded benchmark runs."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Sequence


def _write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def _write_jsonl(path: Path, rows: Sequence[dict[str, Any]]) -> None:
    path.write_text(
        "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows),
        encoding="utf-8",
    )


def make_run(
    root: Path,
    run_id: str,
    *,
    seed: str = "SEED01",
    won: bool = False,
    max_ante: int = 3,
    scores: Sequence[float] | None = None,
    levels: Sequence[int] | None = None,
    jokers: Sequence[dict[str, str]] = (),
    vouchers: Sequence[dict[str, str]] = (),
    dollars: dict[int, int] | None = None,
    debuffed: int = 0,
    rerolls: bool = False,
    discards: int = 1,
    enriched: bool = True,
    invalid: int = 0,
    deck: str = "b_red",
    stake: int = 1,
    client: str = "pi",
    usage: dict[str, int] | None = None,
    agent_sqlite: int | None = None,
    compose_text: str | None = None,
    final_text: str = "done",
    workspace_text: str = "private notes",
) -> Path:
    """Create one run directory; returns its path."""
    directory = Path(root) / run_id
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "workspace").mkdir(exist_ok=True)
    (directory / "workspace" / "notes.md").write_text(workspace_text, encoding="utf-8")

    scores = list(scores) if scores is not None else [
        float(100 * (3 ** ante)) for ante in range(1, max_ante + 1)
    ]
    if len(scores) < max_ante:
        raise ValueError("scores must cover every ante")
    levels = list(levels) if levels is not None else list(range(1, max_ante + 1))
    dollars = dollars or {ante: 10 for ante in range(1, max_ante + 1)}
    usage = usage or {
        "input": 1000,
        "output": 200,
        "cacheRead": 50,
        "cacheWrite": 0,
        "totalTokens": 1250,
    }
    usage = dict(usage)
    usage.setdefault("totalTokens", int(usage.get("input", 0)) + int(usage.get("output", 0)))

    base = datetime(2026, 12, 10, tzinfo=timezone.utc)
    events: list[dict[str, Any]] = []
    seq = 0

    def add(
        name: str,
        ante: int,
        round_number: int,
        *,
        phase: str = "selecting_hand",
        dollars_now: int = 4,
        last_score: dict[str, Any] | None = None,
        arguments: dict[str, Any] | None = None,
        replay: dict[str, Any] | None = None,
        blind: str | None = None,
    ) -> None:
        nonlocal seq
        seq += 1
        event = {
            "seq": seq,
            "ts": (base + timedelta(seconds=seq)).isoformat().replace("+00:00", "Z"),
            "kind": "tool",
            "name": name,
            "arguments": arguments or {},
            "ok": True,
            "error": None,
            "duration_ms": 1.0,
            "state": {
                "phase": phase,
                "ante": ante,
                "round": round_number,
                "dollars": dollars_now,
                "chips": 0,
                "hands_played": 1,
                "unused_discards": 2,
                "blind": blind,
                "blind_target": 300,
                "won": won,
                "steps": seq,
                "last_score": last_score,
                "state_hash": f"hash-{seq}",
            },
        }
        if replay is not None:
            event["replay"] = replay
        events.append(event)

    for ante in range(1, max_ante + 1):
        cash = dollars.get(ante, 10)
        hand_score = scores[ante - 1]
        level = levels[ante - 1]
        add(
            "balatro_select_blind",
            ante,
            3 * ante - 2,
            phase="blind_select",
            dollars_now=cash,
            blind="bl_small",
        )
        add(
            "balatro_play_hand",
            ante,
            3 * ante - 2,
            last_score={"total": hand_score, "hand_type": "Flush"},
            arguments={"card_ids": [1, 2, 3, 4, 5]},
            replay={
                "phase": "selecting_hand",
                "ante": ante,
                "round": 3 * ante - 2,
                "dollars": cash,
                "jokers": [],
                "hand_levels": {"Flush": level},
                "vouchers": [],
                "last_score": {"total": hand_score, "hand_type": "Flush"},
            },
        )
        for _ in range(discards):
            add(
                "balatro_discard_hand",
                ante,
                3 * ante - 2,
                arguments={"card_ids": [1, 2, 3, 4]},
            )
        add(
            "balatro_select_blind",
            ante,
            3 * ante,
            phase="blind_select",
            dollars_now=cash,
            blind="bl_hook" if ante == 1 else "bl_wall",
        )
        played_labels = [f"{rank}♠" for rank in ("2", "3", "4", "5", "6")]
        add(
            "balatro_play_hand",
            ante,
            3 * ante,
            last_score={"total": hand_score, "hand_type": "Flush"},
            arguments={"card_ids": [1, 2, 3, 4, 5]},
            replay={
                "phase": "selecting_hand",
                "ante": ante,
                "round": 3 * ante,
                "dollars": cash,
                "jokers": list(jokers),
                "hand_levels": {"Flush": level},
                "vouchers": list(vouchers),
                "last_score": {"total": hand_score, "hand_type": "Flush"},
                "pre": {
                    "played_labels": played_labels,
                    "debuffed_labels": [
                        f"{label} · DEBUFFED" for label in played_labels[:debuffed]
                    ],
                },
            },
        )
        add(
            "balatro_cash_out",
            ante,
            3 * ante,
            phase="shop",
            dollars_now=cash,
            replay={
                "phase": "shop",
                "ante": ante,
                "round": 3 * ante,
                "dollars": cash,
                "jokers": list(jokers),
                "hand_levels": {"Flush": level},
                "vouchers": list(vouchers),
                "last_score": {"total": hand_score, "hand_type": "Flush"},
            },
        )
        if rerolls and ante == 1:
            add(
                "balatro_reroll_shop",
                1,
                3,
                phase="shop",
                dollars_now=max(0, cash - 5),
                arguments={},
            )
            add(
                "balatro_buy_card",
                1,
                3,
                phase="shop",
                dollars_now=max(0, cash - 5),
                arguments={"card_id": 2},
            )

    server_result = {
        "schema": "balatro-bench/result/1",
        "seed": seed,
        "deck": deck,
        "stake": stake,
        "ended": "won" if won else "game_over",
        "won": won,
        "phase": "won" if won else "game_over",
        "max_ante": 8 if won else max_ante,
        "rounds_played": 3 * max_ante,
        "best_hand": max(scores),
        "best_hand_name": "Flush",
        "hands_played": 2 * max_ante,
        "dollars": dollars.get(max_ante, 10),
        "blinds_seen": ["bl_small", "bl_big", "bl_hook"],
        "steps": len(events),
        "tool_calls": len(events),
        "invalid_tool_calls": invalid,
        "state_hash": f"hash-{seq}",
    }
    _write_json(directory / "server-result.json", server_result)
    _write_json(
        directory / "result.json",
        {
            **server_result,
            "client": client,
            "run_dir": str(directory / "workspace"),
            "wall_time_seconds": 12.5,
            "usage": usage,
            "agent_files": ["notes.md"],
        },
    )
    _write_json(
        directory / "transcript.json",
        {
            "schema": "balatro-bench/transcript/1",
            "client": client,
            "prompt": "play the night",
            "final_text": final_text,
            "error": None,
            "tool_calls": [
                {"name": event["name"], "arguments": event["arguments"], "ok": True}
                for event in events
            ],
            "usage": usage,
            "raw_events": [{"secret": "sk-test-secret"}, {"url": "https://magpie-gateway.invalid"}],
        },
    )
    _write_jsonl(directory / "events.jsonl", [
        {key: value for key, value in event.items() if key != "replay"} for event in events
    ])
    if enriched:
        _write_jsonl(directory / "events.enriched.jsonl", events)
    if compose_text is not None:
        (directory / "compose.log").write_text(compose_text, encoding="utf-8")
    if agent_sqlite is not None:
        connection = sqlite3.connect(directory / "agent-sessions.sqlite")
        connection.execute("create table session_usage (reasoning_tokens integer)")
        connection.execute("insert into session_usage values (?)", (agent_sqlite,))
        connection.commit()
        connection.close()
    return directory
