"""MCP server for one Balatro run.

The server is a thin adapter over :class:`balatro_bench.engine.Engine`. Cards
are addressed by the ids in ``Engine.view()``; the server maps those ids to
engine indices. Every tool call goes through the engine, and the engine's view
is the only source of game state the agent can read.
"""

from __future__ import annotations

import argparse
import functools
import hmac
import json
import logging
import os
import sys
import threading
import time
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, NoReturn, Sequence

from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ResourceNotFoundError, ToolError
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from . import render
from .capture import GAME_TOOLS_SKIP, PRE_ACTION_TOOLS, game_snapshot, pre_action
from .engine import ActionResult, Engine, build_action
from .events import INITIAL_EVENT, LIFECYCLE_KIND, RESULT_EVENT, read_event_stream

logger = logging.getLogger(__name__)

SCHEMA = "balatro-bench/result/1"
UNSET = object()


@dataclass(frozen=True)
class Config:
    seed: str
    run_dir: Path
    deck: str = "b_red"
    stake: int = 1
    wiki_dir: Path | None = None
    max_steps: int | None = None
    result_path: Path | None = None
    events_path: Path | None = None
    auto_context: bool = True
    #: A per-run nonce the harness checks before trusting the event stream.
    run_token: str | None = None
    #: The token that authorizes the harness-only agent-exit control route.
    control_token: str | None = None

    @classmethod
    def from_env(cls) -> Config:
        seed = os.environ.get("BALATRO_BENCH_SEED", "").strip()
        run_dir = os.environ.get("BALATRO_BENCH_RUN_DIR", "").strip()
        if not seed:
            raise ValueError("BALATRO_BENCH_SEED is required")
        if not run_dir:
            raise ValueError("BALATRO_BENCH_RUN_DIR is required")

        deck = os.environ.get("BALATRO_BENCH_DECK", "").strip() or "b_red"
        stake_raw = os.environ.get("BALATRO_BENCH_STAKE", "").strip() or "1"
        try:
            stake = int(stake_raw)
        except ValueError as exc:
            raise ValueError(f"BALATRO_BENCH_STAKE must be an integer, got {stake_raw!r}") from exc

        max_steps_raw = os.environ.get("BALATRO_BENCH_MAX_STEPS", "").strip()
        max_steps: int | None = None
        if max_steps_raw:
            try:
                max_steps = int(max_steps_raw)
            except ValueError as exc:
                raise ValueError(
                    f"BALATRO_BENCH_MAX_STEPS must be an integer, got {max_steps_raw!r}"
                ) from exc
            if max_steps <= 0:
                raise ValueError("BALATRO_BENCH_MAX_STEPS must be positive")

        wiki_raw = os.environ.get("BALATRO_BENCH_WIKI_DIR", "").strip()
        result_raw = os.environ.get("BALATRO_BENCH_RESULT_PATH", "").strip()
        events_raw = os.environ.get("BALATRO_BENCH_EVENTS_PATH", "").strip()
        run_token = os.environ.get("BALATRO_BENCH_RUN_TOKEN", "").strip() or None
        control_token = os.environ.get("BALATRO_BENCH_CONTROL_TOKEN", "").strip() or None
        auto_context = os.environ.get("BALATRO_BENCH_AUTO_CONTEXT", "1").strip().lower()
        return cls(
            seed=seed,
            run_dir=Path(run_dir),
            deck=deck,
            stake=stake,
            wiki_dir=Path(wiki_raw) if wiki_raw else None,
            max_steps=max_steps,
            result_path=Path(result_raw) if result_raw else None,
            events_path=Path(events_raw) if events_raw else None,
            auto_context=auto_context not in ("0", "false", "no"),
            run_token=run_token,
            control_token=control_token,
        )


def load_wiki(root: Path | None) -> Any | None:
    """The wiki for ``root``, or ``None`` when the module or directory is absent."""
    if root is None:
        return None
    if not root.is_dir():
        logger.info("wiki disabled: %s is not a directory", root)
        return None
    try:
        from balatro_bench.wiki import Wiki
    except ImportError:
        logger.info("wiki disabled: balatro_bench.wiki is not installed")
        return None
    try:
        return Wiki(root)
    except Exception as exc:
        logger.warning("wiki disabled: could not load %s: %s", root, exc)
        return None


