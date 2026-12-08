"""Markdown views of one Balatro run.

Everything here comes from :meth:`balatro_bench.engine.Engine.view` and the
server's own record of the last tool call. Hidden engine state never reaches
these functions, so a rendering bug cannot leak information the player would
not see.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence
from urllib.parse import quote

SUIT_SYMBOLS = {
    "S": "♠",
    "H": "♥",
    "C": "♣",
    "D": "♦",
}
SUIT_ORDER = {"S": 0, "H": 1, "C": 2, "D": 3}
RANK_SYMBOLS = {
    "A": "A",
    "K": "K",
    "Q": "Q",
    "J": "J",
    "T": "T",
    "9": "9",
    "8": "8",
    "7": "7",
    "6": "6",
    "5": "5",
    "4": "4",
    "3": "3",
    "2": "2",
}
RANK_ORDER = {
    "A": 14,
    "K": 13,
    "Q": 12,
    "J": 11,
    "T": 10,
    "9": 9,
    "8": 8,
    "7": 7,
    "6": 6,
    "5": 5,
    "4": 4,
    "3": 3,
    "2": 2,
}
HAND_ORDER = (
    "High Card",
    "Pair",
    "Two Pair",
    "Three of a Kind",
    "Straight",
    "Flush",
    "Full House",
    "Four of a Kind",
    "Straight Flush",
    "Five of a Kind",
    "Flush House",
    "Flush Five",
)
HAND_ORDER_INDEX = {name: index for index, name in enumerate(HAND_ORDER)}

LEGAL_LABELS: dict[str, str] = {
    "SelectBlind": "balatro_select_blind()",
    "SkipBlind": "balatro_skip_blind()",
    "PlayHand": "balatro_play_hand(card_ids)",
    "Discard": "balatro_discard_hand(card_ids)",
    "SortHand": 'balatro_sort_hand(mode="rank"|"suit")',
    "SwapHandLeft": "balatro_reorder_hand(order)",
    "SwapHandRight": "balatro_reorder_hand(order)",
    "CashOut": "balatro_cash_out()",
    "NextRound": "balatro_next_round()",
    "BuyCard": "balatro_buy_card(card_id)",
    "BuyAndUse": "balatro_buy_and_use(card_id, target_ids?)",
    "RedeemVoucher": "balatro_redeem_voucher(card_id)",
    "OpenBooster": "balatro_open_booster(card_id)",
    "Reroll": "balatro_reroll_shop()",
    "RerollBoss": "balatro_reroll_boss()",
    "SellCard": "balatro_sell_card(card_id)",
    "UseConsumable": "balatro_use_consumable(card_id, target_ids?)",
    "PickPackCard": "balatro_pick_pack_card(card_id, target_ids?)",
    "SkipPack": "balatro_skip_pack()",
    "SwapJokersLeft": "balatro_reorder_jokers(order)",
    "SwapJokersRight": "balatro_reorder_jokers(order)",
}
LEGAL_ORDER = {label: index for index, label in enumerate(dict.fromkeys(LEGAL_LABELS.values()))}


@dataclass(frozen=True)
class LastAction:
    """The server's record of the most recent game-action tool call."""

    tool: str
    ok: bool
    message: str


def num(value: Any) -> str:
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, float):
        if value.is_integer():
            return str(int(value))
        return f"{value:.2f}".rstrip("0").rstrip(".")
    return str(value)


def money(value: Any) -> str:
    return f"${num(value)}"


def _ability_summary(card: Mapping[str, Any]) -> str:
    ability = card.get("ability") or {}
    if not isinstance(ability, Mapping):
        return ""
    items: list[str] = []
    defaults = {"x_mult": 1, "h_x_mult": 1}
    for key, value in ability.items():
        if key in {"forced_selection", "hands_played_at_create"}:
            continue
        if value is None or value == 0 or value == {} or value == []:
            continue
        if key in defaults and value == defaults[key]:
            continue
        if key == "extra" or isinstance(value, Mapping):
            if isinstance(value, Mapping):
                nested = {k: v for k, v in value.items() if v not in (None, 0, {}, [])}
                if nested:
                    items.append(f"{key}={json.dumps(nested, separators=(',', ':'), sort_keys=True)}")
            else:
                items.append(f"{key}={num(value)}")
            continue
        items.append(f"{key}={num(value)}")
    return "{" + ", ".join(items) + "}" if items else ""


