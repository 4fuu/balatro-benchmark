from __future__ import annotations

import re
from pathlib import Path
from types import SimpleNamespace

from balatro_bench import render


def playing_card(front: str, **overrides: object) -> dict[str, object]:
    suit, rank = front.split("_", 1)
    card: dict[str, object] = {
        "front": front,
        "suit": {"S": "Spades", "H": "Hearts", "C": "Clubs", "D": "Diamonds"}[suit],
        "rank": rank,
        "key": "c_base",
        "edition": None,
        "seal": None,
        "perma_bonus": 0,
        "debuff": False,
        "face_down": False,
    }
    card.update(overrides)
    return card


def test_deck_is_an_order_independent_multiset() -> None:
    cards = [
        playing_card("S_A"),
        playing_card("S_A"),
        playing_card("S_A", key="m_glass"),
        playing_card("H_K"),
        playing_card("D_2", key="m_glass"),
    ]
    view = {"deck": cards, "deck_size": 5, "discard_size": 1}

    text = render.render_deck(view)
    reversed_text = render.render_deck({**view, "deck": list(reversed(cards))})

    assert text == reversed_text
    assert "2× ♠A" in text
    assert "♦2 · m_glass" in text
    assert "Discard pile: 1" in text
    assert "Draw order is not shown" in text
    assert not re.search(r"\b\d{10,}\b", text)


def test_face_down_card_shows_nothing_but_its_place() -> None:
    card = playing_card("S_A", id=123, face_down=True, suit="Spades", rank="Ace")

    label = render.card_label(card)

    assert label == "face down"
    assert "A" not in label
    assert "Spades" not in label


def test_turn_carries_the_decision_surface() -> None:
    view = {
        "phase": "selecting_hand",
        "game": {
            "ante": 2,
            "round": 4,
            "dollars": 7,
            "chips": 45,
            "joker_slots": 5,
            "consumable_slots": 2,
        },
        "blind": {"name": "Big Blind", "key": "bl_big", "chips": 450},
        "current_round": {"hands_left": 3, "discards_left": 2},
        "hand": [playing_card("S_A", id=11)],
        "jokers": [],
        "consumables": [],
        "run": {"won": False},
        "last_score": {"hand_type": "Pair", "chips": 20, "mult": 2, "total": 40},
    }
    last = render.LastAction("balatro_play_hand", True, "Played 2 card(s).")

    text = render.render_turn(view, ["PlayHand", "Discard", "SwapHandLeft"], last, None)

    assert "Phase: selecting_hand" in text
    assert "Ante: 2" in text
    assert "Round: 4" in text
    assert "Money: $7" in text
    assert "Big Blind" in text
    assert "45 / 450 chips" in text
    assert "hands left: 3" in text
    assert "discards left: 2" in text
    assert "`balatro_play_hand(card_ids)`" in text
    assert "`balatro_discard_hand(card_ids)`" in text
    assert "`balatro_reorder_hand(order)`" in text
    assert "`11` ♠A" in text
    assert "`balatro_play_hand` - ok" in text


def test_turn_shows_a_defeated_blind_and_the_score_reached() -> None:
    view = {
        "phase": "round_eval",
        "game": {
            "ante": 1,
            "round": 1,
            "dollars": 7,
            "chips": 450,
            "joker_slots": 5,
            "consumable_slots": 2,
            "blind_on_deck": "Small",
        },
        "blind": None,
        "blinds": {
            "Small": {"key": "bl_small", "chips": 300, "state": "Defeated"},
            "Big": {"key": "bl_big", "chips": 450, "state": "Upcoming"},
            "Boss": {"key": "bl_pillar", "chips": 600, "state": "Upcoming"},
        },
        "current_round": {"hands_left": 2, "discards_left": 3},
        "hand": [],
        "jokers": [],
        "consumables": [],
        "run": {"won": False},
    }

    text = render.render_turn(view, ["CashOut"], None, None)

    assert "Small Blind defeated" in text
    assert "450 / 300 chips" in text
    assert "next: Small Blind" not in text


def test_notes_exclude_the_result_file(tmp_path: Path) -> None:
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    (run_dir / "plan.md").write_text("# Plan\n\nKeep the pair.\n", encoding="utf-8")
    result = run_dir / "result.json"
    result.write_text('{"seed": "BENCHMRK"}', encoding="utf-8")

    text = render.render_notes(run_dir, [result])

    assert "# Notes" in text
    assert "plan.md" in text
    assert "Keep the pair." in text
    assert "result.json" not in text


def test_wiki_search_renders_titles_and_links() -> None:
    hits = [SimpleNamespace(title="The Fool", snippet="Copies the last tarot.\nA second line.")]

    text = render.render_wiki_search("fool", hits)

    assert "The Fool" in text
    assert "Copies the last tarot. A second line." in text
    assert "`balatro://wiki/The%20Fool`" in text
