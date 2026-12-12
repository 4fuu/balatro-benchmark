from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest
from jackdaw.engine import data as engine_data

from balatro_bench.agent_exit import verify_run
from balatro_bench.events import verified_events
from balatro_bench.scoring import (
    GROUPS,
    GROUP_WEIGHTS,
    RADAR_KEYS,
    WEIGHTS,
    axis_definitions,
    axis_score,
    evaluate_run,
    group_definitions,
    score_model,
)
from tests.synthetic_runs import make_run

ROOT = Path(__file__).resolve().parents[1]

STRONG_JOKERS = [
    {"key": "j_hanging_chad", "name": "Hanging Chad"},
    {"key": "j_photograph", "name": "Photograph"},
    {"key": "j_throwback", "name": "Throwback"},
    {"key": "j_acrobat", "name": "Acrobat"},
]


def test_the_v1_weights_cover_nine_axes_and_sum_to_one() -> None:
    assert len(WEIGHTS) == 9
    assert sum(WEIGHTS.values()) == pytest.approx(1.0)
    assert set(WEIGHTS) == {
        "depth",
        "win",
        "scaling",
        "level_growth",
        "boss_adapt",
        "build_iq",
        "economy",
        "clear_eff",
        "validity",
    }
    assert GROUP_WEIGHTS == {"outcome": 0.56, "strategy": 0.32, "execution": 0.12}
    assert set(GROUPS) == {"outcome", "strategy", "execution"}
    for group, axes in GROUPS.items():
        assert sum(WEIGHTS[axis] for axis in axes) == pytest.approx(GROUP_WEIGHTS[group])

    definitions = axis_definitions()
    assert set(definitions) == set(WEIGHTS)
    assert sum(entry["weight"] for entry in definitions.values()) == pytest.approx(1.0)
    assert set(group_definitions()) == set(GROUPS)
    assert len(RADAR_KEYS) == 6


def test_axis_score_is_strictly_bounded() -> None:
    assert axis_score({axis: 1.0 for axis in WEIGHTS}) == 100.0
    assert axis_score({axis: 0.0 for axis in WEIGHTS}) == 0.0


def test_curated_joker_mechanics_use_engine_keys_and_wiki_types() -> None:
    mechanics = json.loads(
        (ROOT / "data" / "joker_mechanics.json").read_text(encoding="utf-8")
    )
    centers = engine_data.load("centers")
    engine_keys = {
        entry["key"]
        for entry in centers.values()
        if isinstance(entry, dict) and entry.get("set") == "Joker"
    }
    assert set(mechanics) == engine_keys

    photograph = mechanics["j_photograph"]
    assert photograph["xmult"] is True
    assert photograph["econ"] is False
    assert photograph["on_card"] is True

    gros_michel = mechanics["j_gros_michel"]
    assert gros_michel["add_mult"] is True
    assert gros_michel["econ"] is False

    assert mechanics["j_abstract"]["add_mult"] is True
    assert mechanics["j_gluttenous_joker"]["add_mult"] is True
    assert mechanics["j_scholar"]["chips"] is True
    assert mechanics["j_scholar"]["add_mult"] is True
    assert mechanics["j_hanging_chad"]["retrigger"] is True

    for key in (
        "j_duo",
        "j_trio",
        "j_family",
        "j_order",
        "j_tribe",
        "j_todo_list",
        "j_baseball",
        "j_ancient",
        "j_idol",
    ):
        assert key in mechanics

    for axis in ("j_baron", "j_shoot_the_moon", "j_raised_fist"):
        assert mechanics[axis]["in_hand"] is True
    for axis in ("j_bloodstone", "j_triboulet", "j_smiley", "j_walkie_talkie"):
        assert mechanics[axis]["on_card"] is True

    for key, entry in mechanics.items():
        assert key.startswith("j_")
        assert entry["econ"] is (entry["wiki_type"] == "Economy")