def card_label(card: Mapping[str, Any], *, include_ability: bool = True) -> str:
    """One compact label for a card, using only fields the view exposes."""
    if card.get("face_down"):
        return "face down"

    front = card.get("front")
    key = card.get("key")
    if front:
        parts = str(front).split("_", 1)
        suit = SUIT_SYMBOLS.get(parts[0], parts[0])
        rank = RANK_SYMBOLS.get(parts[1], parts[1]) if len(parts) > 1 else "?"
        bits = [f"{suit}{rank}"]
        if key and key != "c_base":
            bits.append(str(key))
    else:
        bits = [str(key or "?")]

    edition = card.get("edition")
    if edition:
        bits.append(str(edition))
    seal = card.get("seal")
    if seal:
        bits.append(f"{seal} seal")
    perma_bonus = int(card.get("perma_bonus") or 0)
    if perma_bonus:
        bits.append(f"perma +{perma_bonus}")
    stickers = card.get("stickers") or {}
    if stickers.get("eternal"):
        bits.append("eternal")
    if stickers.get("perishable"):
        tally = stickers.get("perish_tally")
        bits.append(f"perishable {num(tally)}" if tally is not None else "perishable")
    if stickers.get("rental"):
        bits.append("rental")
    if card.get("debuff"):
        bits.append("DEBUFFED")

    if not front and include_ability:
        summary = _ability_summary(card)
        if summary:
            bits.append(summary)
    return " · ".join(bits)


def _card_line(card: Mapping[str, Any], *, cost: bool = False) -> str:
    bits = [card_label(card, include_ability=not cost)]
    if cost and card.get("cost") is not None:
        bits.append(money(card["cost"]))
        summary = _ability_summary(card) if not card.get("front") else ""
        if summary:
            bits.append(summary)
    card_id = card.get("id")
    if card_id is None:
        return "- " + " · ".join(bits)
    return f"- `{int(card_id)}` " + " · ".join(bits)


def _card_lines(cards: Sequence[Mapping[str, Any]], empty: str, *, cost: bool = False) -> list[str]:
    if not cards:
        return [empty]
    return [_card_line(card, cost=cost) for card in cards]


def legal_action_labels(names: Iterable[str]) -> list[str]:
    labels = {LEGAL_LABELS[name] for name in names if name in LEGAL_LABELS}
    return sorted(labels, key=lambda label: LEGAL_ORDER[label])


