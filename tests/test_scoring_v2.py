from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from balatro_bench.scoring_v2 import run_score, summarize
from tests.synthetic_runs import make_run

ROOT = Path(__file__).resolve().parents[1]

DIAGNOSTIC_KEYS = {
    "reach_counts",
    "final_boss_count",
    "early_failure_rate",
    "late_conversion",
    "floor_score",
    "sequence_scores",
    "history_scores",
}


def _record(
    won: bool,
    max_ante: int,
    *,
    run_id: str,
    seed: str = "SEED",
    timeline: list[dict] | None = None,
) -> dict:
    return {
        "run_id": run_id,
        "seed": seed,
        "scored": True,
        "replay_verified": True,
        "outcome": {
            "won": won,
            "max_ante": max_ante,
            "depth": 9 if won else max_ante,
        },
        "timeline": list(timeline or []),
    }


def _select(ante: int, key: str, *, ok: bool = True) -> dict:
    return {
        "name": "balatro_select_blind",
        "ok": ok,
        "ante": ante,
        "blind_key": key,
    }


def test_run_score_follows_the_fixed_power_curve() -> None:
    expected = {
        0: 0.0,
        1: 6.25,
        2: 15.749013,
        3: 27.042179,
        4: 39.685026,
        5: 53.436748,
        6: 68.142022,
        7: 83.690739,
    }
    for completed, score in expected.items():
        assert run_score(completed + 1, False) == pytest.approx(score, abs=1e-6)

    assert run_score(8, True) == 100.0
    assert run_score(9, True) == 100.0
    assert run_score(9, False) == pytest.approx(83.690739, abs=1e-6)
    assert run_score(0, False) == 0.0
    assert run_score(-3, False) == 0.0


def test_summarize_rounds_only_the_final_mean_half_up() -> None:
    panel = [
        _record(False, 2, run_id="run-1"),
        _record(False, 2, run_id="run-2"),
    ]

    result = summarize(panel)

    # Two runs of 6.25 average exactly 6.25, which banker's rounding would
    # display as 6.2. The standard requires half-up.
    assert result["score"] == 6.3
    assert result["diagnostics"]["history_scores"] == [6.3]
    assert result["diagnostics"]["sequence_scores"] == [6.3]
    assert result["diagnostics"]["floor_score"] == 6.3


def test_diagnostics_cover_reach_boss_early_late_and_sequence_views() -> None:
    panel = [
        _record(
            True,
            9,
            run_id="run-1",
            timeline=[
                _select(8, "bl_final_acorn"),
                _select(8, "bl_final_leaf"),
            ],
        ),
        _record(
            False,
            8,
            run_id="run-2",
            timeline=[_select(8, "bl_final_vessel")],
        ),
        _record(
            False,
            2,
            run_id="run-3",
            timeline=[_select(8, "bl_small"), _select(8, "bl_big")],
        ),
        _record(
            False,
            1,
            run_id="run-4",
            timeline=[_select(8, "bl_final_heart", ok=False)],
        ),
        _record(
            False,
            7,
            run_id="run-5",
            timeline=[_select(7, "bl_final_acorn"), _select(8, "bl_small")],
        ),
    ]

    result = summarize(panel, sequence_length=2)
    diagnostics = result["diagnostics"]

    assert set(diagnostics) == DIAGNOSTIC_KEYS
    assert diagnostics["reach_counts"] == [5, 4, 3, 3, 3, 3, 3, 2]
    assert diagnostics["final_boss_count"] == 2
    assert diagnostics["early_failure_rate"] == 0.4
    assert diagnostics["late_conversion"] == 0.3333
    assert diagnostics["floor_score"] == 0.0
    assert diagnostics["sequence_scores"] == [91.8, 3.1, 68.1]
    assert diagnostics["history_scores"] == [51.6]


def test_floor_score_counts_a_fractional_boundary_run() -> None:
    panel = (
        [_record(False, 1, run_id=f"zero-{index}") for index in range(1)]
        + [_record(False, 2, run_id=f"one-{index}") for index in range(2)]
        + [_record(False, 3, run_id=f"two-{index}") for index in range(3)]
    )

    result = summarize(panel)

    # The lowest fifth is 6 / 5 = 1.2 runs: the zero plus 0.2 of the next
    # run's 6.25, divided by 1.2.
    assert result["diagnostics"]["floor_score"] == 1.0


def test_partial_sequences_pool_history_by_five_game_position() -> None:
    panel = (
        [_record(False, 1, run_id=f"a-{index}") for index in range(5)]
        + [_record(False, 2, run_id=f"b-{index}") for index in range(5)]
        + [_record(False, 3, run_id=f"c-{index}") for index in range(5)]
        + [_record(False, 4, run_id=f"d-{index}") for index in range(5)]
        + [_record(True, 9, run_id=f"e-{index}") for index in range(3)]
    )

    diagnostics = summarize(panel)["diagnostics"]

    assert diagnostics["sequence_scores"] == [12.3, 100.0]
    assert diagnostics["history_scores"] == [37.5, 6.3, 15.7, 27.0]