def test_every_published_joker_key_resolves_in_the_mechanics_table() -> None:
    mechanics = json.loads(
        (ROOT / "data" / "joker_mechanics.json").read_text(encoding="utf-8")
    )
    keys: set[str] = set()
    for path in (ROOT / "results" / "v1" / "runs").glob("*.json"):
        record = json.loads(path.read_text(encoding="utf-8"))
        keys.update(str(key) for key in record.get("final_board", {}).get("jokers") or [])
        for change in record.get("build_changes") or []:
            keys.update(str(key) for key in change.get("added_jokers") or [])
            keys.update(str(key) for key in change.get("removed_jokers") or [])
        for event in record.get("timeline") or []:
            for joker in event.get("jokers") or []:
                if isinstance(joker, dict) and joker.get("k"):
                    keys.add(str(joker["k"]))
    assert keys
    assert keys - set(mechanics) == set()


def test_win_and_depth_dominate_the_score(tmp_path: Path) -> None:
    win = evaluate_run(
        make_run(
            tmp_path / "runs",
            "20261210-000000Z-alpha-SEED01",
            won=True,
            max_ante=8,
            jokers=STRONG_JOKERS,
            dollars={ante: 30 for ante in range(1, 9)},
            rerolls=True,
        )
    )
    loss = evaluate_run(
        make_run(
            tmp_path / "runs",
            "20261210-000001Z-beta-SEED02",
            won=False,
            max_ante=3,
            levels=[1, 1, 1],
            dollars={1: 5, 2: 5, 3: 5},
        )
    )

    assert win is not None and loss is not None
    assert win["axes"]["depth"] == pytest.approx(1.0)
    assert win["axes"]["win"] == 1.0
    assert loss["axes"]["depth"] == pytest.approx(3 / 9)
    assert loss["axes"]["win"] == 0.0

    win_model = score_model([win])
    loss_model = score_model([loss])
    assert win_model["score"] > loss_model["score"]
    assert win_model["group_scores"]["outcome"] > loss_model["group_scores"]["outcome"]


def test_a_run_without_an_enriched_stream_is_not_scored(tmp_path: Path) -> None:
    run = make_run(
        tmp_path / "runs",
        "20261210-000002Z-alpha-SEED03",
        enriched=False,
    )

    assert evaluate_run(run) is None


def test_per_run_scores_and_the_model_composite_follow_the_formula(tmp_path: Path) -> None:
    win = evaluate_run(
        make_run(
            tmp_path / "runs",
            "20261210-000010Z-alpha-SEED10",
            won=True,
            max_ante=8,
            jokers=STRONG_JOKERS,
            dollars={ante: 30 for ante in range(1, 9)},
            rerolls=True,
        )
    )
    loss = evaluate_run(
        make_run(
            tmp_path / "runs",
            "20261210-000011Z-alpha-SEED11",
            won=False,
            max_ante=3,
        )
    )
    assert win is not None and loss is not None

    model = score_model([win, loss])
    for raw, scored in zip((win, loss), model["runs"]):
        assert scored["axes"]["validity"] == pytest.approx(raw["axes"]["validity"])
        assert scored["score"] == axis_score(scored["axes"])

    mean_score = sum(run["score"] for run in model["runs"]) / len(model["runs"])
    assert model["score"] == round(mean_score, 1)
    assert abs(sum(model["group_scores"].values()) - model["score"]) <= 0.2


def test_level_growth_needs_at_least_two_cash_out_snapshots(tmp_path: Path) -> None:
    single = evaluate_run(
        make_run(tmp_path / "runs", "20261210-000020Z-alpha-SEED20", max_ante=1)
    )
    growing = evaluate_run(
        make_run(
            tmp_path / "runs",
            "20261210-000021Z-alpha-SEED21",
            max_ante=3,
            levels=[1, 2, 3],
        )
    )
    flat = evaluate_run(
        make_run(
            tmp_path / "runs",
            "20261210-000022Z-alpha-SEED22",
            max_ante=3,
            levels=[1, 1, 1],
        )
    )

    assert single is not None and growing is not None and flat is not None
    assert single["axes"]["level_growth"] == 0.0
    assert growing["axes"]["level_growth"] > 0.0
    assert flat["axes"]["level_growth"] == 0.0


