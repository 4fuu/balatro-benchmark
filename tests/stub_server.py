"""A stand-in for ``balatro_bench.server`` used by the test suite.

The real MCP server is written in parallel. This stub exposes the same stdio
protocol, reads the same environment variables, plays the same engine, and
writes a ``balatro-bench/result/1`` file, but it implements only the tools the
scripted client needs and renders a simple Markdown turn. It is a test fixture,
not the production server.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, NoReturn

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from balatro_bench.engine import Engine, build_action

RESULT_SCHEMA = "balatro-bench/result/1"

MCP_TOOL_NAMES = {
    "SelectBlind": "balatro_select_blind",
    "SkipBlind": "balatro_skip_blind",
    "PlayHand": "balatro_play_hand",
    "Discard": "balatro_discard_hand",
    "CashOut": "balatro_cash_out",
    "NextRound": "balatro_next_round",
    "SkipPack": "balatro_skip_pack",
}


class StubGame:
    def __init__(self) -> None:
        seed = os.environ.get("BALATRO_BENCH_SEED")
        if not seed:
            raise SystemExit("BALATRO_BENCH_SEED is required")
        run_dir = os.environ.get("BALATRO_BENCH_RUN_DIR")
        if not run_dir:
            raise SystemExit("BALATRO_BENCH_RUN_DIR is required")
        self.run_dir = Path(run_dir)
        if not self.run_dir.is_dir():
            raise SystemExit(f"BALATRO_BENCH_RUN_DIR does not exist: {run_dir}")
        deck = os.environ.get("BALATRO_BENCH_DECK", "b_red")
        stake = int(os.environ.get("BALATRO_BENCH_STAKE", "1"))
        max_steps = os.environ.get("BALATRO_BENCH_MAX_STEPS")
        self.max_steps = int(max_steps) if max_steps else None
        result_path = os.environ.get("BALATRO_BENCH_RESULT_PATH")
        self.result_path = Path(result_path) if result_path else None
        self.engine = Engine(seed, deck=deck, stake=stake)
        self.tool_calls = 0
        self.invalid_tool_calls = 0
        self.ended: str | None = None

    # ------------------------------------------------------------------ tools

    def call(self, action_name: str, **params: Any) -> str:
        self.tool_calls += 1
        if self.ended is not None:
            self.invalid_tool_calls += 1
            raise ToolError(f"the run has ended ({self.ended})")
        result = self.engine.apply(build_action(action_name, **params))
        if not result.ok:
            self.invalid_tool_calls += 1
            self._maybe_finish_budget()
            legal = ", ".join(self.engine.legal_actions()) or "none"
            raise ToolError(f"{action_name} rejected: {result.error}. Legal actions: {legal}")
        if self.engine.finished:
            won = bool(self.engine.result()["won"])
            self._finish("won" if won else "game_over")
        else:
            self._maybe_finish_budget()
        return f"Applied {action_name}.\n\n## Next: balatro://turn\n\n{self.turn_text()}"

    def fail(self, message: str) -> NoReturn:
        self.tool_calls += 1
        self.invalid_tool_calls += 1
        self._maybe_finish_budget()
        raise ToolError(message)

    def hand_indices(self, card_ids: list[int]) -> tuple[int, ...]:
        if not card_ids:
            self.fail("card_ids must not be empty")
        hand = self.engine.view().get("hand", [])
        by_id = {int(card["id"]): index for index, card in enumerate(hand)}
        missing = [card_id for card_id in card_ids if int(card_id) not in by_id]
        if missing:
            self.fail(f"unknown card ids: {missing}; hand ids: {sorted(by_id)}")
        return tuple(by_id[int(card_id)] for card_id in card_ids)

    # ---------------------------------------------------------------- result

    def _maybe_finish_budget(self) -> None:
        if (
            self.ended is None
            and self.max_steps is not None
            and self.tool_calls >= self.max_steps
        ):
            self._finish("step_budget")

    def _finish(self, ended: str) -> None:
        if self.ended is not None:
            return
        self.ended = ended
        result = self.engine.result()
        payload = {
            "schema": RESULT_SCHEMA,
            "seed": result["seed"],
            "deck": result["deck"],
            "stake": result["stake"],
            "ended": ended,
            "won": bool(result["won"]),
            "max_ante": result["max_ante"],
            "rounds_played": result["rounds_played"],
            "best_hand": result["best_hand"],
            "best_hand_name": result["best_hand_name"],
            "hands_played": result["hands_played"],
            "steps": result["steps"],
            "tool_calls": self.tool_calls,
            "invalid_tool_calls": self.invalid_tool_calls,
            "state_hash": result["state_hash"],
        }
        if self.result_path is not None:
            _write_json(self.result_path, payload)

    # --------------------------------------------------------------- renders

    def turn_text(self) -> str:
        view = self.engine.view()
        game = view.get("game") or {}
        current = view.get("current_round") or {}
        blind = view.get("blind") or {}
        hand = view.get("hand") or []
        lines = [
            "# Turn",
            "",
            f"- Phase: `{self.engine.phase}`",
            f"- Ante: {game.get('ante', '?')}",
            f"- Round: {game.get('round', '?')}",
            f"- Money: ${game.get('dollars', '?')}",
            f"- Blind: {blind.get('name', '?')} ({blind.get('chips', '?')} chips)",
            f"- Chips: {game.get('chips', '?')}",
            f"- Hands left: {current.get('hands_left', '?')}",
            f"- Discards left: {current.get('discards_left', '?')}",
        ]
        if self.ended is not None:
            lines.append(f"- Ended: `{self.ended}`")
        lines.extend(["", "## Legal actions", ""])
        actions = [
            MCP_TOOL_NAMES[name]
            for name in self.engine.legal_actions()
            if name in MCP_TOOL_NAMES
        ]
        lines.extend(f"- `{name}`" for name in actions)
        if not actions:
            lines.append("_(none)_")
        lines.extend(["", "## Hand", ""])
        if hand:
            lines.extend(
                f"- `{card['id']}`: {card.get('rank')} of {card.get('suit')}"
                for card in hand
            )
        else:
            lines.append("_(empty)_")
        return "\n".join(lines) + "\n"

    def hand_text(self) -> str:
        hand = self.engine.view().get("hand", [])
        lines = ["| id | rank | suit |", "| --- | --- | --- |"]
        lines.extend(
            f"| {card['id']} | {card.get('rank')} | {card.get('suit')} |" for card in hand
        )
        return "\n".join(lines) + "\n"

    def json_resource(self, key: str) -> str:
        value = self.engine.view().get(key)
        return json.dumps(value, indent=2, sort_keys=True, default=str) + "\n"

    def run_text(self) -> str:
        result = self.engine.result()
        lines = [
            "# Run",
            "",
            f"- Phase: `{self.engine.phase}`",
            f"- Ante: {result['max_ante']}",
            f"- Round: {result['rounds_played']}",
            f"- Won: {result['won']}",
        ]
        if self.ended is not None:
            lines.append(f"- Ended: `{self.ended}`")
        return "\n".join(lines) + "\n"


def _write_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


GAME = StubGame()
mcp = MCPServer("balatro-bench-stub")


@mcp.tool()
def balatro_select_blind() -> str:
    return GAME.call("SelectBlind")


@mcp.tool()
def balatro_skip_blind() -> str:
    return GAME.call("SkipBlind")


@mcp.tool()
def balatro_play_hand(card_ids: list[int]) -> str:
    return GAME.call("PlayHand", card_indices=GAME.hand_indices(card_ids))


@mcp.tool()
def balatro_discard_hand(card_ids: list[int]) -> str:
    return GAME.call("Discard", card_indices=GAME.hand_indices(card_ids))


@mcp.tool()
def balatro_cash_out() -> str:
    return GAME.call("CashOut")


@mcp.tool()
def balatro_next_round() -> str:
    return GAME.call("NextRound")


@mcp.tool()
def balatro_skip_pack() -> str:
    return GAME.call("SkipPack")


@mcp.resource("balatro://turn", mime_type="text/markdown")
def turn_resource() -> str:
    return GAME.turn_text()


@mcp.resource("balatro://hand", mime_type="text/markdown")
def hand_resource() -> str:
    return GAME.hand_text()


@mcp.resource("balatro://jokers", mime_type="text/plain")
def jokers_resource() -> str:
    return GAME.json_resource("jokers")


@mcp.resource("balatro://consumables", mime_type="text/plain")
def consumables_resource() -> str:
    return GAME.json_resource("consumables")


@mcp.resource("balatro://shop", mime_type="text/plain")
def shop_resource() -> str:
    return GAME.json_resource("shop")


@mcp.resource("balatro://pack", mime_type="text/plain")
def pack_resource() -> str:
    return GAME.json_resource("pack")


@mcp.resource("balatro://deck", mime_type="text/plain")
def deck_resource() -> str:
    return GAME.json_resource("deck")


@mcp.resource("balatro://ante", mime_type="text/plain")
def ante_resource() -> str:
    return GAME.json_resource("blinds")


@mcp.resource("balatro://run", mime_type="text/markdown")
def run_resource() -> str:
    return GAME.run_text()


@mcp.resource("balatro://notes", mime_type="text/plain")
def notes_resource() -> str:
    return "Keep notes as files in your run directory.\n"


if __name__ == "__main__":
    mcp.run("stdio")