def test_summarize_rejects_an_empty_panel_and_bad_sequence_length() -> None:
    with pytest.raises(ValueError):
        summarize([])

    record = _record(False, 2, run_id="run-1")
    for length in (0, -1, True):
        with pytest.raises(ValueError):
            summarize([record], sequence_length=length)


def test_summarize_accepts_an_iterator() -> None:
    panel = iter([_record(False, 2, run_id="run-1")])

    assert summarize(panel)["score"] == 6.3


def test_scoring_v2_imports_without_site_packages() -> None:
    completed = subprocess.run(
        [
            sys.executable,
            "-S",
            "-c",
            (
                "import sys; sys.path.insert(0, 'src');"
                "from balatro_bench.scoring_v2 import run_score;"
                "assert run_score(8, True) == 100.0"
            ),
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )

    assert completed.returncode == 0, completed.stderr


def test_the_public_bundle_reproduces_the_19_seed_backtest() -> None:
    records: dict[str, list[dict]] = {}
    for path in sorted((ROOT / "results" / "v1" / "runs").glob("*.json")):
        record = json.loads(path.read_text(encoding="utf-8"))
        records.setdefault(record["model_key"], []).append(record)

    common = set.intersection(
        *(
            {
                record["seed"]
                for record in model_records
                if record["scored"] and record["replay_verified"]
            }
            for model_records in records.values()
        )
    )
    assert len(common) == 19

    expected = {
        "deepseek-flash": 49.6,
        "hy-flash": 36.1,
        "muse-ember": 34.5,
        "step-5": 25.5,
    }
    for label, score in expected.items():
        panel = sorted(
            (
                record
                for record in records[label]
                if record["seed"] in common
                and record["scored"]
                and record["replay_verified"]
            ),
            key=lambda record: record["run_id"],
        )
        assert summarize(panel)["score"] == score

    deepseek = [
        record
        for record in records["deepseek-flash"]
        if record["seed"] in common
        and record["scored"]
        and record["replay_verified"]
    ]
    assert summarize(deepseek)["diagnostics"]["reach_counts"] == [
        19,
        17,
        16,
        14,
        11,
        8,
        8,
        5,
    ]


def test_the_score_cli_scores_public_records_on_common_seeds(
    tmp_path: Path,
) -> None:
    out = tmp_path / "public-v2.json"

    completed = subprocess.run(
        [
            sys.executable,
            str(ROOT / "tools" / "score.py"),
            "--results-dir",
            str(ROOT / "results" / "v1"),
            "--common-seeds",
            "--out",
            str(out),
        ],
        capture_output=True,
        text=True,
        check=False,
    )

    assert completed.returncode == 0, completed.stderr
    models = json.loads(out.read_text(encoding="utf-8"))["models"]
    assert {label: entry["score"] for label, entry in models.items()} == {
        "deepseek-flash": 49.6,
        "hy-flash": 36.1,
        "muse-ember": 34.5,
        "step-5": 25.5,
    }
    assert all(entry["runs_total"] == 19 for entry in models.values())


def test_the_score_cli_defaults_to_v2_and_keeps_token_totals_independent(
    tmp_path: Path,
) -> None:
    runs = tmp_path / "runs"
    usage = {
        "input": 1000,
        "output": 200,
        "cacheRead": 50,
        "cacheWrite": 25,
        "reasoning": 900,
    }
    make_run(
        runs,
        "20261210-000080Z-alpha-model-AAAAAA",
        seed="AAAAAA",
        max_ante=3,
        usage=usage,
    )
    make_run(
        runs,
        "20261210-000081Z-beta-model-BBBBBB",
        seed="BBBBBB",
        won=True,
        max_ante=8,
        usage=usage,
    )
    out = tmp_path / "metrics-v2.json"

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
    assert payload["standard"] == "v2"
    assert set(payload["models"]) == {"alpha-model", "beta-model"}
    alpha = payload["models"]["alpha-model"]
    assert alpha["score"] == 15.7
    assert set(alpha["diagnostics"]) == DIAGNOSTIC_KEYS
    assert alpha["usage"] == {
        "input": 1000,
        "output": 200,
        "reasoning": 900,
        "cache_read": 50,
        "cache_write": 25,
        "total": 1275,
    }


def test_the_score_cli_skips_unverified_runs(tmp_path: Path) -> None:
    runs = tmp_path / "runs"
    make_run(
        runs,
        "20261210-000090Z-alpha-model-AAAAAA",
        seed="AAAAAA",
        won=True,
        max_ante=8,
    )
    skipped_id = "20261210-000091Z-beta-model-BBBBBB"
    make_run(
        runs,
        skipped_id,
        seed="BBBBBB",
        max_ante=4,
        enriched=False,
    )
    out = tmp_path / "metrics-v2.json"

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
    beta = json.loads(out.read_text(encoding="utf-8"))["models"]["beta-model"]
    assert beta["runs_total"] == 1
    assert beta["runs_scored"] == 0
    assert beta["skipped"] == [skipped_id]
    assert "score" not in beta
    assert "diagnostics" not in beta
