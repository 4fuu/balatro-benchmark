from __future__ import annotations

import json
import statistics
import subprocess
import sys
from pathlib import Path

import pytest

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


def test_the_v1_weights_cover_ten_axes_and_sum_to_one() -> None:
    assert len(WEIGHTS) == 10
    assert sum(WEIGHTS.values()) == pytest.approx(1.0)
    assert set(WEIGHTS) == {
        "depth",
        "win",
        "scaling",
        "level_growth",
        "boss_clear",
        "debuff_avoid",
        "economy",
        "build_craft",
        "clear_eff",
        "stability",
    }
    assert set(GROUPS) == {"outcome", "strategy", "execution"}
    for group, axes in GROUPS.items():
        assert sum(WEIGHTS[axis] for axis in axes) == pytest.approx(GROUP_WEIGHTS[group])

    definitions = axis_definitions()
    assert set(definitions) == set(WEIGHTS)
    assert sum(entry["weight"] for entry in definitions.values()) == pytest.approx(1.0)
    assert set(group_definitions()) == set(GROUPS)
    assert len(RADAR_KEYS) == 6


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
    depths = [9, 3]
    cv = statistics.pstdev(depths) / (sum(depths) / len(depths))
    consistency = 1 - cv

    for raw, scored in zip((win, loss), model["runs"]):
        expected = 0.5 * raw["axes"]["stability"] + 0.5 * consistency
        assert scored["axes"]["stability"] == pytest.approx(expected)
        assert scored["score"] == axis_score(scored["axes"])

    mean_score = sum(run["score"] for run in model["runs"]) / len(model["runs"])
    assert model["score"] == round(mean_score + 5 * min(depths) / 9, 1)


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


def test_boss_debuff_avoidance_uses_boss_round_plays(tmp_path: Path) -> None:
    clean = evaluate_run(
        make_run(tmp_path / "runs", "20261210-000030Z-alpha-SEED30", debuffed=0)
    )
    punished = evaluate_run(
        make_run(tmp_path / "runs", "20261210-000031Z-alpha-SEED31", debuffed=2)
    )

    assert clean is not None and punished is not None
    assert clean["axes"]["debuff_avoid"] == pytest.approx(1.0)
    assert punished["axes"]["debuff_avoid"] == pytest.approx(0.6)


def test_economy_rewards_interest_and_targeted_rerolls(tmp_path: Path) -> None:
    disciplined = evaluate_run(
        make_run(
            tmp_path / "runs",
            "20261210-000040Z-alpha-SEED40",
            dollars={1: 10, 2: 10, 3: 30},
            rerolls=True,
        )
    )
    loose = evaluate_run(
        make_run(
            tmp_path / "runs",
            "20261210-000041Z-alpha-SEED41",
            dollars={1: 5, 2: 5, 3: 5},
        )
    )

    assert disciplined is not None and loose is not None
    assert disciplined["axes"]["economy"] == pytest.approx(1.0)
    assert loose["axes"]["economy"] == pytest.approx(0.0)


def test_build_craft_rewards_growth_and_class_diversity(tmp_path: Path) -> None:
    strong = evaluate_run(
        make_run(
            tmp_path / "runs",
            "20261210-000050Z-alpha-SEED50",
            max_ante=3,
            levels=[1, 2, 3],
            jokers=STRONG_JOKERS,
        )
    )
    weak = evaluate_run(
        make_run(
            tmp_path / "runs",
            "20261210-000051Z-alpha-SEED51",
            max_ante=3,
            levels=[1, 1, 1],
        )
    )

    assert strong is not None and weak is not None
    assert strong["axes"]["build_craft"] > weak["axes"]["build_craft"]
    assert 0.0 <= strong["axes"]["build_craft"] <= 1.0
    assert 0.0 <= weak["axes"]["build_craft"] <= 1.0


def test_radar_reports_the_observed_profile_only(tmp_path: Path) -> None:
    run = evaluate_run(
        make_run(tmp_path / "runs", "20261210-000060Z-alpha-SEED60", max_ante=4)
    )

    assert run is not None
    assert set(run["radar"]) == set(RADAR_KEYS)
    assert all(0.0 <= value <= 1.0 for value in run["radar"].values())


def test_stability_penalizes_invalid_calls_and_skewed_discard_share(tmp_path: Path) -> None:
    run = make_run(tmp_path / "runs", "20261210-000070Z-alpha-SEED70", invalid=9)
    evaluated = evaluate_run(run)
    assert evaluated is not None
    result = json.loads((run / "server-result.json").read_text(encoding="utf-8"))
    expected = 1 - 9 / result["tool_calls"]
    assert evaluated["axes"]["stability"] == pytest.approx(expected)

    no_discards = evaluate_run(
        make_run(
            tmp_path / "runs",
            "20261210-000071Z-alpha-SEED71",
            discards=0,
        )
    )
    assert no_discards is not None
    assert no_discards["axes"]["stability"] == pytest.approx(max(0.0, 1.0 - 0.5))


def test_the_score_cli_discovers_labels_and_writes_its_output(tmp_path: Path) -> None:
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