class BenchServer:
    def __init__(
        self,
        config: Config,
        *,
        engine: Engine | None = None,
        wiki: Any = UNSET,
    ) -> None:
        self.config = config
        config.run_dir.mkdir(parents=True, exist_ok=True)
        self.engine = engine if engine is not None else Engine(config.seed, deck=config.deck, stake=config.stake)
        self.wiki = load_wiki(config.wiki_dir) if wiki is UNSET else wiki

        self.tool_calls = 0
        self.invalid_tool_calls = 0
        self.last_action: render.LastAction | None = None
        self.ended_reason: str | None = None
        self.final_result: dict[str, Any] | None = None
        self._current_tool: str | None = None
        self._ended = False
        self._result_written = False
        self._initial_written = False
        self._finish_written = False
        self._event_seq = 0
        self._events_started = False
        self._highest_ante = int(self.engine.result()["max_ante"])
        self._lock = threading.RLock()

        self.mcp = MCPServer(
            "balatro",
            version="0.1.0",
            instructions=(
                "Play one run of Balatro through the balatro_* tools. The card ids in "
                "balatro://turn and the other balatro:// resources are the ids every tool "
                "expects. Read balatro://turn for the current decision surface."
            ),
        )
        self._register()
        self._register_control_route()
        self._clear_stale_result()
        self._record_initial_event()

    # ------------------------------------------------------------------ server

    def run(self, transport: str = "stdio", host: str = "127.0.0.1", port: int = 8000) -> None:
        if transport == "stdio":
            self.mcp.run()
        elif transport == "streamable-http":
            self.mcp.run(transport="streamable-http", host=host, port=port)
        else:
            raise ValueError(f"unsupported transport: {transport}")

    @property
    def ended(self) -> bool:
        return self._ended

    def _exclusive(self, fn: Any) -> Any:
        @functools.wraps(fn)
        def wrapper(*args: Any, **kwargs: Any) -> Any:
            with self._lock:
                started = time.perf_counter()
                try:
                    pre = (
                        pre_action(fn.__name__, kwargs, self.engine.view())
                        if fn.__name__ in PRE_ACTION_TOOLS
                        else None
                    )
                    outcome = fn(*args, **kwargs)
                except Exception as exc:
                    self._record_event(fn, kwargs, False, f"{type(exc).__name__}: {exc}", started)
                    raise
                self._record_event(fn, kwargs, True, None, started, pre)
                return outcome

        return wrapper

    # ------------------------------------------------------------------- log

    def _events_path(self) -> Path | None:
        if self.config.events_path is not None:
            return self.config.events_path
        if self.config.result_path is not None:
            return self.config.result_path.parent / "events.jsonl"
        return None

    def _clear_stale_result(self) -> None:
        path = self.config.result_path
        if path is None:
            return
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.unlink(missing_ok=True)
        except OSError as exc:
            logger.warning("could not clear the previous result at %s: %s", path, exc)

    def _append_event(self, event: Mapping[str, Any]) -> bool:
        path = self._events_path()
        if path is None:
            return False
        line = json.dumps(event, ensure_ascii=False, default=str) + "\n"
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            mode = "a" if self._events_started else "w"
            with path.open(mode, encoding="utf-8") as handle:
                handle.write(line)
            self._events_started = True
            return True
        except OSError as exc:
            logger.warning("could not write the event log at %s: %s", path, exc)
            return False

    def _run_meta(self) -> dict[str, Any]:
        run: dict[str, Any] = {
            "seed": self.config.seed,
            "deck": self.config.deck,
            "stake": self.config.stake,
        }
        if self.config.run_token:
            run["token"] = self.config.run_token
        return run

    def _record_initial_event(self) -> None:
        """Write the initial state frame that makes a zero-move run verifiable."""
        if self._events_path() is None:
            return
        self._event_seq = 1
        view = self.engine.view()
        event = {
            "seq": self._event_seq,
            "ts": datetime.now(timezone.utc).isoformat(),
            "kind": LIFECYCLE_KIND,
            "name": "start",
            "arguments": {},
            "ok": True,
            "error": None,
            "duration_ms": 0.0,
            "state": self._snapshot(view),
            "replay": game_snapshot(view),
            "run": self._run_meta(),
        }
        self._initial_written = self._append_event(event)

    def _record_event(
        self,
        fn: Any,
        arguments: Mapping[str, Any],
        ok: bool,
        error: str | None,
        started: float,
        pre: Mapping[str, Any] | None = None,
    ) -> None:
        """Append one authoritative record per call, outside the agent's reach."""
        if self._events_path() is None or self._finish_written:
            return
        self._event_seq += 1
        name = fn.__name__
        kind = "tool" if name.startswith("balatro_") else "resource"
        view = self.engine.view()
        event = {
            "seq": self._event_seq,
            "ts": datetime.now(timezone.utc).isoformat(),
            "kind": kind,
            "name": name,
            "arguments": dict(arguments),
            "ok": ok,
            "error": error,
            "duration_ms": round((time.perf_counter() - started) * 1000, 3),
            "state": self._snapshot(view),
        }
        if kind == "tool" and ok and name not in GAME_TOOLS_SKIP:
            snapshot = game_snapshot(view)
            if pre is not None:
                snapshot["pre"] = dict(pre)
            event["replay"] = snapshot
        if self._append_event(event):
            self._record_finish_if_ready()

    def _record_finish_event(self) -> None:
        if not self._initial_written or self._finish_written or self.final_result is None:
            return
        view = self.engine.view()
        self._event_seq += 1
        event = {
            "seq": self._event_seq,
            "ts": datetime.now(timezone.utc).isoformat(),
            "kind": LIFECYCLE_KIND,
            "name": RESULT_EVENT,
            "arguments": {},
            "ok": True,
            "error": None,
            "duration_ms": 0.0,
            "state": self._snapshot(view),
            "replay": game_snapshot(view),
            "result": dict(self.final_result),
            "run": self._run_meta(),
        }
        self._finish_written = self._append_event(event)

    def _record_finish_if_ready(self) -> None:
        # A result triggered inside a tool call must follow that call's event, so
        # the result frame stays the last record in the stream.
        if self._ended and self.final_result is not None:
            self._record_finish_event()

    def _snapshot(self, view: Mapping[str, Any]) -> dict[str, Any]:
        game = view.get("game") or {}
        blind = view.get("blind") or {}
        run = view.get("run") or {}
        ante = game.get("ante")
        if isinstance(ante, int) and not isinstance(ante, bool):
            self._highest_ante = max(self._highest_ante, ante)
        return {
            "phase": self.engine.phase,
            "ante": ante,
            "round": game.get("round"),
            "dollars": game.get("dollars"),
            "chips": game.get("chips"),
            "hands_played": game.get("hands_played"),
            "unused_discards": game.get("unused_discards"),
            "blind": blind.get("key"),
            "blind_target": blind.get("chips"),
            "won": run.get("won"),
            "steps": self.engine.steps,
            "last_score": view.get("last_score"),
            "state_hash": self.engine.state_hash(),
        }

    def _register(self) -> None:
        @self.mcp.resource(
            "balatro://turn",
            name="turn",
            title="Turn",
            description="The decision surface: phase, round, blind, legal actions, and current areas.",
            mime_type="text/markdown",
        )
        @self._exclusive
        def turn() -> str:
            return self._turn_text()

        @self.mcp.resource(
            "balatro://hand",
            name="hand",
            title="Hand",
            description="The cards in hand and the visible hand levels.",
            mime_type="text/markdown",
        )
        @self._exclusive
        def hand() -> str:
            return render.render_hand(self._view())

        @self.mcp.resource(
            "balatro://jokers",
            name="jokers",
            title="Jokers",
            description="Owned jokers in scoring order.",
            mime_type="text/markdown",
        )
        @self._exclusive
        def jokers() -> str:
            return render.render_jokers(self._view())

        @self.mcp.resource(
            "balatro://consumables",
            name="consumables",
            title="Consumables",
            description="Owned consumables.",
            mime_type="text/markdown",
        )
        @self._exclusive
        def consumables() -> str:
            return render.render_consumables(self._view())

        @self.mcp.resource(
            "balatro://shop",
            name="shop",
            title="Shop",
            description="The shop's cards, boosters, and vouchers.",
            mime_type="text/markdown",
        )
        @self._exclusive
        def shop() -> str:
            return render.render_shop(self._view())

        @self.mcp.resource(
            "balatro://pack",
            name="pack",
            title="Pack",
            description="The open booster pack and its cards.",
            mime_type="text/markdown",
        )
        @self._exclusive
        def pack() -> str:
            return render.render_pack(self._view())

        @self.mcp.resource(
            "balatro://deck",
            name="deck",
            title="Deck",
            description="The remaining deck as a multiset; draw order is not shown.",
            mime_type="text/markdown",
        )
        @self._exclusive
        def deck() -> str:
            return render.render_deck(self._view())

        @self.mcp.resource(
            "balatro://ante",
            name="ante",
            title="Ante",
            description="The ante, the blind ladder, and each blind's chip target.",
            mime_type="text/markdown",
        )
        @self._exclusive
        def ante() -> str:
            return render.render_ante(self._view())

        @self.mcp.resource(
            "balatro://run",
            name="run",
            title="Run",
            description="Run-wide state: deck, stake, ante, money, slots, vouchers, and tags.",
            mime_type="text/markdown",
        )
        @self._exclusive
        def run_info() -> str:
            return render.render_run(self._view())

        @self.mcp.resource(
            "balatro://notes",
            name="notes",
            title="Notes",
            description="The files in the run directory.",
            mime_type="text/markdown",
        )
        @self._exclusive
        def notes() -> str:
            return render.render_notes(self.config.run_dir, self._excluded_note_paths())

        @self.mcp.tool(
            name="balatro_select_blind",
            description="Accept the blind on deck and start the round.",
            structured_output=False,
        )
        @self._exclusive
        def balatro_select_blind() -> str:
            self._begin("balatro_select_blind")
            self._require("SelectBlind", "select a blind")
            self._apply("SelectBlind")
            blind = self._view().get("blind") or {}
            return self._succeed(
                f"Selected {blind.get('name', 'the blind')} "
                f"(target {render.num(blind.get('chips'))} chips)"
            )

        @self.mcp.tool(
            name="balatro_skip_blind",
            description="Skip the blind on deck and take its tag.",
            structured_output=False,
        )
        @self._exclusive
        def balatro_skip_blind() -> str:
            self._begin("balatro_skip_blind")
            self._require("SkipBlind", "skip a blind")
            self._apply("SkipBlind")
            game = self._view().get("game") or {}
            return self._succeed(f"Skipped the blind; next blind: {game.get('blind_on_deck')}")

        @self.mcp.tool(
            name="balatro_play_hand",
            description=(
                "Play 1-5 cards from the hand. card_ids are the ids shown in balatro://turn, "
                "in play order. Only legal while selecting a hand."
            ),
            structured_output=False,
        )
        @self._exclusive
        def balatro_play_hand(card_ids: list[int]) -> str:
            self._begin("balatro_play_hand")
            self._require("PlayHand", "play a hand")
            hand = self._view().get("hand") or []
            indices = self._map_ids(card_ids, hand, "hand")
            self._apply("PlayHand", card_indices=tuple(indices))
            score = self._view().get("last_score")
            message = f"Played {len(indices)} card(s)"
            if score:
                message += (
                    f". Scored {score.get('hand_type')}: {render.num(score.get('chips'))} chips x "
                    f"{render.num(score.get('mult'))} mult = {render.num(score.get('total'))}"
                )
                if score.get("debuffed"):
                    message += " (debuffed)"
            return self._succeed(message)

        @self.mcp.tool(
            name="balatro_discard_hand",
            description=(
                "Discard 1-5 cards from the hand. card_ids are the ids shown in balatro://turn. "
                "Only legal while selecting a hand."
            ),
            structured_output=False,
        )
        @self._exclusive
        def balatro_discard_hand(card_ids: list[int]) -> str:
            self._begin("balatro_discard_hand")
            self._require("Discard", "discard cards")
            hand = self._view().get("hand") or []
            indices = self._map_ids(card_ids, hand, "hand")
            self._apply("Discard", card_indices=tuple(indices))
            return self._succeed(f"Discarded {len(indices)} card(s)")

        @self.mcp.tool(
            name="balatro_sort_hand",
            description='Sort the hand by "rank" or "suit".',
            structured_output=False,
        )
        @self._exclusive
        def balatro_sort_hand(mode: str) -> str:
            self._begin("balatro_sort_hand")
            if mode not in ("rank", "suit"):
                self._fail('mode must be "rank" or "suit"')
            self._require("SortHand", "sort the hand")
            self._apply("SortHand", mode=mode)
            return self._succeed(f"Sorted the hand by {mode}")

        @self.mcp.tool(
            name="balatro_reorder_hand",
            description=(
                "Set the complete left-to-right order of the hand. order must list every hand "
                "card id exactly once."
            ),
            structured_output=False,
        )
        @self._exclusive
        def balatro_reorder_hand(order: list[int]) -> str:
            self._begin("balatro_reorder_hand")
            return self._reorder(order, "hand")

        @self.mcp.tool(
            name="balatro_reorder_jokers",
            description=(
                "Set the complete left-to-right order of the jokers. order must list every "
                "joker id exactly once."
            ),
            structured_output=False,
        )
        @self._exclusive
        def balatro_reorder_jokers(order: list[int]) -> str:
            self._begin("balatro_reorder_jokers")
            return self._reorder(order, "jokers")

        @self.mcp.tool(
            name="balatro_cash_out",
            description="Take the round's earnings and go to the shop.",
            structured_output=False,
        )
        @self._exclusive
        def balatro_cash_out() -> str:
            self._begin("balatro_cash_out")
            self._require("CashOut", "cash out")
            self._apply("CashOut")
            return self._succeed("Cashed out")

        @self.mcp.tool(
            name="balatro_next_round",
            description="Leave the shop and go to the next blind.",
            structured_output=False,
        )
        @self._exclusive
        def balatro_next_round() -> str:
            self._begin("balatro_next_round")
            self._require("NextRound", "leave the shop")
            self._apply("NextRound")
            game = self._view().get("game") or {}
            return self._succeed(f"Left the shop; next blind: {game.get('blind_on_deck')}")

        @self.mcp.tool(
            name="balatro_buy_card",
            description=(
                "Buy a card from the shop's card area by id: a joker, consumable, or playing card. "
                "Use balatro_open_booster for boosters and balatro_redeem_voucher for vouchers."
            ),
            structured_output=False,
        )
        @self._exclusive
        def balatro_buy_card(card_id: int) -> str:
            self._begin("balatro_buy_card")
            kind, index, card = self._shop_card(card_id)
            self._require_shop_kind(kind, card, "card")
            cost = card.get("cost")
            self._apply("BuyCard", shop_index=index)
            return self._succeed(f"Bought {card.get('key')} for {render.money(cost)}")

        @self.mcp.tool(
            name="balatro_buy_and_use",
            description=(
                "Buy a consumable from the shop and use it immediately. target_ids is the optional "
                "hand selection for a targeted consumable."
            ),
            structured_output=False,
        )
        @self._exclusive
        def balatro_buy_and_use(card_id: int, target_ids: list[int] | None = None) -> str:
            self._begin("balatro_buy_and_use")
            kind, index, card = self._shop_card(card_id)
            self._require_shop_kind(kind, card, "card")
            targets = self._target_indices(target_ids)
            cost = card.get("cost")
            self._apply("BuyAndUse", shop_index=index, target_indices=targets)
            return self._succeed(
                f"Bought and used {card.get('key')} for {render.money(cost)}"
            )

        @self.mcp.tool(
            name="balatro_redeem_voucher",
            description="Buy a voucher from the shop by id.",
            structured_output=False,
        )
        @self._exclusive
        def balatro_redeem_voucher(card_id: int) -> str:
            self._begin("balatro_redeem_voucher")
            kind, index, card = self._shop_card(card_id)
            self._require_shop_kind(kind, card, "voucher")
            cost = card.get("cost")
            self._apply("RedeemVoucher", card_index=index)
            return self._succeed(f"Redeemed {card.get('key')} for {render.money(cost)}")

        @self.mcp.tool(
            name="balatro_open_booster",
            description="Open a booster pack from the shop by id.",
            structured_output=False,
        )
        @self._exclusive
        def balatro_open_booster(card_id: int) -> str:
            self._begin("balatro_open_booster")
            kind, index, card = self._shop_card(card_id)
            self._require_shop_kind(kind, card, "booster")
            cost = card.get("cost")
            self._apply("OpenBooster", card_index=index)
            return self._succeed(f"Opened {card.get('key')} for {render.money(cost)}")

        @self.mcp.tool(
            name="balatro_reroll_shop",
            description="Reroll the shop.",
            structured_output=False,
        )
        @self._exclusive
        def balatro_reroll_shop() -> str:
            self._begin("balatro_reroll_shop")
            self._require("Reroll", "reroll the shop")
            round_info = self._view().get("current_round") or {}
            cost = round_info.get("reroll_cost")
            self._apply("Reroll")
            return self._succeed(f"Rerolled the shop for {render.money(cost)}")

        @self.mcp.tool(
            name="balatro_reroll_boss",
            description="Reroll the boss blind.",
            structured_output=False,
        )
        @self._exclusive
        def balatro_reroll_boss() -> str:
            self._begin("balatro_reroll_boss")
            self._require("RerollBoss", "reroll the boss blind")
            self._apply("RerollBoss")
            return self._succeed("Rerolled the boss blind")

        @self.mcp.tool(
            name="balatro_sell_card",
            description="Sell an owned joker or consumable by id.",
            structured_output=False,
        )
        @self._exclusive
        def balatro_sell_card(card_id: int) -> str:
            self._begin("balatro_sell_card")
            area, index, card = self._owned_card(card_id)
            if card.get("sellable") is False:
                self._fail(f"{card.get('key')} ({card_id}) cannot be sold")
            sell_cost = card.get("sell_cost")
            self._apply("SellCard", area=area, card_index=index)
            return self._succeed(f"Sold {card.get('key')} for {render.money(sell_cost)}")

        @self.mcp.tool(
            name="balatro_use_consumable",
            description=(
                "Use an owned consumable by id. target_ids is the optional hand selection for a "
                "targeted tarot or spectral."
            ),
            structured_output=False,
        )
        @self._exclusive
        def balatro_use_consumable(card_id: int, target_ids: list[int] | None = None) -> str:
            self._begin("balatro_use_consumable")
            area, index, card = self._owned_card(card_id)
            if area != "consumables":
                self._fail(f"{card.get('key')} ({card_id}) is a joker; only consumables can be used")
            targets = self._target_indices(target_ids)
            self._apply("UseConsumable", card_index=index, target_indices=targets)
            return self._succeed(f"Used {card.get('key')}")

        @self.mcp.tool(
            name="balatro_pick_pack_card",
            description=(
                "Pick a card from the open pack by id. target_ids is the optional hand selection "
                "for a targeted tarot or spectral."
            ),
            structured_output=False,
        )
        @self._exclusive
        def balatro_pick_pack_card(card_id: int, target_ids: list[int] | None = None) -> str:
            self._begin("balatro_pick_pack_card")
            pack = self._view().get("pack")
            if not pack:
                self._fail(f"No pack is open in phase {self.engine.phase}")
            index = self._map_single_id(card_id, pack.get("cards") or [], "pack")
            targets = self._target_indices(target_ids)
            card = (pack.get("cards") or [])[index]
            self._apply("PickPackCard", card_index=index, target_indices=targets)
            return self._succeed(f"Picked {card.get('key')} from the pack")

        @self.mcp.tool(
            name="balatro_skip_pack",
            description="Skip the remaining picks in the open pack.",
            structured_output=False,
        )
        @self._exclusive
        def balatro_skip_pack() -> str:
            self._begin("balatro_skip_pack")
            self._require("SkipPack", "skip the pack")
            self._apply("SkipPack")
            return self._succeed("Skipped the pack")

        if self.wiki is not None:
            self._register_wiki()

    def _register_wiki(self) -> None:
        @self.mcp.tool(
            name="balatro_wiki_search",
            description=(
                "Search the Balatro wiki by title and text. Case does not matter. "
                "A page whose title equals the query is returned first under "
                "'Exact match'; pages that only mention it follow under "
                "'Related pages'. Read a page at balatro://wiki/<Title>."
            ),
            structured_output=False,
        )
        @self._exclusive
        def balatro_wiki_search(query: str, limit: int = 10) -> str:
            query = query.strip()
            if not query:
                raise ToolError("Invalid balatro_wiki_search: query must not be empty")
            limit = max(1, min(int(limit), 50))
            hits = self.wiki.search(query, limit=limit)
            return render.render_wiki_search(query, hits)

        @self.mcp.resource(
            "balatro://wiki/index",
            name="wiki_index",
            title="Wiki index",
            description="Every wiki page title.",
            mime_type="text/markdown",
        )
        @self._exclusive
        def wiki_index() -> str:
            return render.render_wiki_index(self.wiki.titles())

        @self.mcp.resource(
            "balatro://wiki/{title}",
            name="wiki_page",
            title="Wiki page",
            description="One wiki page by title.",
            mime_type="text/markdown",
        )
        @self._exclusive
        def wiki_page(title: str) -> str:
            page = self.wiki.page(title)
            if page is None:
                raise ResourceNotFoundError(
                    f"No wiki page titled {title!r}. Read balatro://wiki/index for the available titles."
                )
            return page

    def _register_control_route(self) -> None:
        @self.mcp.custom_route(
            "/control/agent-exit", methods=["POST"], include_in_schema=False
        )
        async def agent_exit(request: Request) -> Response:
            token = self.config.control_token
            if not token:
                return JSONResponse({"error": "control endpoint disabled"}, status_code=404)
            scheme, _, supplied = request.headers.get("authorization", "").partition(" ")
            if scheme.lower() != "bearer" or not hmac.compare_digest(
                token.encode("utf-8"), supplied.encode("utf-8")
            ):
                return JSONResponse(
                    {"error": "unauthorized"},
                    status_code=403,
                    headers={"Cache-Control": "no-store"},
                )
            try:
                result = self.finish_agent_exit()
            except Exception as exc:
                logger.warning("agent-exit finalization refused: %s", exc)
                return JSONResponse(
                    {"error": str(exc)},
                    status_code=409,
                    headers={"Cache-Control": "no-store"},
                )
            return JSONResponse(result, headers={"Cache-Control": "no-store"})

    # ------------------------------------------------------------------- tools

    def _begin(self, tool: str) -> None:
        if self._ended:
            raise ToolError(
                f"The run is over ({self.ended_reason}); no further actions are accepted. "
                "Read balatro://turn for the final state."
            )
        self._current_tool = tool
        self.tool_calls += 1

    def _view(self) -> dict[str, Any]:
        with self._lock:
            return self.engine.view()

    def _turn_text(self) -> str:
        with self._lock:
            view = self.engine.view()
            legal = self.engine.legal_actions()
            last = self.last_action
            ended = self.ended_reason
        return render.render_turn(view, legal, last, ended)

    def _legal_summary(self) -> str:
        labels = render.legal_action_labels(self.engine.legal_actions())
        return ", ".join(labels) if labels else "none (the run is over)"

    def _fail(self, message: str) -> NoReturn:
        message = message.strip()
        if not message.endswith("."):
            message += "."
        self.invalid_tool_calls += 1
        self.last_action = render.LastAction(self._current_tool or "balatro", False, message)
        self._maybe_finish()
        ending = f" The run has ended ({self.ended_reason})." if self._ended else ""
        legal = "none (the run is over)" if self._ended else self._legal_summary()
        raise ToolError(
            f"{message} Run unchanged. Phase: {self.engine.phase}. "
            f"Legal actions: {legal}.{ending}"
        )

    def _require(self, action: str, phrase: str) -> None:
        if action in self.engine.legal_actions():
            return
        self._fail(f"Cannot {phrase} in phase {self.engine.phase}")

    def _apply(self, name: str, **params: Any) -> ActionResult:
        try:
            action = build_action(name, **params)
        except (TypeError, ValueError) as exc:
            self._fail(f"Cannot build {name}: {exc}")
        result = self.engine.apply(action)
        if not result.ok:
            self._fail(f"The engine rejected {name}: {result.error}")
        return result

    def _succeed(self, message: str) -> str:
        message = message.strip()
        if not message.endswith("."):
            message += "."
        self.last_action = render.LastAction(self._current_tool or "balatro", True, message)
        self._maybe_finish()
        text = f"OK: {message}"
        if self.config.auto_context:
            uri = self._next_uri()
            text += f"\n\n## Next: {uri}\n\n{self._render_uri(uri)}"
        return text

    def _next_uri(self) -> str:
        if self._ended:
            return "balatro://turn"
        if self.engine.phase == "shop":
            return "balatro://shop"
        if self.engine.phase == "pack_opening":
            return "balatro://pack"
        return "balatro://turn"

    def _render_uri(self, uri: str) -> str:
        if uri == "balatro://turn":
            return self._turn_text()
        view = self._view()
        if uri == "balatro://hand":
            return render.render_hand(view)
        if uri == "balatro://jokers":
            return render.render_jokers(view)
        if uri == "balatro://consumables":
            return render.render_consumables(view)
        if uri == "balatro://shop":
            return render.render_shop(view)
        if uri == "balatro://pack":
            return render.render_pack(view)
        if uri == "balatro://deck":
            return render.render_deck(view)
        if uri == "balatro://ante":
            return render.render_ante(view)
        if uri == "balatro://run":
            return render.render_run(view)
        raise ValueError(f"unknown resource: {uri}")

    # ------------------------------------------------------------------ lookup

    def _map_ids(self, card_ids: Sequence[int], cards: Sequence[Mapping[str, Any]], area: str) -> list[int]:
        ids = [int(card["id"]) for card in cards]
        if not card_ids:
            self._fail(f"No card ids were given; {area} ids: {ids or 'none'}")
        if len(set(card_ids)) != len(card_ids):
            self._fail(f"card_ids contains a duplicate; {area} ids: {ids or 'none'}")
        index_by_id = {card_id: index for index, card_id in enumerate(ids)}
        missing = [card_id for card_id in card_ids if card_id not in index_by_id]
        if missing:
            self._fail(f"Card id(s) {missing} are not in the {area}; {area} ids: {ids or 'none'}")
        return [index_by_id[card_id] for card_id in card_ids]

    def _map_single_id(self, card_id: int, cards: Sequence[Mapping[str, Any]], area: str) -> int:
        ids = [int(card["id"]) for card in cards]
        for index, candidate in enumerate(ids):
            if candidate == card_id:
                return index
        self._fail(f"Card id {card_id} is not in the {area}; {area} ids: {ids or 'none'}")
        raise AssertionError("unreachable")

    def _target_indices(self, target_ids: Sequence[int] | None) -> tuple[int, ...] | None:
        if not target_ids:
            return None
        hand = self._view().get("hand") or []
        if not hand:
            self._fail("target_ids were given but the hand is empty")
        return tuple(self._map_ids(target_ids, hand, "hand"))

    def _shop_card(self, card_id: int) -> tuple[str, int, Mapping[str, Any]]:
        view = self._view()
        shop = view.get("shop")
        if not shop:
            self._fail(f"The shop is not open in phase {self.engine.phase}")
        for area, kind in (("jokers", "card"), ("boosters", "booster"), ("vouchers", "voucher")):
            for index, card in enumerate(shop.get(area) or []):
                if int(card["id"]) == card_id:
                    return kind, index, card
        ids = [
            int(card["id"])
            for area in ("jokers", "boosters", "vouchers")
            for card in (shop.get(area) or [])
        ]
        self._fail(f"Card id {card_id} is not in the shop; shop ids: {ids or 'none'}")
        raise AssertionError("unreachable")

    def _require_shop_kind(self, kind: str, card: Mapping[str, Any], expected: str) -> None:
        if kind == expected:
            return
        hints = {
            "card": "balatro_buy_card(card_id)",
            "booster": "balatro_open_booster(card_id)",
            "voucher": "balatro_redeem_voucher(card_id)",
        }
        self._fail(
            f"Card {card.get('key')} ({card.get('id')}) is a {kind} in the shop; "
            f"use {hints[kind]} instead"
        )

    def _owned_card(self, card_id: int) -> tuple[str, int, Mapping[str, Any]]:
        view = self._view()
        for area in ("jokers", "consumables"):
            for index, card in enumerate(view.get(area) or []):
                if int(card["id"]) == card_id:
                    return area, index, card
        ids = [
            int(card["id"])
            for area in ("jokers", "consumables")
            for card in (view.get(area) or [])
        ]
        self._fail(f"Card id {card_id} is not owned; owned ids: {ids or 'none'}")
        raise AssertionError("unreachable")

    def _reorder(self, order: Sequence[int], area: str) -> str:
        cards = self._view().get(area) or []
        current = [int(card["id"]) for card in cards]
        if not current:
            if order:
                self._fail(f"The {area} are empty; order must be []")
            return self._succeed(f"The {area} are empty; nothing to reorder")
        if len(order) != len(current) or sorted(order) != sorted(current):
            self._fail(
                f"order must list every {area} card id exactly once, in left-to-right order; "
                f"current {area} ids: {current}"
            )
        if list(order) == current:
            return self._succeed(f"The {area} are already in that order")

        swap = "SwapHandLeft" if area == "hand" else "SwapJokersLeft"
        self._require(swap, f"reorder the {area}")
        working = list(current)
        swaps = 0
        for position, target in enumerate(order):
            if working[position] == target:
                continue
            found = working.index(target, position)
            for index in range(found, position, -1):
                self._apply(swap, idx=index)
                working[index], working[index - 1] = working[index - 1], working[index]
                swaps += 1
        return self._succeed(f"Reordered the {area} with {swaps} swap(s)")

    # ------------------------------------------------------------------ result

    def _maybe_finish(self) -> None:
        if self._ended:
            return
        if self.engine.finished:
            result = self.engine.result()
            self.ended_reason = "won" if result["won"] or result["max_ante"] > 8 else "game_over"
        elif self.config.max_steps is not None and self.tool_calls >= self.config.max_steps:
            self.ended_reason = "step_budget"
        else:
            return
        self._ended = True
        self.final_result = self._payload()
        self._write_result(self.final_result)

    def finish_agent_exit(self) -> dict[str, Any]:
        """Record the server's current state after a confirmed voluntary exit.

        A terminal game or the step budget keeps its own reason. Otherwise the
        run ends as ``agent_exit``. The event log must already be complete, so a
        crash or a truncated log can never be turned into a result.
        """
        with self._lock:
            self._maybe_finish()
            if self._ended:
                self._record_finish_if_ready()
                if self.final_result is None or not self._finish_written:
                    raise RuntimeError("the event log has no result frame")
                return dict(self.final_result)
            if not self._initial_written:
                raise RuntimeError("the event log has no start frame")
            events = read_event_stream(self._events_path())
            if events is None:
                raise RuntimeError("the event log is incomplete or truncated")
            if (
                events[0].get("kind") != LIFECYCLE_KIND
                or events[0].get("name") != INITIAL_EVENT
                or [event.get("seq") for event in events] != list(range(1, len(events) + 1))
            ):
                raise RuntimeError("the event log is not a fresh, contiguous stream")
            self.ended_reason = "agent_exit"
            self._ended = True
            self.final_result = self._payload()
            self._write_result(self.final_result)
            self._record_finish_if_ready()
            if not self._finish_written:
                raise RuntimeError("could not write the result frame")
            return dict(self.final_result)

    def _payload(self) -> dict[str, Any]:
        result = self.engine.result()
        won = bool(result["won"] or int(result["max_ante"]) > 8)
        return {
            "schema": SCHEMA,
            "seed": result["seed"],
            "deck": result["deck"],
            "stake": result["stake"],
            "ended": self.ended_reason,
            "won": won,
            "phase": result["phase"],
            "max_ante": max(int(result["max_ante"]), self._highest_ante),
            "rounds_played": result["rounds_played"],
            "best_hand": result["best_hand"],
            "best_hand_name": result["best_hand_name"],
            "hands_played": result["hands_played"],
            "dollars": result["dollars"],
            "blinds_seen": result["blinds_seen"],
            "steps": result["steps"],
            "tool_calls": self.tool_calls,
            "invalid_tool_calls": self.invalid_tool_calls,
            "state_hash": result["state_hash"],
        }

    def _write_result(self, payload: Mapping[str, Any]) -> None:
        if self._result_written:
            return
        self._result_written = True
        path = self.config.result_path
        if path is None:
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
        try:
            temporary.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
            os.replace(temporary, path)
        finally:
            if temporary.exists():
                temporary.unlink()

    def _excluded_note_paths(self) -> list[Path]:
        paths = [self.config.result_path] if self.config.result_path is not None else []
        events = self._events_path()
        if events is not None:
            paths.append(events)
        return paths


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="balatro-bench", description="MCP server for one Balatro run.")
    parser.add_argument(
        "--no-auto-context",
        action="store_true",
        help="Do not append a ## Next section to successful tool results.",
    )
    parser.add_argument(
        "--transport",
        choices=("stdio", "streamable-http"),
        default="stdio",
        help="stdio for one client process, streamable-http to serve over the network.",
    )
    parser.add_argument("--host", default="127.0.0.1", help="HTTP bind address.")
    parser.add_argument("--port", type=int, default=8000, help="HTTP port.")
    args = parser.parse_args(argv)
    try:
        config = Config.from_env()
        if args.no_auto_context:
            config = replace(config, auto_context=False)
        server = BenchServer(config)
    except Exception as exc:
        print(f"balatro-bench: {exc}", file=sys.stderr)
        raise SystemExit(2) from exc
    server.run(transport=args.transport, host=args.host, port=args.port)


if __name__ == "__main__":
    main()