def render_turn(
    view: Mapping[str, Any],
    legal_actions: Iterable[str],
    last_action: LastAction | None = None,
    ended_reason: str | None = None,
) -> str:
    game = view.get("game") or {}
    round_info = view.get("current_round") or {}
    phase = view.get("phase")
    lines = [
        "# Turn",
        "",
        f"Phase: {phase}",
        f"Ante: {num(game.get('ante'))} · Round: {num(game.get('round'))} · Money: {money(game.get('dollars'))}",
    ]

    blind = view.get("blind")
    if blind:
        lines.append(
            "Blind: "
            f"{blind.get('name')} ({blind.get('key')}) · "
            f"{num(game.get('chips'))} / {num(blind.get('chips'))} chips · "
            f"hands left: {num(round_info.get('hands_left'))} · "
            f"discards left: {num(round_info.get('discards_left'))}"
        )
    else:
        blinds = view.get("blinds") or {}
        on_deck = game.get("blind_on_deck")
        info = blinds.get(on_deck) or {}
        state = info.get("state")
        if state in ("Defeated", "Skipped"):
            lines.append(
                f"Blind: {on_deck} Blind {str(state).lower()} · "
                f"{num(game.get('chips'))} / {num(info.get('chips'))} chips · "
                f"hands left: {num(round_info.get('hands_left'))} · "
                f"discards left: {num(round_info.get('discards_left'))}"
            )
        else:
            lines.append(
                f"Blind: none active · next: {on_deck} Blind ({info.get('key')}, "
                f"target {num(info.get('chips'))}) · "
                f"hands left: {num(round_info.get('hands_left'))} · "
                f"discards left: {num(round_info.get('discards_left'))}"
            )

    labels = [] if ended_reason else legal_action_labels(legal_actions)
    lines += ["", "## Legal actions"]
    lines += [f"- `{label}`" for label in labels] if labels else ["- none (the run is over)"]

    hand = view.get("hand") or []
    lines += ["", f"## Hand ({len(hand)} cards)"]
    lines += _card_lines(hand, "(empty)")

    jokers = view.get("jokers") or []
    joker_slots = game.get("joker_slots")
    lines += ["", f"## Jokers ({len(jokers)}/{num(joker_slots)})"]
    lines += _card_lines(jokers, "(none)")

    consumables = view.get("consumables") or []
    consumable_slots = game.get("consumable_slots")
    lines += ["", f"## Consumables ({len(consumables)}/{num(consumable_slots)})"]
    lines += _card_lines(consumables, "(none)")

    if phase == "shop" and view.get("shop"):
        shop = view["shop"]
        lines += [
            "",
            "Shop: "
            f"{len(shop.get('jokers') or [])} cards · "
            f"{len(shop.get('boosters') or [])} boosters · "
            f"{len(shop.get('vouchers') or [])} vouchers · see balatro://shop",
        ]
    if phase == "pack_opening" and view.get("pack"):
        pack = view["pack"]
        lines += [
            "",
            f"Pack: {pack.get('kind')} · {num(pack.get('choices_remaining'))} choices left · "
            "see balatro://pack",
        ]

    lines += ["", "## Last action"]
    if last_action is None:
        lines.append("No action yet.")
    else:
        outcome = "ok" if last_action.ok else "rejected"
        lines.append(f"`{last_action.tool}` - {outcome}: {last_action.message}")

    if ended_reason:
        lines += ["", "## Run over", f"Ended: {ended_reason} · won: {num(bool((view.get('run') or {}).get('won')))}"]
    return "\n".join(lines)


def render_hand(view: Mapping[str, Any]) -> str:
    hand = view.get("hand") or []
    lines = [f"# Hand ({len(hand)} cards)", ""]
    lines += _card_lines(hand, "Hand is empty.")

    levels = [
        (name, info)
        for name, info in (view.get("hands") or {}).items()
        if isinstance(info, Mapping) and info.get("visible")
    ]
    if levels:
        lines += [
            "",
            "## Hand levels",
            "",
            "| Hand | Level | Chips | Mult | Played |",
            "| --- | ---: | ---: | ---: | ---: |",
        ]
        levels.sort(key=lambda item: HAND_ORDER_INDEX.get(item[0], len(HAND_ORDER)))
        for name, info in levels:
            lines.append(
                f"| {name} | {num(info.get('level'))} | {num(info.get('chips'))} | "
                f"{num(info.get('mult'))} | {num(info.get('played'))} |"
            )
    return "\n".join(lines)


def render_jokers(view: Mapping[str, Any]) -> str:
    jokers = view.get("jokers") or []
    slots = (view.get("game") or {}).get("joker_slots")
    lines = [f"# Jokers ({len(jokers)}/{num(slots)})", ""]
    lines += _card_lines(jokers, "(no jokers)")
    return "\n".join(lines)


def render_consumables(view: Mapping[str, Any]) -> str:
    consumables = view.get("consumables") or []
    slots = (view.get("game") or {}).get("consumable_slots")
    lines = [f"# Consumables ({len(consumables)}/{num(slots)})", ""]
    lines += _card_lines(consumables, "(no consumables)")
    return "\n".join(lines)


def _deck_key(card: Mapping[str, Any]) -> tuple[Any, ...]:
    stickers = card.get("stickers") or {}
    return (
        card.get("front") or "",
        card.get("key") or "",
        card.get("edition") or "",
        card.get("seal") or "",
        int(card.get("perma_bonus") or 0),
        bool(stickers.get("eternal")),
        bool(stickers.get("perishable")),
        bool(stickers.get("rental")),
    )


