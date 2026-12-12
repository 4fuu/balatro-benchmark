from __future__ import annotations

from balatro_bench.capture import game_snapshot, pre_action
from balatro_bench.engine import Engine, build_action

SUITS = {"S": "♠", "H": "♥", "C": "♣", "D": "♦"}

SNAPSHOT_KEYS = {
    "phase",
    "ante",
    "round",
    "dollars",
    "hand",
    "jokers",
    "consumables",
    "hand_levels",
    "vouchers",
    "shop",
    "tags",
    "last_score",
    "blind",
}


def label(card: dict) -> str:
    suit, rank = str(card["front"]).split("_", 1)
    return f"{SUITS[suit]}{rank}"


def hand_view() -> dict:
    engine = Engine("BENCHMRK")
    engine.apply(build_action("SelectBlind"))
    return engine.view()


def test_game_snapshot_has_the_shared_replay_frame_shape() -> None:
    view = hand_view()

    snapshot = game_snapshot(view)

    assert set(snapshot) == SNAPSHOT_KEYS
    assert snapshot["phase"] == "selecting_hand"
    assert snapshot["blind"]["key"] == "bl_small"
    assert snapshot["blind"]["chips"] == 300
    assert snapshot["hand"][0]["id"] == view["hand"][0]["id"]
    assert set(snapshot["hand"][0]) == {
        "id",
        "rank",
        "suit",
        "key",
        "debuff",
        "edition",
        "seal",
        "face_down",
    }
    assert snapshot["hand_levels"]


def test_pre_action_labels_follow_the_hand_for_int_and_string_ids() -> None:
    view = hand_view()
    hand = view["hand"]
    picked = [hand[3], hand[1]]
    expected = [label(hand[1]), label(hand[3])]

    for ids in (
        [picked[0]["id"], picked[1]["id"]],
        [str(picked[0]["id"]), str(picked[1]["id"])],
    ):
        assert pre_action("balatro_play_hand", {"card_ids": ids}, view) == {
            "played_labels": expected,
            "debuffed_labels": [],
        }


def test_pre_action_marks_debuffed_cards_and_ignores_other_tools() -> None:
    view = hand_view()
    hand = view["hand"]
    debuffed = dict(hand[1], debuff=True)
    target = dict(hand[3], debuff=False)
    fake = {"hand": [debuffed, target]}

    pre = pre_action("balatro_discard_hand", {"card_ids": [str(debuffed["id"])]}, fake)

    assert pre == {
        "played_labels": [label(debuffed)],
        "debuffed_labels": [label(debuffed)],
    }
    assert all("DEBUFFED" not in value for value in pre["debuffed_labels"])
    assert pre_action("balatro_cash_out", {}, view) is None
