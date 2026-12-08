"""A scripted greedy bot that drives the MCP server from the client side.

It uses only the rendered resources and tool results: hand cards are chosen by
their visible rank and suit, never through a hidden engine call.
"""

from __future__ import annotations

import itertools
import re
from dataclasses import dataclass, field
from typing import Any

from mcp import Client

RANK_VALUE = {"2": 2, "3": 3, "4": 4, "5": 5, "6": 6, "7": 7, "8": 8, "9": 9, "T": 10, "J": 11, "Q": 12, "K": 13, "A": 14}


@dataclass
class BotReport:
    calls: int = 0
    errors: list[str] = field(default_factory=list)
    phases: list[str] = field(default_factory=list)
    final_phase: str = ""


def result_text(result: Any) -> str:
    return "\n".join(block.text for block in result.content if getattr(block, "text", None) is not None)


async def read_resource(client: Client, uri: str) -> str:
    result = await client.read_resource(uri)
    return result.contents[0].text


def parse_phase(text: str) -> str:
    for line in text.splitlines():
        if line.startswith("Phase: "):
            return line.split(": ", 1)[1].strip()
    raise AssertionError(f"no phase in:\n{text[:500]}")


def next_context(text: str) -> tuple[str, str] | None:
    marker = "## Next: "
    if marker not in text:
        return None
    tail = text.split(marker, 1)[1]
    uri, _, body = tail.partition("\n")
    return uri.strip(), body.lstrip("\n")


def parse_hand(text: str) -> list[tuple[int, str | None, str | None]]:
    cards: list[tuple[int, str | None, str | None]] = []
    in_hand = False
    for line in text.splitlines():
        if line.startswith("## Hand"):
            in_hand = True
            continue
        if in_hand and line.startswith("## "):
            break
        if not in_hand:
            continue
        match = re.match(r"- `(\d+)` (?:(♠|♥|♣|♦)(\S+))?", line)
        if match:
            cards.append((int(match.group(1)), match.group(3), match.group(2)))
    return cards


def parse_discards(text: str) -> int:
    for line in text.splitlines():
        if "discards left:" in line:
            match = re.search(r"discards left: (\d+)", line)
            if match:
                return int(match.group(1))
    return 0


def parse_money(text: str) -> int:
    for line in text.splitlines():
        if line.startswith("Money: $"):
            return int(float(line.split("$", 1)[1].split()[0]))
    return 0


def parse_joker_slots(text: str) -> tuple[int, int]:
    match = re.search(r"# Jokers \((\d+)/(\d+)\)", text)
    if not match:
        return 0, 0
    return int(match.group(1)), int(match.group(2))


def parse_shop_items(text: str) -> list[tuple[str, int, str, int]]:
    items: list[tuple[str, int, str, int]] = []
    section: str | None = None
    for line in text.splitlines():
        if line.startswith("## Cards for sale"):
            section = "card"
            continue
        if line.startswith("## Boosters"):
            section = "booster"
            continue
        if line.startswith("## Vouchers"):
            section = "voucher"
            continue
        if line.startswith("## "):
            section = None
            continue
        if section is None:
            continue
        match = re.match(r"- `(\d+)` (\S+)", line)
        cost = re.search(r"· \$(\d+)", line)
        if match and cost:
            items.append((section, int(match.group(1)), match.group(2), int(cost.group(1))))
    return items


def parse_pack_ids(text: str) -> list[int]:
    ids: list[int] = []
    in_cards = False
    for line in text.splitlines():
        if line.startswith("## Cards"):
            in_cards = True
            continue
        if in_cards and line.startswith("## "):
            break
        if in_cards:
            match = re.match(r"- `(\d+)`", line)
            if match:
                ids.append(int(match.group(1)))
    return ids


def evaluate(cards: list[tuple[int, str | None, str | None]]) -> tuple[int, int, list[int]]:
    """Best visible hand as (category, tiebreak, indices)."""
    size = len(cards)
    best: tuple[int, int, list[int]] = (-1, -1, [])
    for combo in itertools.combinations(range(size), 5):
        ranks = [RANK_VALUE.get(cards[index][1] or "2", 2) for index in combo]
        suits = [cards[index][2] for index in combo]
        counts: dict[int, int] = {}
        for rank in ranks:
            counts[rank] = counts.get(rank, 0) + 1
        groups = sorted(counts.values(), reverse=True)
        flush = len(set(suits)) == 1
        unique = sorted(set(ranks))
        straight = False
        if len(unique) == 5:
            if unique[-1] - unique[0] == 4:
                straight = True
            if unique == [2, 3, 4, 5, 14]:
                straight = True
        if straight and flush:
            category = 9
        elif groups[0] == 4:
            category = 8
        elif groups[:2] == [3, 2]:
            category = 7
        elif flush:
            category = 6
        elif straight:
            category = 5
        else:
            category = 0
        score = sum(ranks)
        if category and (category, score) > best[:2]:
            best = (category, score, list(combo))

    for count, category in ((4, 8), (4, 3), (3, 4), (2, 2), (1, 1)):
        for combo in itertools.combinations(range(size), count):
            ranks = [RANK_VALUE.get(cards[index][1] or "2", 2) for index in combo]
            counts: dict[int, int] = {}
            for rank in ranks:
                counts[rank] = counts.get(rank, 0) + 1
            groups = sorted(counts.values(), reverse=True)
            if category == 8 and groups[0] != 4:
                continue
            if category == 3 and groups[:2] != [2, 2]:
                continue
            if category == 4 and groups[0] != 3:
                continue
            if category == 2 and groups[0] != 2:
                continue
            score = sum(ranks)
            if (category, score) > best[:2]:
                best = (category, score, list(combo))
    return best


