"""Synthetic archives for the verified post-terminal wrap-up rule."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Mapping, Sequence

ERROR_DETAIL = "provider disconnected"
ERROR = f"the model request failed: {ERROR_DETAIL}"


def terminal_result(
    *,
    seed: str = "SEED01",
    ended: str = "game_over",
    won: bool = False,
    phase: str | None = None,
    max_ante: int | None = None,
    state_hash: str = "wrap-up-hash",
) -> dict[str, Any]:
    phase = phase or ("game_over" if ended == "game_over" else "round_eval")
    max_ante = max_ante if max_ante is not None else (8 if ended == "game_over" else 9)
    return {
        "schema": "balatro-bench/result/1",
        "seed": seed,
        "deck": "b_red",
        "stake": 1,
        "ended": ended,
        "won": won,
        "phase": phase,
        "max_ante": max_ante,
        "rounds_played": 3 * max_ante,
        "best_hand": 1000,
        "best_hand_name": "Flush",
        "hands_played": 2 * max_ante,
        "dollars": 10,
        "blinds_seen": ["bl_small", "bl_big", "bl_hook"],
        "steps": 1,
        "tool_calls": 1,
        "invalid_tool_calls": 0,
        "state_hash": state_hash,
    }


def terminal_text(
    result: Mapping[str, Any],
    *,
    rendering: str = "full",
    legal: Sequence[str] = (),
) -> str:
    phase = result["phase"]
    state = [
        f"Phase: {phase}",
        f"Ante: {result['max_ante']} · Round: 14 · Money: $10",
        "Blind: The Heart (bl_final_heart) · 28,535 / 40,000 chips · "
        "hands left: 0 · discards left: 0",
    ]
    hand = ["## Hand (0 cards)", "(empty)"]
    if rendering == "compact":
        lines = ["OK: Played 5 cards", *state, "", *hand]
        lines.append(f"Legal: {', '.join(legal)}" if legal else "Legal: - none (the run is over)")
        return "\n".join(lines)
    lines = ["OK: Played 5 cards", "# Turn", "", *state, "", "## Legal actions"]
    lines += [f"- `{label}`" for label in legal] if legal else ["- none (the run is over)"]
    lines += [
        "",
        *hand,
        "",
        "## Jokers (0/5)",
        "(none)",
        "",
        "## Consumables (0/2)",
        "(none)",
        "",
        "## Last action",
        "`balatro_play_hand` - ok: Played 5 cards",
        "",
        "## Run over",
        f"Ended: {result['ended']} · won: {'yes' if result['won'] else 'no'}",
    ]
    return "\n".join(lines)


def terminal_events(
    result: Mapping[str, Any],
    *,
    arguments: Mapping[str, Any] | None = None,
) -> list[dict[str, Any]]:
    arguments = dict(arguments or {"card_ids": [1, 2, 3, 4, 5]})
    run = {"seed": result["seed"], "deck": result["deck"], "stake": result["stake"]}
    final_state = {
        "phase": result["phase"],
        "ante": result["max_ante"],
        "round": 14,
        "dollars": 10,
        "chips": 28535,
        "hands_played": 25,
        "unused_discards": 0,
        "blind": "bl_final_heart",
        "blind_target": 40000,
        "won": result["won"],
        "steps": result["steps"],
        "last_score": {"total": 1000, "hand_type": "Flush"},
        "state_hash": result["state_hash"],
    }
    final_replay = {
        "phase": result["phase"],
        "ante": result["max_ante"],
        "round": 14,
        "dollars": 10,
        "jokers": [],
        "hand_levels": {"Flush": 1},
        "vouchers": [],
        "last_score": {"total": 1000, "hand_type": "Flush"},
    }
    initial_state = {
        "phase": "blind_select",
        "ante": 1,
        "round": 1,
        "dollars": 4,
        "chips": 0,
        "hands_played": 0,
        "unused_discards": 0,
        "blind": None,
        "blind_target": None,
        "won": False,
        "steps": 0,
        "last_score": None,
        "state_hash": result["state_hash"],
    }
    initial_replay = {
        "phase": "blind_select",
        "ante": 1,
        "round": 1,
        "dollars": 4,
        "jokers": [],
        "hand_levels": {},
        "vouchers": [],
        "last_score": None,
        "blind": {"key": None, "name": None, "chips": None},
    }
    return [
        {
            "seq": 1,
            "ts": "2026-12-12T00:00:00Z",
            "kind": "lifecycle",
            "name": "start",
            "arguments": {},
            "ok": True,
            "error": None,
            "duration_ms": 0.0,
            "state": initial_state,
            "replay": initial_replay,
            "run": run,
        },
        {
            "seq": 2,
            "ts": "2026-12-12T00:00:01Z",
            "kind": "tool",
            "name": "balatro_play_hand",
            "arguments": arguments,
            "ok": True,
            "error": None,
            "duration_ms": 1.0,
            "state": final_state,
            "replay": final_replay,
        },
        {
            "seq": 3,
            "ts": "2026-12-12T00:00:02Z",
            "kind": "lifecycle",
            "name": "result",
            "arguments": {},
            "ok": True,
            "error": None,
            "duration_ms": 0.0,
            "state": final_state,
            "replay": final_replay,
            "result": dict(result),
            "run": run,
        },
    ]


def wrap_up_transcript(
    result: Mapping[str, Any],
    *,
    rendering: str = "full",
    legal: Sequence[str] = (),
    arguments: Mapping[str, Any] | None = None,
    call_id: str = "call-terminal",
    error: str = ERROR,
    nested: bool = True,
    failure_calls: Sequence[Mapping[str, Any]] | None = None,
) -> dict[str, Any]:
    arguments = dict(arguments or {"card_ids": [1, 2, 3, 4, 5]})
    failure_calls = list(
        failure_calls
        if failure_calls is not None
        else [
            {
                "type": "toolCall",
                "id": "call-wrap-up",
                "name": "bash",
                "arguments": {"command": "printf done"},
            }
        ]
    )
    text = terminal_text(result, rendering=rendering, legal=legal)
    raw: list[dict[str, Any]] = [
        {
            "type": "session",
            "version": 3,
            "id": "01a26974-0000-7000-8000-000000000010",
            "cwd": "/run/agent",
        },
        {"type": "agent_start"},
        {"type": "turn_start"},
        {
            "type": "message_end",
            "message": {
                "role": "user",
                "content": [{"type": "text", "text": "Read AGENTS.md and play."}],
            },
        },
        {
            "type": "message_end",
            "message": {
                "role": "assistant",
                "content": [
                    {
                        "type": "toolCall",
                        "id": call_id,
                        "name": "play_hand",
                        "arguments": arguments,
                    }
                ],
                "stopReason": "toolUse",
            },
        },
        {
            "type": "turn_end",
            "message": {
                "role": "assistant",
                "content": [
                    {
                        "type": "toolCall",
                        "id": call_id,
                        "name": "play_hand",
                        "arguments": arguments,
                    }
                ],
                "stopReason": "toolUse",
            },
            "toolResults": [],
        },
        {
            "type": "tool_execution_start",
            "toolCallId": call_id,
            "toolName": "play_hand",
            "args": arguments,
        },
    ]
    if nested:
        raw.extend(
            [
                {
                    "type": "tool_execution_start",
                    "toolCallId": "nested-hand",
                    "toolName": "mcp__balatro__balatro_play_hand",
                },
                {
                    "type": "tool_execution_end",
                    "toolCallId": "nested-hand",
                    "toolName": "mcp__balatro__balatro_play_hand",
                    "isError": False,
                    "result": {"content": [{"type": "text", "text": "Played 5 cards"}]},
                },
                {
                    "type": "tool_execution_start",
                    "toolCallId": "nested-turn",
                    "toolName": "read_mcp_resource",
                },
                {
                    "type": "tool_execution_end",
                    "toolCallId": "nested-turn",
                    "toolName": "read_mcp_resource",
                    "isError": False,
                    "result": {"content": [{"type": "text", "text": text}]},
                },
            ]
        )
    raw.extend(
        [
            {
                "type": "tool_execution_end",
                "toolCallId": call_id,
                "toolName": "play_hand",
                "isError": False,
                "result": {
                    "content": [{"type": "text", "text": text}],
                    "details": {
                        "action": "play_hand",
                        "ok": True,
                        "full": rendering == "full",
                    },
                    "nestedCalls": ["nested-hand", "nested-turn"] if nested else [],
                },
            },
            {
                "type": "message_end",
                "message": {
                    "role": "toolResult",
                    "toolCallId": call_id,
                    "toolName": "play_hand",
                    "content": [{"type": "text", "text": text}],
                    "isError": False,
                },
            },
            {"type": "turn_start"},
            {
                "type": "message_end",
                "message": {
                    "role": "assistant",
                    "content": failure_calls,
                    "stopReason": "error",
                    "errorMessage": ERROR_DETAIL,
                },
            },
            {
                "type": "turn_end",
                "message": {
                    "role": "assistant",
                    "content": failure_calls,
                    "stopReason": "error",
                },
                "toolResults": [],
            },
            {"type": "agent_end", "messages": [], "willRetry": False},
            {"type": "agent_settled", "aborted": False},
        ]
    )
    return {
        "schema": "balatro-bench/transcript/1",
        "client": "pi",
        "final_text": "",
        "error": error,
        "tool_calls": [
            {"name": "play_hand", "arguments": arguments, "ok": True}
        ],
        "usage": {
            "input": 1000,
            "output": 200,
            "cacheRead": 50,
            "cacheWrite": 0,
        },
        "raw_events": raw,
    }


def wrap_up_case(
    *,
    rendering: str = "full",
    ended: str = "game_over",
    won: bool = False,
    phase: str | None = None,
    max_ante: int | None = None,
    legal: Sequence[str] = (),
    seed: str = "SEED01",
    state_hash: str = "wrap-up-hash",
) -> tuple[dict[str, Any], dict[str, Any], list[dict[str, Any]]]:
    result = terminal_result(
        seed=seed,
        ended=ended,
        won=won,
        phase=phase,
        max_ante=max_ante,
        state_hash=state_hash,
    )
    transcript = wrap_up_transcript(result, rendering=rendering, legal=legal)
    return result, transcript, terminal_events(result)


def install_run(
    run_dir: Path,
    result: Mapping[str, Any],
    transcript: Mapping[str, Any],
    events: Sequence[Mapping[str, Any]],
) -> None:
    (run_dir / "server-result.json").write_text(
        json.dumps(dict(result)) + "\n", encoding="utf-8"
    )
    (run_dir / "transcript.json").write_text(
        json.dumps(dict(transcript)) + "\n", encoding="utf-8"
    )
    (run_dir / "events.jsonl").write_text(
        "".join(json.dumps(dict(event)) + "\n" for event in events),
        encoding="utf-8",
    )