def test_boss_adapt_gates_debuff_avoidance_on_exposure(tmp_path: Path) -> None:
    clean = evaluate_run(
        make_run(tmp_path / "runs", "20261210-000030Z-alpha-SEED30", debuffed=0)
    )
    punished = evaluate_run(
        make_run(tmp_path / "runs", "20261210-000031Z-alpha-SEED31", debuffed=2)
    )
    won = evaluate_run(
        make_run(
            tmp_path / "runs",
            "20261210-000032Z-alpha-SEED32",
            won=True,
            max_ante=3,
            debuffed=0,
        )
    )

    assert clean is not None and punished is not None and won is not None
    assert clean["axes"]["boss_adapt"] == pytest.approx(2 / 3)
    assert punished["axes"]["boss_adapt"] == pytest.approx(0.75 * (2 / 3) + 0.25 * 0.6)
    assert won["axes"]["boss_adapt"] == pytest.approx(1.0)


def test_economy_smooths_interest_and_skips_the_reroll_penalty(tmp_path: Path) -> None:
    rich = evaluate_run(
        make_run(
            tmp_path / "runs",
            "20261210-000040Z-alpha-SEED40",
            dollars={1: 30, 2: 30, 3: 30},
        )
    )
    poor = evaluate_run(
        make_run(
            tmp_path / "runs",
            "20261210-000041Z-alpha-SEED41",
            dollars={1: 5, 2: 5, 3: 5},
        )
    )
    targeted = evaluate_run(
        make_run(
            tmp_path / "runs",
            "20261210-000042Z-alpha-SEED42",
            dollars={1: 30, 2: 30, 3: 30},
            rerolls=True,
        )
    )

    assert rich is not None and poor is not None and targeted is not None
    assert rich["axes"]["economy"] == pytest.approx(1.0)
    assert poor["axes"]["economy"] == pytest.approx(0.2)
    assert targeted["axes"]["economy"] == pytest.approx(1.0)


def test_build_iq_rewards_independent_add_mult_before_xmult(tmp_path: Path) -> None:
    add = {"key": "j_gros_michel", "name": "Gros Michel"}
    xmult = {"key": "j_duo", "name": "The Duo"}
    ordered = evaluate_run(
        make_run(
            tmp_path / "runs",
            "20261210-000050Z-alpha-SEED50",
            max_ante=1,
            jokers=[add, xmult],
        )
    )
    reversed_order = evaluate_run(
        make_run(
            tmp_path / "runs",
            "20261210-000051Z-alpha-SEED51",
            max_ante=1,
            jokers=[xmult, add],
        )
    )

    assert ordered is not None and reversed_order is not None
    engine = 0.55 * (2 / 3) * 0.5 + 0.45
    assert ordered["axes"]["build_iq"] == pytest.approx(0.65 * engine + 0.35)
    assert reversed_order["axes"]["build_iq"] == pytest.approx(0.65 * engine)
    assert ordered["axes"]["build_iq"] > reversed_order["axes"]["build_iq"]


def test_build_iq_ignores_card_triggered_mult_for_ordering(tmp_path: Path) -> None:
    add = {"key": "j_gros_michel", "name": "Gros Michel"}
    photograph = {"key": "j_photograph", "name": "Photograph"}
    smiley = {"key": "j_smiley", "name": "Smiley Face"}
    xmult = {"key": "j_duo", "name": "The Duo"}
    evaluated = evaluate_run(
        make_run(
            tmp_path / "runs",
            "20261210-000052Z-alpha-SEED52",
            max_ante=1,
            jokers=[add, photograph],
        )
    )
    card_add = evaluate_run(
        make_run(
            tmp_path / "runs",
            "20261210-000058Z-alpha-SEED58",
            max_ante=1,
            jokers=[smiley, xmult],
        )
    )

    assert evaluated is not None and card_add is not None
    engine = 0.55 * (2 / 3) * 0.5 + 0.45
    assert evaluated["axes"]["build_iq"] == pytest.approx(engine)
    assert card_add["axes"]["build_iq"] == pytest.approx(engine)


