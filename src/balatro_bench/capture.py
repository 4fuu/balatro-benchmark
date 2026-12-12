"""Authoritative state frames captured while a run is played.

The live server and the offline replay backfill share these helpers, so the
two writers emit exactly the same snapshot shape.
"""

from __future__ import annotations

from typing import Any, Mapping

from . import render

#: Tools whose successful calls carry no replay snapshot.
GAME_TOOLS_SKIP = frozenset({"balatro_wiki_search"})

#: Tools that consume cards from the hand before the action executes.
PRE_ACTION_TOOLS = frozenset({"balatro_play_hand", "balatro_discard_hand"})


def _card(card: Mapping[str, Any]) -> dict[str, Any]:
    return {
        key: card.get(key)
        for key in ("id", "rank", "suit", "key", "debuff", "edition", "seal", "face_down")
    }


def game_snapshot(view: Mapping[str, Any]) -> dict[str, Any]:
    """The replay-frame snapshot of the game at ``view``."""
    game = view.get("game") or {}
    return {
        "phase": view.get("phase"),
        "ante": game.get("ante"),
        "round": (view.get("current_round") or {}).get("round"),
        "dollars": game.get("dollars"),
        "hand": [_card(card) for card in view.get("hand") or []],
        "jokers": [
            {key: joker.get(key) for key in ("id", "key", "name", "edition", "stickers")}
            for joker in view.get("jokers") or []
        ],
        "consumables": [
            {key: consumable.get(key) for key in ("id", "key", "name")}
            for consumable in view.get("consumables") or []
        ],
        "hand_levels": {
            hand: level.get("level") for hand, level in (view.get("hands") or {}).items()
        },
        "vouchers": [
            voucher
            if isinstance(voucher, str)
            else {key: voucher.get(key) for key in ("key", "name")}
            for voucher in view.get("vouchers") or []
        ],
        "shop": view.get("shop"),
        "tags": view.get("tags"),
        "last_score": view.get("last_score"),
        "blind": {
            key: (view.get("blind") or {}).get(key) for key in ("key", "name", "chips")
        },
    }


def pre_action(
    name: str, arguments: Mapping[str, Any], view: Mapping[str, Any]
) -> dict[str, list[str]] | None:
    """Hand labels captured before a play or discard, or ``None`` for other tools.

    Card ids reach the tools as either integers or numeric strings, while the
    view always uses integers, so both sides are compared as strings.
    """
    if name not in PRE_ACTION_TOOLS:
        return None
    ids = {str(card_id) for card_id in arguments.get("card_ids") or []}
    hand = view.get("hand") or []

    def label(card: Mapping[str, Any]) -> str:
        return render.card_label(card, include_ability=False).split(" · ")[0]

    return {
        "played_labels": [
            label(card) for card in hand if str(card.get("id")) in ids
        ],
        "debuffed_labels": [label(card) for card in hand if card.get("debuff")],
    }