def _deck_sort_key(item: tuple[tuple[Any, ...], int, Mapping[str, Any]]) -> tuple[Any, ...]:
    group_key, _, card = item
    front = card.get("front")
    if front:
        parts = str(front).split("_", 1)
        suit = parts[0]
        rank = parts[1] if len(parts) > 1 else ""
        return (0, SUIT_ORDER.get(suit, 9), -RANK_ORDER.get(rank, 0), str(front), group_key)
    return (1, 9, 0, str(card.get("key") or ""), group_key)


def render_deck(view: Mapping[str, Any]) -> str:
    remaining = [card for card in (view.get("deck") or []) if card.get("remaining", True)]
    counts: dict[tuple[Any, ...], tuple[int, Mapping[str, Any]]] = {}
    for card in remaining:
        key = _deck_key(card)
        count, _ = counts.get(key, (0, card))
        counts[key] = (count + 1, card)

    deck_size = view.get("deck_size")
    discard_size = view.get("discard_size", 0)
    lines = [
        "# Deck",
        "",
        f"Cards in deck: {num(deck_size if deck_size is not None else len(remaining))} · "
        f"Discard pile: {num(discard_size)}",
        "",
        "Remaining cards, as a multiset. Draw order is not shown.",
        "",
    ]
    if not counts:
        lines.append("(no cards left in the draw pile)")
    else:
        items = [(key, count, card) for key, (count, card) in counts.items()]
        items.sort(key=_deck_sort_key)
        for _, count, card in items:
            prefix = f"{count}× " if count > 1 else ""
            lines.append(f"- {prefix}{card_label(card)}")
    return "\n".join(lines)


def render_shop(view: Mapping[str, Any]) -> str:
    shop = view.get("shop")
    if not shop:
        return f"# Shop\n\nPhase: {view.get('phase')}\n\nNo shop is open."
    game = view.get("game") or {}
    round_info = view.get("current_round") or {}
    lines = [
        "# Shop",
        "",
        f"Phase: {view.get('phase')}",
        f"Money: {money(game.get('dollars'))} · "
        f"Reroll: {money(round_info.get('reroll_cost'))} · "
        f"Free rerolls: {num(round_info.get('free_rerolls'))}",
        "",
        f"## Cards for sale ({len(shop.get('jokers') or [])})",
    ]
    lines += _card_lines(shop.get("jokers") or [], "(none)", cost=True)
    lines += ["", f"## Boosters ({len(shop.get('boosters') or [])})"]
    lines += _card_lines(shop.get("boosters") or [], "(none)", cost=True)
    lines += ["", f"## Vouchers ({len(shop.get('vouchers') or [])})"]
    lines += _card_lines(shop.get("vouchers") or [], "(none)", cost=True)
    return "\n".join(lines)


def render_pack(view: Mapping[str, Any]) -> str:
    pack = view.get("pack")
    if not pack:
        return f"# Pack\n\nPhase: {view.get('phase')}\n\nNo pack is open."
    lines = [
        f"# Pack: {pack.get('kind')}",
        "",
        f"Phase: {view.get('phase')}",
        f"Choices remaining: {num(pack.get('choices_remaining'))}",
        "",
        f"## Cards ({len(pack.get('cards') or [])})",
    ]
    lines += _card_lines(pack.get("cards") or [], "(none)")
    hand = view.get("hand") or []
    lines += ["", f"## Hand for targets ({len(hand)} cards)"]
    lines += _card_lines(hand, "(empty)")
    return "\n".join(lines)


def render_ante(view: Mapping[str, Any]) -> str:
    game = view.get("game") or {}
    run = view.get("run") or {}
    blinds = view.get("blinds") or {}
    lines = [
        f"# Ante {num(game.get('ante'))}",
        "",
        f"Blind on deck: {game.get('blind_on_deck')} · "
        f"Money: {money(game.get('dollars'))} · Round: {num(game.get('round'))}",
        f"Win ante: {num(run.get('win_ante'))} · Won: {num(bool(run.get('won')))}",
        "",
        "| Blind | State | Target | Tag |",
        "| --- | --- | ---: | --- |",
    ]
    for name in ("Small", "Big", "Boss"):
        info = blinds.get(name)
        if not info:
            continue
        lines.append(
            f"| {name} | {info.get('state')} | {num(info.get('chips'))} | "
            f"{info.get('tag') or 'none'} |"
        )
    return "\n".join(lines)