def test_build_iq_scores_blueprint_and_brainstorm_positions(tmp_path: Path) -> None:
    add = {"key": "j_gros_michel", "name": "Gros Michel"}
    xmult = {"key": "j_duo", "name": "The Duo"}
    blueprint = {"key": "j_blueprint", "name": "Blueprint"}
    brainstorm = {"key": "j_brainstorm", "name": "Brainstorm"}

    blueprint_good = evaluate_run(
        make_run(
            tmp_path / "runs",
            "20261210-000053Z-alpha-SEED53",
            max_ante=1,
            jokers=[add, blueprint, xmult],
        )
    )
    blueprint_bad = evaluate_run(
        make_run(
            tmp_path / "runs",
            "20261210-000054Z-alpha-SEED54",
            max_ante=1,
            jokers=[xmult, add, blueprint],
        )
    )

    assert blueprint_good is not None and blueprint_bad is not None
    engine = 0.55 * (2 / 3) * 0.75 + 0.45
    assert blueprint_good["axes"]["build_iq"] == pytest.approx(0.65 * engine + 0.35)
    assert blueprint_bad["axes"]["build_iq"] == pytest.approx(0.65 * engine)

    brainstorm_good = evaluate_run(
        make_run(
            tmp_path / "runs",
            "20261210-000055Z-alpha-SEED55",
            max_ante=1,
            jokers=[xmult, brainstorm],
        )
    )
    brainstorm_bad = evaluate_run(
        make_run(
            tmp_path / "runs",
            "20261210-000056Z-alpha-SEED56",
            max_ante=1,
            jokers=[brainstorm, xmult],
        )
    )

    assert brainstorm_good is not None and brainstorm_bad is not None
    single_engine = 0.55 * (1 / 3) * 0.5 + 0.45
    assert brainstorm_good["axes"]["build_iq"] == pytest.approx(
        0.65 * single_engine + 0.35
    )
    assert brainstorm_bad["axes"]["build_iq"] == pytest.approx(0.65 * single_engine)


def test_build_iq_reads_all_cash_out_snapshots(tmp_path: Path) -> None:
    run = make_run(
        tmp_path / "runs",
        "20261210-000057Z-alpha-SEED57",
        max_ante=5,
    )
    path = run / "events.enriched.jsonl"
    events = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    for event in events:
        if event["name"] == "balatro_cash_out" and event["state"]["ante"] == 5:
            event["replay"]["jokers"] = [
                {"key": "j_gros_michel", "name": "Gros Michel"},
                {"key": "j_duo", "name": "The Duo"},
            ]
    path.write_text(
        "".join(json.dumps(event) + "\n" for event in events), encoding="utf-8"
    )

    evaluated = evaluate_run(run)
    assert evaluated is not None
    late_engine = 0.55 * (2 / 3) * 0.5 + 0.45
    expected = 0.4 * (late_engine / 5) + 0.6 * late_engine
    assert evaluated["axes"]["build_iq"] == pytest.approx(expected)
    assert evaluated["axes"]["build_iq"] > 0.4


def test_radar_reports_the_observed_profile_only(tmp_path: Path) -> None:
    run = evaluate_run(
        make_run(tmp_path / "runs", "20261210-000060Z-alpha-SEED60", max_ante=4)
    )

    assert run is not None
    assert set(run["radar"]) == set(RADAR_KEYS)
    assert all(0.0 <= value <= 1.0 for value in run["radar"].values())


def test_validity_is_pure_invalid_rate(tmp_path: Path) -> None:
    run = make_run(tmp_path / "runs", "20261210-000070Z-alpha-SEED70", invalid=9)
    evaluated = evaluate_run(run)
    assert evaluated is not None
    result = json.loads((run / "server-result.json").read_text(encoding="utf-8"))
    expected = 1 - 9 / result["tool_calls"]
    assert evaluated["axes"]["validity"] == pytest.approx(expected)

    no_discards = evaluate_run(
        make_run(
            tmp_path / "runs",
            "20261210-000071Z-alpha-SEED71",
            discards=0,
        )
    )
    assert no_discards is not None
    assert no_discards["axes"]["validity"] == pytest.approx(1.0)


