"""Thin wrapper around the headless Balatro engine (jackdaw).

The engine is the single source of truth for the run. Everything the agent is
allowed to see goes through :meth:`Engine.view`; everything it is allowed to do
goes through :meth:`Engine.apply`. Nothing else on the engine object is exposed
to the MCP layer.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from typing import Any

from jackdaw.core import Game
import jackdaw.engine.actions as A

TERMINAL_PHASES = frozenset({"game_over", "won"})

#: Engine entry points that mutate or peek at hidden state. They exist on the
#: engine object because the engine is also a research tool; none of them is
#: reachable through this module's public surface.
FORBIDDEN_ENGINE_METHODS = frozenset(
    {
        "debug_add",
        "debug_clear_forced_selection",
        "debug_restock_shop",
        "debug_set",
        "debug_set_blind_disabled",
        "debug_set_hand",
        "preview_play",
        "replace_state",
        "replace_view",
        "replace_views",
        "apply_setup",
        "from_dict",
        "from_player_view",
        "freeze",
    }
)

#: How the engine names each phase, for callers that want to branch on it.
PHASES = (
    "blind_select",
    "selecting_hand",
    "round_eval",
    "shop",
    "pack_opening",
    "game_over",
    "won",
)


@dataclass(frozen=True)
class ActionResult:
    """Outcome of one applied action."""

    ok: bool
    action: str
    error: str | None = None
    detail: dict[str, Any] = field(default_factory=dict)


class Engine:
    """One Balatro run, driven one action at a time.

    ``view_key`` seeds the per-run card ids handed to the agent. Ids stay stable
    while the agent can follow a card and change when it loses track of it, so
    they carry no information about the card's identity.
    """

    def __init__(
        self,
        seed: str,
        *,
        deck: str = "b_red",
        stake: int = 1,
        view_key: int | None = None,
    ) -> None:
        self.seed = seed
        self.deck = deck
        self.stake = stake
        self.view_key = view_key if view_key is not None else random.getrandbits(64)
        self._game = Game.new(deck, stake, seed)
        self._game.record_scoring = True
        self._steps = 0
        self._best_hand = 0
        self._best_hand_name: str | None = None
        self._max_ante = int(self._game.ante)
        self._rounds_cleared = 0
        self._blinds_seen: list[str] = []

    # ------------------------------------------------------------------ read

    @property
    def phase(self) -> str:
        return str(self._game.phase)

    @property
    def won(self) -> bool:
        # jackdaw 1.3.0 marks the winning-ante boss won before it checks
        # game_over, so a terminal game_over is always a loss. A run that is
        # still playing settles as a win once it has crossed the ante boundary
        # or the engine records the clear; neither looks at the score.
        if self.phase == "game_over":
            return False
        if self.phase == "won":
            return True
        return self._max_ante > 8 or bool(self._game.won)

    @property
    def finished(self) -> bool:
        # jackdaw keeps playing endless mode after the Ante 8 boss falls, so the
        # phase alone never reports the win; the ante boundary and the engine's
        # own won flag settle the night here.
        return self.phase in TERMINAL_PHASES or self.won

    @property
    def steps(self) -> int:
        return self._steps

    def view(self) -> dict[str, Any]:
        """What a player can see of the run right now."""
        view = self._game.player_view(key=self.view_key)
        run = view.get("run")
        if isinstance(run, dict):
            run["won"] = self.won
        return view

    def legal_actions(self) -> list[str]:
        """Names of the action kinds the engine accepts in the current phase."""
        return sorted({type(a).__name__ for a in self._game.legal_actions()})

    def state_hash(self) -> str:
        return str(self._game.state_hash())

    # ----------------------------------------------------------------- write

    def apply(self, action: Any) -> ActionResult:
        """Apply one engine action, recording progress. Never raises for rule errors."""
        name = type(action).__name__
        if self.finished:
            return ActionResult(False, name, "RUN_FINISHED", {"phase": self.phase})
        try:
            self._game.step(action)
        except Exception as exc:  # engine raises IllegalActionError and friends
            return ActionResult(False, name, f"{type(exc).__name__}: {exc}")
        self._steps += 1
        self._record_progress()
        return ActionResult(True, name)

    def _record_progress(self) -> None:
        game = self._game
        self._max_ante = max(self._max_ante, int(game.ante))
        last = game.last_score
        if last is not None:
            total = int(getattr(last, "total", 0) or 0)
            if total > self._best_hand:
                self._best_hand = total
                self._best_hand_name = getattr(last, "hand_type", None)
        blind = getattr(game, "blind", None)
        key = getattr(blind, "key", None) if blind is not None else None
        if key and (not self._blinds_seen or self._blinds_seen[-1] != key):
            self._blinds_seen.append(str(key))

    # ---------------------------------------------------------------- result

    def result(self) -> dict[str, Any]:
        """Authoritative run summary, read from the engine rather than the agent."""
        game = self._game
        return {
            "seed": self.seed,
            "deck": self.deck,
            "stake": self.stake,
            "phase": self.phase,
            "won": self.won,
            "max_ante": self._max_ante,
            "rounds_played": int(game.round),
            "steps": self._steps,
            "best_hand": self._best_hand,
            "best_hand_name": self._best_hand_name,
            "hands_played": int((self.view().get("game") or {}).get("hands_played", 0) or 0),
            "dollars": int(getattr(game, "dollars", 0) or 0),
            "blinds_seen": list(self._blinds_seen),
            "state_hash": self.state_hash(),
        }


def build_action(name: str, **params: Any) -> Any:
    """Build one engine action by its class name.

    Card and slot parameters are normalised to the tuples the engine expects.
    """
    cls = getattr(A, name, None)
    if cls is None or not isinstance(cls, type):
        raise ValueError(f"unknown action: {name}")
    if cls not in _ACTION_CLASSES:
        raise ValueError(f"action not allowed: {name}")
    for key in ("card_indices", "target_indices"):
        if key in params and params[key] is not None:
            params[key] = tuple(int(i) for i in params[key])
    return cls(**params)


_ACTION_CLASSES: frozenset[type] = frozenset(
    {
        A.SelectBlind,
        A.SkipBlind,
        A.PlayHand,
        A.Discard,
        A.SortHand,
        A.SwapHandLeft,
        A.SwapHandRight,
        A.SwapJokersLeft,
        A.SwapJokersRight,
        A.CashOut,
        A.NextRound,
        A.BuyCard,
        A.RedeemVoucher,
        A.OpenBooster,
        A.Reroll,
        A.RerollBoss,
        A.SellCard,
        A.UseConsumable,
        A.PickPackCard,
        A.SkipPack,
        A.BuyAndUse,
    }
)

#: Action names :func:`build_action` accepts.
ACTION_NAMES: tuple[str, ...] = tuple(sorted(c.__name__ for c in _ACTION_CLASSES))