def render_run(view: Mapping[str, Any]) -> str:
    game = view.get("game") or {}
    run = view.get("run") or {}
    lines = [
        "# Run",
        "",
        f"Deck: {run.get('back')} · Stake: {num(run.get('stake'))} · "
        f"Win ante: {num(run.get('win_ante'))}",
        f"Ante: {num(game.get('ante'))} · Round: {num(game.get('round'))} · "
        f"Money: {money(game.get('dollars'))}",
        f"Joker slots: {num(game.get('joker_slots'))} · "
        f"Consumable slots: {num(game.get('consumable_slots'))} · "
        f"Hand size: {num(game.get('hand_size'))}",
        f"Most played hand: {game.get('most_played_hand')} · "
        f"Skips: {num(game.get('skips'))} · Won: {num(bool(run.get('won')))}",
    ]

    vouchers = view.get("vouchers") or []
    lines += ["", "## Vouchers"]
    lines += [f"- {voucher.get('key')}" for voucher in vouchers] if vouchers else ["(none)"]

    tags = view.get("tags") or []
    lines += ["", "## Tags"]
    lines += [f"- {tag}" for tag in tags] if tags else ["(none)"]
    return "\n".join(lines)


def render_notes(run_dir: Path, exclude: Iterable[Path] = ()) -> str:
    excluded = {path.resolve() for path in exclude}
    lines = ["# Notes", "", f"Run directory: `{run_dir}`", ""]
    try:
        files = sorted((path for path in run_dir.iterdir() if path.is_file()), key=lambda path: path.name)
    except OSError:
        files = []
    files = [path for path in files if path.resolve() not in excluded]
    if not files:
        lines.append("No note files yet.")
        return "\n".join(lines)

    for path in files:
        lines += [f"## {path.name}", ""]
        try:
            data = path.read_bytes()
        except OSError as exc:
            lines += [f"(unreadable: {exc})", ""]
            continue
        if b"\x00" in data:
            lines += [f"(binary file, {len(data)} bytes)", ""]
            continue
        text = data.decode("utf-8", errors="replace").rstrip()
        lines += [text or "(empty)", ""]
    return "\n".join(lines).rstrip() + "\n"


def wiki_uri(title: str) -> str:
    return "balatro://wiki/" + quote(str(title), safe="")


def render_wiki_index(titles: Sequence[str]) -> str:
    lines = ["# Wiki index", "", f"{len(titles)} pages.", ""]
    if not titles:
        lines.append("No pages.")
        return "\n".join(lines)
    for title in titles:
        lines.append(f"- **{title}** · `{wiki_uri(title)}`")
    return "\n".join(lines)


def render_wiki_search(query: str, hits: Sequence[Any]) -> str:
    lines = [f'# Wiki search: "{query}"', ""]
    if not hits:
        lines.append("No pages matched.")
        return "\n".join(lines)
    exact = [hit for hit in hits if getattr(hit, "exact", False)]
    fuzzy = [hit for hit in hits if not getattr(hit, "exact", False)]

    def entry(hit: Any, label: str) -> None:
        title = getattr(hit, "title", "")
        snippet = " ".join(str(getattr(hit, "snippet", "")).split())
        if len(snippet) > 400:
            snippet = snippet[:397] + "..."
        lines.append(f"- **{title}** ({label})")
        if snippet:
            lines.append(f"  {snippet}")
        lines.append(f"  Read: `{wiki_uri(title)}`")

    if exact:
        lines.append("## Exact match")
        lines.append("")
        for hit in exact:
            entry(hit, "exact title")
        lines.append("")
    if fuzzy:
        lines.append("## Related pages")
        lines.append("")
        lines.append("These mention the query but are not the page it names.")
        lines.append("")
        for hit in fuzzy:
            entry(hit, "mentions")
    return "\n".join(lines)