async def drive(client: Client, max_calls: int = 600) -> BotReport:
    report = BotReport()
    context = await read_resource(client, "balatro://turn")
    shop_failed: set[int] = set()
    pack_needs_targets: set[int] = set()
    pack_failed: set[int] = set()
    previous_phase = ""

    for _ in range(max_calls):
        phase = parse_phase(context)
        report.phases.append(phase)
        if phase in ("game_over", "won"):
            report.final_phase = phase
            return report
        if phase != previous_phase:
            if phase != "shop":
                shop_failed.clear()
            if phase != "pack_opening":
                pack_needs_targets.clear()
                pack_failed.clear()
            previous_phase = phase

        action: tuple[str, dict[str, Any]]
        if phase == "blind_select":
            action = ("balatro_select_blind", {})
        elif phase == "round_eval":
            action = ("balatro_cash_out", {})
        elif phase == "selecting_hand":
            hand = parse_hand(context)
            category, _, indices = evaluate(hand)
            if not indices:
                raise AssertionError(f"no cards to play:\n{context[:800]}")
            if category <= 1 and parse_discards(context) > 0 and len(hand) >= 5:
                lowest = sorted(range(len(hand)), key=lambda index: RANK_VALUE.get(hand[index][1] or "2", 2))[:5]
                action = ("balatro_discard_hand", {"card_ids": [hand[index][0] for index in lowest]})
            else:
                action = ("balatro_play_hand", {"card_ids": [hand[index][0] for index in indices]})
        elif phase == "shop":
            items = parse_shop_items(context)
            money = parse_money(context)
            owned, slots = parse_joker_slots(await read_resource(client, "balatro://jokers"))
            chosen: tuple[str, dict[str, Any]] | None = None
            for section, card_id, key, cost in items:
                if section == "card" and key.startswith("j_") and cost <= money and owned < slots:
                    if card_id not in shop_failed:
                        chosen = ("balatro_buy_card", {"card_id": card_id})
                        break
            if chosen is None:
                for section, card_id, key, cost in items:
                    if section == "card" and key.startswith("c_") and key != "c_base" and cost <= money:
                        if card_id not in shop_failed:
                            chosen = ("balatro_buy_and_use", {"card_id": card_id})
                            break
            if chosen is None:
                for section, card_id, _, cost in items:
                    if section == "booster" and cost <= money and card_id not in shop_failed:
                        chosen = ("balatro_open_booster", {"card_id": card_id})
                        break
            if chosen is None:
                for section, card_id, _, cost in items:
                    if section == "voucher" and cost <= money and card_id not in shop_failed:
                        chosen = ("balatro_redeem_voucher", {"card_id": card_id})
                        break
            action = chosen or ("balatro_next_round", {})
        elif phase == "pack_opening":
            ids = parse_pack_ids(context)
            card_id = next((candidate for candidate in ids if candidate not in pack_failed), None)
            if card_id is None:
                action = ("balatro_skip_pack", {})
            elif card_id in pack_needs_targets:
                targets = [card[0] for card in parse_hand(context)[:2]]
                action = (
                    "balatro_pick_pack_card",
                    {"card_id": card_id, "target_ids": targets} if targets else {"card_id": card_id},
                )
            else:
                action = ("balatro_pick_pack_card", {"card_id": card_id})
        else:
            raise AssertionError(f"unknown phase {phase!r}")

        result = await client.call_tool(action[0], action[1])
        report.calls += 1
        text = result_text(result)
        if result.is_error:
            report.errors.append(text)
            if phase == "shop" and "card_id" in action[1]:
                shop_failed.add(action[1]["card_id"])
            elif phase == "pack_opening" and "card_id" in action[1]:
                card_id = action[1]["card_id"]
                if "target_ids" in action[1]:
                    pack_failed.add(card_id)
                else:
                    pack_needs_targets.add(card_id)

        following = next_context(text)
        if following is None:
            context = await read_resource(client, "balatro://turn")
        else:
            _, context = following

    raise AssertionError(f"bot did not finish after {max_calls} calls; phase {parse_phase(context)}")