def test_economy_clamps_negative_bankroll_at_zero(tmp_path: Path) -> None:
    mixed = make_run(
        tmp_path / "runs",
        "20261210-000079Z-debt-model-DEBT01",
        seed="DEBT01",
        max_ante=2,
        dollars={1: -20, 2: 10},
    )
    mixed_scored = evaluate_run(mixed)
    assert mixed_scored is not None
    assert mixed_scored["axes"]["economy"] == pytest.approx(0.28)

    all_debt = make_run(
        tmp_path / "runs",
        "20261210-000079Z-debt-model-DEBT02",
        seed="DEBT02",
        max_ante=2,
        dollars={1: -20, 2: -5},
    )
    debt_scored = evaluate_run(all_debt)
    assert debt_scored is not None
    assert debt_scored["axes"]["economy"] == pytest.approx(0.0)


def _write_jsonl(path: Path, rows: list[dict]) -> None:
    path.write_text(
        "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows),
        encoding="utf-8",
    )


def _live_events(run: Path) -> list[dict]:
    """The run's synthetic events with a replay frame on every game tool call."""
    enriched = [
        json.loads(line)
        for line in (run / "events.enriched.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    frames = {event["seq"]: event.get("replay") for event in enriched}
    events = [
        json.loads(line)
        for line in (run / "events.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    for event in events:
        if (
            event["kind"] == "tool"
            and event["ok"]
            and event["name"] != "balatro_wiki_search"
        ):
            replay = frames.get(event["seq"])
            event["replay"] = replay if isinstance(replay, dict) else {}
    return events


def test_a_live_events_stream_is_verified_and_scored(tmp_path: Path) -> None:
    run = make_run(
        tmp_path / "runs", "20261210-000090Z-alpha-SEED90", max_ante=2
    )
    events = _live_events(run)
    (run / "events.enriched.jsonl").unlink()
    _write_jsonl(run / "events.jsonl", events)

    assert verified_events(run) == events
    evaluated = evaluate_run(run)
    assert evaluated is not None
    assert 0.0 <= evaluated["axes"]["depth"] <= 1.0


def test_require_live_rejects_legacy_v1_but_normal_verification_keeps_it(
    tmp_path: Path,
) -> None:
    run = make_run(
        tmp_path / "runs", "20261210-000091Z-alpha-SEED91", max_ante=2
    )
    events = _live_events(run)
    (run / "events.enriched.jsonl").unlink()
    _write_jsonl(run / "events.jsonl", events)
    result = json.loads((run / "server-result.json").read_text(encoding="utf-8"))
    result["best_hand"] = int(result["best_hand"])
    (run / "server-result.json").write_text(
        json.dumps(result, indent=2) + "\n", encoding="utf-8"
    )

    assert verified_events(run) == events
    assert verify_run(run) is not None
    with pytest.raises(RuntimeError, match="lifecycle"):
        verify_run(run, require_live=True)


def test_verification_ignores_resource_wiki_and_failed_events(tmp_path: Path) -> None:
    run = make_run(
        tmp_path / "runs", "20261210-000091Z-alpha-SEED91", max_ante=1
    )
    events = _live_events(run)
    (run / "events.enriched.jsonl").unlink()
    events.insert(0, {"seq": 9001, "kind": "resource", "name": "turn", "ok": True})
    events.insert(
        1,
        {
            "seq": 9002,
            "kind": "tool",
            "name": "balatro_wiki_search",
            "ok": True,
            "state": {"ante": 1, "dollars": 4, "last_score": None},
        },
    )
    events.insert(
        2, {"seq": 9003, "kind": "tool", "name": "balatro_play_hand", "ok": False}
    )
    _write_jsonl(run / "events.jsonl", events)

    assert verified_events(run) is not None
    assert evaluate_run(run) is not None


def test_a_partial_live_snapshot_set_stays_unverified(tmp_path: Path) -> None:
    run = make_run(
        tmp_path / "runs", "20261210-000092Z-alpha-SEED92", max_ante=2
    )
    events = _live_events(run)
    (run / "events.enriched.jsonl").unlink()
    victim = next(
        event for event in events if event["name"] == "balatro_cash_out"
    )
    del victim["replay"]
    _write_jsonl(run / "events.jsonl", events)

    assert verified_events(run) is None
    assert evaluate_run(run) is None


def test_a_stream_without_successful_game_events_is_unverified(tmp_path: Path) -> None:
    run = make_run(
        tmp_path / "runs",
        "20261210-000093Z-alpha-SEED93",
        max_ante=1,
        enriched=False,
    )
    _write_jsonl(
        run / "events.jsonl",
        [
            {
                "seq": 1,
                "kind": "resource",
                "name": "turn",
                "ok": True,
                "state": {"ante": 1, "round": 0},
            }
        ],
    )

    assert verified_events(run) is None
    assert evaluate_run(run) is None


def _zero_move_frames(run: Path) -> tuple[dict, list[dict]]:
    result = json.loads((run / "server-result.json").read_text(encoding="utf-8"))
    result.update(
        ended="agent_exit",
        phase="blind_select",
        won=False,
        max_ante=1,
        rounds_played=0,
        hands_played=0,
        best_hand=0,
        best_hand_name=None,
        dollars=4,
        steps=0,
        tool_calls=0,
        invalid_tool_calls=0,
        state_hash="initial-hash",
    )
    (run / "server-result.json").write_text(
        json.dumps(result, indent=2) + "\n", encoding="utf-8"
    )
    events = [
        {
            "seq": 1,
            "kind": "lifecycle",
            "name": "start",
            "ok": True,
            "state": {"ante": 1, "steps": 0, "state_hash": "initial-hash"},
            "replay": {"ante": 1, "phase": "blind_select"},
            "run": {"seed": result["seed"], "deck": result["deck"], "stake": result["stake"]},
        },
        {
            "seq": 2,
            "kind": "lifecycle",
            "name": "result",
            "ok": True,
            "state": {"ante": 1, "steps": 0, "state_hash": "initial-hash"},
            "replay": {"ante": 1, "phase": "blind_select"},
            "result": result,
        },
    ]
    return result, events


def test_a_zero_move_agent_exit_is_verified_and_scored(tmp_path: Path) -> None:
    run = make_run(
        tmp_path / "runs",
        "20261210-000094Z-alpha-SEED94",
        max_ante=1,
        enriched=False,
    )
    _, events = _zero_move_frames(run)
    _write_jsonl(run / "events.jsonl", events)

    assert verified_events(run) == events
    evaluated = evaluate_run(run)
    assert evaluated is not None
    assert evaluated["depth"] == 1
    assert evaluated["won"] is False
    assert 0.0 <= evaluated["axes"]["depth"] <= 1.0


def test_a_new_stream_without_its_result_frame_is_unverified(tmp_path: Path) -> None:
    run = make_run(
        tmp_path / "runs",
        "20261210-000095Z-alpha-SEED95",
        max_ante=1,
        enriched=False,
    )
    _, events = _zero_move_frames(run)
    _write_jsonl(run / "events.jsonl", events[:1])

    assert verified_events(run) is None


def test_a_truncated_event_file_is_unverified(tmp_path: Path) -> None:
    run = make_run(
        tmp_path / "runs",
        "20261210-000096Z-alpha-SEED96",
        max_ante=1,
        enriched=False,
    )
    _, events = _zero_move_frames(run)
    text = "".join(json.dumps(event) + "\n" for event in events)
    (run / "events.jsonl").write_text(text[:-1], encoding="utf-8")

    assert verified_events(run) is None


def test_the_result_must_keep_the_highest_ante_after_a_rollback(tmp_path: Path) -> None:
    run = make_run(
        tmp_path / "runs",
        "20261210-000097Z-alpha-SEED97",
        max_ante=5,
        enriched=False,
    )
    result = json.loads((run / "server-result.json").read_text(encoding="utf-8"))
    result.update(max_ante=5, steps=3, tool_calls=3, state_hash="h3")
    start = {
        "seq": 1,
        "kind": "lifecycle",
        "name": "start",
        "ok": True,
        "state": {"ante": 1, "steps": 0, "state_hash": "h0"},
        "replay": {"ante": 1},
        "run": {"seed": result["seed"], "deck": result["deck"], "stake": result["stake"]},
    }
    game_events = [
        {
            "seq": index + 2,
            "kind": "tool",
            "name": "balatro_select_blind",
            "ok": True,
            "state": {"ante": ante, "steps": index + 1, "state_hash": f"h{index + 1}"},
            "replay": {"ante": ante},
        }
        for index, ante in enumerate((3, 5, 4))
    ]
    finish = {
        "seq": 5,
        "kind": "lifecycle",
        "name": "result",
        "ok": True,
        "state": {"ante": 4, "steps": 3, "state_hash": "h3"},
        "replay": {"ante": 4},
        "result": result,
    }
    _write_jsonl(run / "events.jsonl", [start, *game_events, finish])

    assert verified_events(run) is not None

    finish["result"] = dict(result, max_ante=4)
    _write_jsonl(run / "events.jsonl", [start, *game_events, finish])

    assert verified_events(run) is None


def test_lifecycle_stream_needs_contiguous_sequences(tmp_path: Path) -> None:
    run = make_run(
        tmp_path / "runs",
        "20261210-000098Z-alpha-SEED98",
        max_ante=1,
        enriched=False,
    )
    _, events = _zero_move_frames(run)
    events[-1]["seq"] = 3
    _write_jsonl(run / "events.jsonl", events)

    assert verified_events(run) is None


def test_lifecycle_stream_rejects_duplicate_frames(tmp_path: Path) -> None:
    run = make_run(
        tmp_path / "runs",
        "20261210-000099Z-alpha-SEED99",
        max_ante=1,
        enriched=False,
    )
    _, events = _zero_move_frames(run)
    _write_jsonl(run / "events.jsonl", [events[0], dict(events[0]), events[1]])

    assert verified_events(run) is None


def test_result_won_must_match_ended(tmp_path: Path) -> None:
    run = make_run(
        tmp_path / "runs",
        "20261210-000100Z-alpha-SEED100",
        max_ante=1,
        enriched=False,
    )
    _, events = _zero_move_frames(run)
    events[-1]["result"] = dict(events[-1]["result"], ended="won", won=False)
    _write_jsonl(run / "events.jsonl", events)

    assert verified_events(run) is None


def test_result_state_must_continue_the_previous_frame(tmp_path: Path) -> None:
    run = make_run(
        tmp_path / "runs",
        "20261210-000101Z-alpha-SEED101",
        max_ante=1,
        enriched=False,
    )
    _, events = _zero_move_frames(run)
    events[-1]["state"] = {"ante": 1, "steps": 1, "state_hash": "new-hash"}
    events[-1]["result"] = dict(
        events[-1]["result"], steps=1, state_hash="new-hash"
    )
    _write_jsonl(run / "events.jsonl", events)

    assert verified_events(run) is None


def test_the_v1_score_cli_discovers_labels_and_writes_its_output(tmp_path: Path) -> None:
    runs = tmp_path / "runs"
    make_run(runs, "20261210-000080Z-alpha-model-AAAAAA", seed="AAAAAA", max_ante=3)
    make_run(
        runs,
        "20261210-000081Z-beta-model-BBBBBB",
        seed="BBBBBB",
        won=True,
        max_ante=8,
    )
    out = tmp_path / "metrics-v1.json"

    completed = subprocess.run(
        [
            sys.executable,
            str(ROOT / "tools" / "score.py"),
            "--standard",
            "v1",
            "--runs-dir",
            str(runs),
            "--out",
            str(out),
        ],
        capture_output=True,
        text=True,
        check=False,
    )

    assert completed.returncode == 0, completed.stderr
    payload = json.loads(out.read_text(encoding="utf-8"))
    assert payload["standard"] == "v1"
    assert set(payload["models"]) == {"alpha-model", "beta-model"}
    assert payload["models"]["alpha-model"]["runs_scored"] == 1
    assert payload["models"]["beta-model"]["score"] > payload["models"]["alpha-model"]["score"]
