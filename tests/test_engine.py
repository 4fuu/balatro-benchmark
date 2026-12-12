from __future__ import annotations

import itertools

import pytest
from jackdaw.core import GameBuilder

from balatro_bench.engine import (
    ACTION_NAMES,
    FORBIDDEN_ENGINE_METHODS,
    Engine,
    build_action,
)


def best_play(engine: Engine) -> tuple[int, ...]:
    """Highest-scoring selection in hand, using the engine only to read the hand."""
    view = engine.view()
    hand = view["hand"]
    game = engine._game
    best: tuple[int, ...] = ()
    best_total = -1
    for k in range(1, min(5, len(hand)) + 1):
        for combo in itertools.combinations(range(len(hand)), k):
            total = game.preview_play(combo).total
            if total > best_total:
                best, best_total = combo, total
    return best


def drive_to_end(engine: Engine, limit: int = 4000) -> None:
    """Play with a greedy policy until the run ends."""
    for _ in range(limit):
        if engine.finished:
            return
        legal = engine.legal_actions()
        if "PlayHand" in legal:
            engine.apply(build_action("PlayHand", card_indices=best_play(engine)))
        elif "SelectBlind" in legal:
            engine.apply(build_action("SelectBlind"))
        elif "NextRound" in legal:
            engine.apply(build_action("NextRound"))
        elif "CashOut" in legal:
            engine.apply(build_action("CashOut"))
        else:
            engine.apply(build_action("SkipPack"))


def test_same_seed_same_actions_replay_identically() -> None:
    first = Engine("BENCHMRK", view_key=1)
    drive_to_end(first)
    second = Engine("BENCHMRK", view_key=1)
    drive_to_end(second)

    assert first.result()["state_hash"] == second.result()["state_hash"]
    assert first.result()["steps"] == second.result()["steps"]
    assert first.result()["max_ante"] == second.result()["max_ante"]


def test_different_seeds_diverge() -> None:
    a = Engine("BENCHMRK", view_key=1)
    drive_to_end(a)
    b = Engine("OTHERSEED", view_key=1)
    drive_to_end(b)

    assert a.result()["state_hash"] != b.result()["state_hash"]


def test_view_key_changes_card_ids_without_changing_the_run() -> None:
    a = Engine("BENCHMRK", view_key=1)
    b = Engine("BENCHMRK", view_key=2)
    a.apply(build_action("SelectBlind"))
    b.apply(build_action("SelectBlind"))
    ids_a = [card["id"] for card in a.view()["hand"]]
    ids_b = [card["id"] for card in b.view()["hand"]]

    assert ids_a and ids_b

    assert ids_a != ids_b
    assert a.state_hash() == b.state_hash()


def test_view_never_carries_the_seed_or_the_draw_order() -> None:
    engine = Engine("BENCHMRK", view_key=1)
    engine.apply(build_action("SelectBlind"))
    view = engine.view()

    assert "BENCHMRK" not in repr(view)
    assert "seed" not in view
    assert all("id" not in card for card in view["deck"])


def test_illegal_action_is_reported_without_advancing() -> None:
    engine = Engine("BENCHMRK", view_key=1)
    before = engine.state_hash()
    result = engine.apply(build_action("PlayHand", card_indices=(0,)))

    assert not result.ok
    assert result.error
    assert engine.state_hash() == before
    assert engine.steps == 0


def test_no_forbidden_engine_method_is_reachable_through_the_wrapper() -> None:
    engine = Engine("BENCHMRK", view_key=1)
    public = {n for n in dir(engine) if not n.startswith("_")}

    assert not (public & FORBIDDEN_ENGINE_METHODS)
    for name in ACTION_NAMES:
        assert name not in FORBIDDEN_ENGINE_METHODS


def test_build_action_rejects_unknown_and_debug_actions() -> None:
    for name in ("debug_add", "debug_set", "NotAnAction"):
        try:
            build_action(name)
        except ValueError:
            continue
        raise AssertionError(f"{name} should not build")


@pytest.mark.parametrize("fraction,saved", [(0.24, False), (0.25, True)])
def test_final_boss_respects_mr_bones_save(fraction: float, saved: bool) -> None:
    engine = Engine("TERMINAL8", view_key=1)
    engine._game = (
        GameBuilder("b_red", stake=1, seed=engine.seed)
        .ante(8)
        .boss("bl_hook")
        .select_blind()
        .joker("j_mr_bones")
        .build()
    )
    engine._max_ante = 8
    target = engine.view()["blind"]["chips"]
    engine._game.debug_set(chips=target * fraction, hands=1)

    result = engine.apply(build_action("PlayHand", card_indices=(0,)))

    assert result.ok
    assert engine.finished
    assert engine._game.chips < target
    assert engine.phase == ("round_eval" if saved else "game_over")
    assert (engine.view()["jokers"] == []) is saved
    assert engine.result()["won"] is saved
    assert engine.view()["run"]["won"] is saved


def test_win_settles_at_the_ante_boundary_even_in_endless_phase() -> None:
    engine = Engine("BENCHMRK", view_key=1)
    assert not engine.finished
    # jackdaw continues endless mode past the Ante 8 boss: the phase stays a
    # playing phase while the ante boundary records the cleared win.
    engine._max_ante = 9
    assert engine.phase not in ("game_over", "won")
    assert engine.finished
    assert engine.won is True
    assert engine.result()["max_ante"] == 9
