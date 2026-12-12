from __future__ import annotations

import importlib.util
import json
import shutil
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

import pytest

from balatro_bench.scoring import axis_definitions, group_definitions
from balatro_bench.scoring_v2 import STANDARD_NAME, run_score, summarize

ROOT = Path(__file__).resolve().parents[1]

LEADERBOARD_SCHEMA = "balatro-bench/leaderboard/v1"
MODEL_SCHEMA = "balatro-bench/model/v1"
RESULTS_SCHEMA = "balatro-bench/results/v1"
RUN_SCHEMA = "balatro-bench/run/v1"

MODEL_KEYS = ("alpha-model", "beta-model")
LEADERBOARD_FIELDS = (
    "key",
    "name",
    "provider",
    "model_id",
    "score",
    "group_scores",
    "runs_total",
    "runs_scored",
    "wins",
    "win_rate",
    "mean_ante",
    "max_ante",
    "worst_depth",
    "best_hand",
    "best_hand_type",
    "invalid_rate",
    "usage",
    "wall_time_seconds",
    "diagnostics",
)
RADAR = {
    "discard_share": 0.25,
    "skip_rate": 0.0,
    "shop_activity": 0.5,
    "wiki_lookup": 0.0,
    "hand_focus": 0.4,
    "cards_per_play": 0.75,
}
HAND_TYPES = ("High Card", "Pair", "Two Pair", "Flush", "Straight")


def _validator():
    spec = importlib.util.spec_from_file_location(
        "validate_results_v2", ROOT / "tools" / "validate_results.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


VALIDATOR = _validator()


def _write_json(path: Path, data: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=1) + "\n", encoding="utf-8")


def _read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _seed(batch_index: int, index: int) -> str:
    return f"{chr(ord('A') + batch_index)}{index:05d}"


def _half_up(value: float, places: int = 1) -> float:
    quantum = Decimal(1).scaleb(-places)
    return float(Decimal(str(value)).quantize(quantum, rounding=ROUND_HALF_UP))


def _outcome(model_index: int, index: int) -> tuple[bool, int, str]:
    if model_index == 1:
        max_ante = 3 if index == 0 else 2
        ending = ("game_over", "step_budget", "agent_exit")[index % 3]
        return False, max_ante, ending
    won = index % 13 == 0
    if won:
        return True, 9, "won"
    max_ante = 1 + index % 8
    ending = ("game_over", "step_budget", "agent_exit")[index % 3]
    return False, max_ante, ending


def _timeline(model_index: int, index: int, max_ante: int) -> list[dict]:
    event = {
        "seq": index + 1,
        "name": "balatro_select_blind",
        "ok": True,
        "ante": min(max_ante, 8),
        "round": 1,
        "phase": "blind_select",
        "dollars": index % 17,
        "score_total": None,
        "hand_type": None,
    }
    if max_ante >= 8 and (index + model_index * 3) % 11 == 0:
        event["ante"] = 8
        event["blind_key"] = "bl_final_acorn"
    else:
        event["blind_key"] = "bl_small"
    return [event]


def _usage(index: int, model_index: int) -> dict[str, int]:
    usage = {
        "input": 1000 + index,
        "output": 200 + index * 2,
        "reasoning": 50 + index,
        "cache_read": 300 + index * 3,
        "cache_write": index % 3,
    }
    usage["total"] = (
        usage["input"] + usage["output"] + usage["cache_read"] + usage["cache_write"]
    )
    return usage


def _run_record(
    batch_id: str,
    model_key: str,
    model_index: int,
    index: int,
    seed: str,
) -> tuple[dict, dict, dict]:
    won, max_ante, ending = _outcome(model_index, index)
    run_id = f"20261212-{model_index}{index:03d}Z-{model_key}-{seed}"
    best_hand = 1000 + (index * 37 + model_index * 11) % 5000
    outcome = {
        "won": won,
        "ending": ending,
        "max_ante": max_ante,
        "depth": 9 if won else max_ante,
        "rounds_played": max_ante * 2,
        "best_hand": best_hand,
        "best_hand_type": HAND_TYPES[(index + model_index) % len(HAND_TYPES)],
        "dollars": index % 17,
        "tool_calls": 50 + index,
        "invalid_tool_calls": index % 4,
        "wall_time_seconds": round(100.0 + index * 0.5 + model_index * 0.25, 3),
    }
    record = {
        "schema_version": RUN_SCHEMA,
        "standard": "v2",
        "run_id": run_id,
        "model_key": model_key,
        "seed": seed,
        "scored": True,
        "replay_verified": True,
        "outcome": outcome,
        "usage": _usage(index, model_index),
        "score": summarize(
            [{"outcome": outcome, "timeline": _timeline(model_index, index, max_ante)}]
        )["score"],
        "axes": None,
        "final_board": {
            "jokers": ["Joker"],
            "hand_levels": {"Pair": 1},
            "vouchers": [],
            "dollars": index % 17,
        },
        "build_changes": [],
        "tool_counts": {"balatro_play_hand": 10},
        "timeline": _timeline(model_index, index, max_ante),
    }
    summary = {
        "run_id": run_id,
        "seed": seed,
        "score": record["score"],
        "depth": outcome["depth"],
        "max_ante": max_ante,
        "won": won,
        "scored": True,
        "replay_verified": True,
    }
    learning_run = {
        "run_id": run_id,
        "seed": seed,
        "score": record["score"],
        "max_ante": max_ante,
        "won": won,
    }
    _ = batch_id
    return record, summary, learning_run


def _learning(records: list[dict], learning_runs: list[dict]) -> dict:
    raw = [
        run_score(record["outcome"]["max_ante"], record["outcome"]["won"])
        for record in records
    ]
    mid = len(raw) // 2
    early_raw = sum(raw[:mid]) / mid
    late_raw = sum(raw[mid:]) / (len(raw) - mid)
    return {
        "scored_count": len(raw),
        "early_mean": _half_up(early_raw),
        "late_mean": _half_up(late_raw),
        "delta": _half_up(late_raw - early_raw),
        "run_scores": learning_runs,
    }


def _model_record(
    model_key: str, model_index: int, batch_id: str, records: list[dict], summaries: list[dict], learning: dict
) -> dict:
    usage = {
        key: sum(record["usage"][key] for record in records)
        for key in ("input", "output", "reasoning", "cache_read", "cache_write")
    }
    usage["total"] = (
        usage["input"] + usage["output"] + usage["cache_read"] + usage["cache_write"]
    )
    outcomes = [record["outcome"] for record in records]
    wins = sum(1 for outcome in outcomes if outcome["won"])
    aggregate = summarize(records, sequence_length=20)
    best_hand = max(outcome["best_hand"] for outcome in outcomes)
    best_types = {
        outcome["best_hand_type"]
        for outcome in outcomes
        if outcome["best_hand"] == best_hand
    }
    tool_calls = sum(outcome["tool_calls"] for outcome in outcomes)
    invalid_calls = sum(outcome["invalid_tool_calls"] for outcome in outcomes)
    return {
        "schema_version": MODEL_SCHEMA,
        "standard": "v2",
        "key": model_key,
        "name": model_key.replace("-", " ").title(),
        "provider": "Test",
        "model_id": f"test/{model_key}",
        "score": aggregate["score"],
        "group_scores": {},
        "axes_mean": {},
        "radar": RADAR,
        "runs_total": len(records),
        "runs_scored": len(records),
        "wins": wins,
        "win_rate": round(wins / len(records), 4),
        "mean_ante": round(
            sum(
                8 if outcome["won"] else outcome["max_ante"]
                for outcome in outcomes
            )
            / len(records),
            3,
        ),
        "max_ante": max(outcome["max_ante"] for outcome in outcomes),
        "worst_depth": min(outcome["depth"] for outcome in outcomes),
        "best_hand": best_hand,
        "best_hand_type": next(iter(best_types)),
        "invalid_rate": round(invalid_calls / tool_calls, 4) if tool_calls else 0.0,
        "usage": usage,
        "wall_time_seconds": round(
            sum(outcome["wall_time_seconds"] for outcome in outcomes), 3
        ),
        "skipped": [],
        "runs": summaries,
        "learning": learning,
        "batch_ids": [batch_id],
        "diagnostics": aggregate["diagnostics"],
    }


def _write_v2_batch(bundle: Path, batch_id: str, batch_index: int) -> None:
    sequences = [
        [_seed(batch_index, index) for index in range(start, start + 20)]
        for start in range(0, 100, 20)
    ]
    panel = [seed for sequence in sequences for seed in sequence]
    all_runs: list[str] = []
    models: list[dict] = []
    for model_index, model_key in enumerate(MODEL_KEYS):
        records: list[dict] = []
        summaries: list[dict] = []
        learning_runs: list[dict] = []
        for index, seed in enumerate(panel):
            record, summary, learning_run = _run_record(
                batch_id, model_key, model_index, index, seed
            )
            _write_json(bundle / "runs" / f"{record['run_id']}.json", record)
            records.append(record)
            summaries.append(summary)
            learning_runs.append(learning_run)
            all_runs.append(record["run_id"])
        models.append(
            _model_record(
                model_key,
                model_index,
                batch_id,
                records,
                summaries,
                _learning(records, learning_runs),
            )
        )

    ordered = sorted(models, key=lambda model: (-model["score"], model["key"]))
    leaderboard = {
        "schema_version": LEADERBOARD_SCHEMA,
        "standard": "v2",
        "generated_at": "2026-12-12T00:00:00Z",
        "models": [
            {field: model[field] for field in LEADERBOARD_FIELDS} for model in ordered
        ],
    }
    manifest = {
        "schema_version": RESULTS_SCHEMA,
        "standard": "v2",
        "standard_name": STANDARD_NAME,
        "generated_at": "2026-12-12T00:00:00Z",
        "source_commit": "deadbeef",
        "seeds": panel,
        "deck": "b_red",
        "stake": 1,
        "client": "pi",
        "clients": ["pi"],
        "groups": {},
        "axes": {},
        "sequences": sequences,
        "pi_version": "1.10.0",
        "thinking": "max",
        "max_steps": None,
        "history": True,
        "batches": [
            {
                "id": batch_id,
                "generated_at": "2026-12-12T00:00:00Z",
                "source_commit": "deadbeef",
                "models": sorted(model["key"] for model in models),
                "runs": all_runs,
                "runs_total": len(all_runs),
                "runs_scored": len(all_runs),
            }
        ],
    }
    _write_json(bundle / "manifest.json", manifest)
    _write_json(bundle / "leaderboard.json", leaderboard)
    for model in models:
        _write_json(bundle / "models" / f"{model['key']}.json", model)


def _write_v1_root(root: Path, legacy_seeds: list[str]) -> None:
    _write_json(
        root / "manifest.json",
        {
            "schema_version": RESULTS_SCHEMA,
            "standard": "v1",
            "standard_name": "Balatro Benchmark Scoring Standard v1",
            "generated_at": "2026-12-11T00:00:00Z",
            "source_commit": "deadbeef",
            "seeds": legacy_seeds,
            "deck": "b_red",
            "stake": 1,
            "client": "pi",
            "clients": ["pi"],
            "groups": group_definitions(),
            "axes": axis_definitions(),
            "batches": [],
        },
    )
    _write_json(
        root / "leaderboard.json",
        {
            "schema_version": LEADERBOARD_SCHEMA,
            "standard": "v1",
            "generated_at": "2026-12-11T00:00:00Z",
            "models": [],
        },
    )
    (root / "models").mkdir(parents=True, exist_ok=True)
    (root / "runs").mkdir(parents=True, exist_ok=True)


@pytest.fixture(scope="module")
def results_root(tmp_path_factory: pytest.TempPathFactory) -> Path:
    root = tmp_path_factory.mktemp("published") / "v1"
    _write_v1_root(root, ["LEG000"])
    for batch_index, batch_id in enumerate(("batch-a", "batch-b")):
        _write_v2_batch(root / "batches" / batch_id, batch_id, batch_index)
    return root


def _stage(tmp_path: Path, source: Path, name: str = "staging") -> Path:
    target = tmp_path / name
    shutil.copytree(source, target)
    return target


def _edit_manifest(bundle: Path, mutate) -> None:
    path = bundle / "manifest.json"
    manifest = _read_json(path)
    mutate(manifest)
    _write_json(path, manifest)


def _edit_leaderboard(bundle: Path, mutate) -> None:
    path = bundle / "leaderboard.json"
    leaderboard = _read_json(path)
    mutate(leaderboard)
    _write_json(path, leaderboard)


def _edit_model(bundle: Path, key: str, mutate) -> None:
    path = bundle / "models" / f"{key}.json"
    model = _read_json(path)
    mutate(model)
    _write_json(path, model)


def _edit_run(bundle: Path, run_id: str, mutate) -> None:
    path = bundle / "runs" / f"{run_id}.json"
    run = _read_json(path)
    mutate(run)
    _write_json(path, run)


def test_valid_published_batches_and_staging_directories(results_root: Path, tmp_path: Path) -> None:
    assert VALIDATOR.validate(results_root, allow_empty=True, require_data=True) == []

    published = results_root / "batches" / "batch-a"
    assert VALIDATOR.validate(published, require_data=True) == []

    staged = _stage(tmp_path, published)
    assert VALIDATOR.validate(staged, require_data=True) == []

    renamed = _stage(tmp_path, published, "not-the-batch-id")
    assert VALIDATOR.validate(renamed, require_data=True) == []

    loose_batches = tmp_path / "loose" / "batches"
    loose_batches.mkdir(parents=True)
    loose = loose_batches / "not-a-published-batch"
    shutil.copytree(published, loose)
    assert VALIDATOR.validate(loose, require_data=True) == []


def test_v2_manifest_contract(results_root: Path, tmp_path: Path) -> None:
    source = results_root / "batches" / "batch-a"

    def second_batch(manifest: dict) -> None:
        manifest["batches"].append(dict(manifest["batches"][0], id="batch-second"))

    cases = [
        (
            "standard_name",
            lambda manifest: manifest.__setitem__("standard_name", "v1"),
            "wrong standard_name",
        ),
        ("deck", lambda manifest: manifest.__setitem__("deck", "b_blue"), "deck must be"),
        ("stake", lambda manifest: manifest.__setitem__("stake", 2), "stake must be 1"),
        ("client", lambda manifest: manifest.__setitem__("client", "other"), "client must be"),
        ("clients", lambda manifest: manifest.__setitem__("clients", []), "clients must be"),
        (
            "pi_version",
            lambda manifest: manifest.__setitem__("pi_version", "1.9.0"),
            "pi_version",
        ),
        (
            "thinking",
            lambda manifest: manifest.__setitem__("thinking", "high"),
            "thinking",
        ),
        (
            "max_steps",
            lambda manifest: manifest.__setitem__("max_steps", 250),
            "max_steps",
        ),
        ("history", lambda manifest: manifest.__setitem__("history", False), "history"),
        (
            "groups",
            lambda manifest: manifest.__setitem__("groups", {"outcome": {}}),
            "groups must be empty",
        ),
        (
            "axes",
            lambda manifest: manifest.__setitem__("axes", {"depth": {}}),
            "axes must be empty",
        ),
        (
            "sequence count",
            lambda manifest: manifest["sequences"].pop(),
            "sequences must be 5 arrays",
        ),
        (
            "sequence length",
            lambda manifest: manifest["sequences"][0].pop(),
            "must be 20 seeds",
        ),
        (
            "seed format",
            lambda manifest: manifest["sequences"][0].__setitem__(0, "abc123"),
            "six uppercase alphanumeric",
        ),
        (
            "duplicate seed",
            lambda manifest: manifest["sequences"][0].__setitem__(
                1, manifest["sequences"][0][0]
            ),
            "panel seeds must be distinct",
        ),
        (
            "flattened order",
            lambda manifest: manifest.__setitem__("seeds", manifest["seeds"][::-1]),
            "flattened sequences",
        ),
        (
            "one batch",
            second_batch,
            "exactly one batch",
        ),
    ]

    for name, mutate, expected in cases:
        bundle = _stage(tmp_path, source, f"manifest-{name.replace(' ', '-')}")
        assert VALIDATOR.validate(bundle, require_data=True) == []
        _edit_manifest(bundle, mutate)
        errors = VALIDATOR.validate(bundle, require_data=True)
        assert any(expected in error for error in errors), (name, errors)


def test_v2_model_run_and_learning_contract(results_root: Path, tmp_path: Path) -> None:
    source = results_root / "batches" / "batch-a"

    def change_model(bundle: Path, mutate) -> None:
        _edit_model(bundle, "alpha-model", mutate)

    def swap_runs(bundle: Path) -> None:
        _edit_model(
            bundle,
            "alpha-model",
            lambda model: model["runs"].__setitem__(
                slice(0, 2), [model["runs"][1], model["runs"][0]]
            ),
        )

    def duplicate_run(bundle: Path) -> None:
        _edit_model(
            bundle,
            "alpha-model",
            lambda model: model["runs"].__setitem__(1, dict(model["runs"][0])),
        )

    def drop_run(bundle: Path) -> None:
        _edit_model(bundle, "alpha-model", lambda model: model["runs"].pop())

    def swap_learning(bundle: Path) -> None:
        _edit_model(
            bundle,
            "alpha-model",
            lambda model: model["learning"]["run_scores"].__setitem__(
                slice(0, 2),
                [
                    model["learning"]["run_scores"][1],
                    model["learning"]["run_scores"][0],
                ],
            ),
        )

    def change_learning_score(bundle: Path) -> None:
        _edit_model(
            bundle,
            "alpha-model",
            lambda model: model["learning"]["run_scores"][0].__setitem__(
                "score", model["learning"]["run_scores"][0]["score"] + 0.1
            ),
        )

    def change_summary_seed(bundle: Path) -> None:
        _edit_model(
            bundle,
            "alpha-model",
            lambda model: model["runs"][0].__setitem__("seed", "ZZZZZZ"),
        )

    def change_run(bundle: Path, mutate) -> None:
        model = _read_json(bundle / "models" / "alpha-model.json")
        _edit_run(bundle, model["runs"][0]["run_id"], mutate)

    def change_entry(bundle: Path, mutate) -> None:
        _edit_leaderboard(
            bundle,
            lambda leaderboard: mutate(
                next(
                    entry
                    for entry in leaderboard["models"]
                    if entry["key"] == "alpha-model"
                )
            ),
        )

    def change_batch(bundle: Path, mutate) -> None:
        _edit_manifest(bundle, lambda manifest: mutate(manifest["batches"][0]))

    def uncapped_mean(bundle: Path) -> None:
        model = _read_json(bundle / "models" / "alpha-model.json")
        records = [
            _read_json(bundle / "runs" / f"{summary['run_id']}.json")
            for summary in model["runs"]
        ]
        value = round(
            sum(record["outcome"]["max_ante"] for record in records) / len(records),
            3,
        )
        _edit_model(
            bundle,
            "alpha-model",
            lambda current: current.__setitem__("mean_ante", value),
        )

    cases = [
        (
            "group_scores",
            lambda bundle: change_model(
                bundle, lambda model: model.__setitem__("group_scores", {"depth": 1})
            ),
            "group_scores must be empty",
        ),
        (
            "axes_mean",
            lambda bundle: change_model(
                bundle, lambda model: model.__setitem__("axes_mean", {"depth": 1})
            ),
            "axes_mean must be empty",
        ),
        (
            "model diagnostics",
            lambda bundle: change_model(
                bundle, lambda model: model["diagnostics"].pop("floor_score")
            ),
            "diagnostics has wrong keys",
        ),
        (
            "leaderboard diagnostics",
            lambda bundle: change_entry(
                bundle,
                lambda entry: entry["diagnostics"]["sequence_scores"].__setitem__(
                    0, entry["diagnostics"]["sequence_scores"][0] + 0.1
                ),
            ),
            "diagnostics does not match",
        ),
        (
            "leaderboard score",
            lambda bundle: change_entry(
                bundle, lambda entry: entry.__setitem__("score", entry["score"] + 0.1)
            ),
            "score does not match",
        ),
        ("panel order", swap_runs, "out of panel order"),
        ("duplicate run", duplicate_run, "duplicate run"),
        ("missing run", drop_run, "must carry all 100"),
        ("learning order", swap_learning, "out of panel order"),
        (
            "learning score",
            change_learning_score,
            "learning.run_scores[0].score",
        ),
        ("summary seed", change_summary_seed, "out of panel order"),
        (
            "run axes",
            lambda bundle: change_run(bundle, lambda run: run.__setitem__("axes", {})),
            "axes null",
        ),
        (
            "run score",
            lambda bundle: change_run(
                bundle, lambda run: run.__setitem__("score", run["score"] + 0.1)
            ),
            "v2 run score",
        ),
        (
            "run ending",
            lambda bundle: change_run(
                bundle,
                lambda run: run["outcome"].__setitem__("ending", "crashed"),
            ),
            "ending must be one of",
        ),
        (
            "unscored summary",
            lambda bundle: change_model(
                bundle, lambda model: model["runs"][0].__setitem__("scored", False)
            ),
            "is not scored",
        ),
        (
            "learning mean",
            lambda bundle: change_model(
                bundle,
                lambda model: model["learning"].__setitem__(
                    "early_mean", model["learning"]["early_mean"] + 0.1
                ),
            ),
            "learning.early_mean",
        ),
        (
            "skipped",
            lambda bundle: change_model(
                bundle, lambda model: model.__setitem__("skipped", ["extra"])
            ),
            "skipped must be empty",
        ),
        (
            "batch_ids",
            lambda bundle: change_model(
                bundle, lambda model: model.__setitem__("batch_ids", ["other"])
            ),
            "batch_ids",
        ),
        (
            "batch runs",
            lambda bundle: change_batch(bundle, lambda batch: batch["runs"].pop()),
            "runs do not match",
        ),
        (
            "batch models",
            lambda bundle: change_batch(
                bundle, lambda batch: batch["models"].append("ghost")
            ),
            "models do not match",
        ),
        (
            "model wins",
            lambda bundle: change_model(
                bundle, lambda model: model.__setitem__("wins", model["wins"] + 1)
            ),
            "wins does not match",
        ),
        (
            "mean ante cap",
            uncapped_mean,
            "mean_ante",
        ),
    ]

    for name, mutate, expected in cases:
        bundle = _stage(tmp_path, source, f"model-{name.replace(' ', '-')}")
        assert VALIDATOR.validate(bundle, require_data=True) == []
        mutate(bundle)
        errors = VALIDATOR.validate(bundle, require_data=True)
        assert any(expected in error for error in errors), (name, errors)


def test_v2_scores_use_unrounded_outcomes(results_root: Path, tmp_path: Path) -> None:
    bundle = _stage(tmp_path, results_root / "batches" / "batch-a")
    model = _read_json(bundle / "models" / "beta-model.json")
    rounded_mean = _half_up(
        sum(run["score"] for run in model["learning"]["run_scores"])
        / len(model["learning"]["run_scores"])
    )
    assert rounded_mean != model["score"]

    def set_score(current: dict) -> None:
        current["score"] = rounded_mean

    _edit_model(bundle, "beta-model", set_score)
    _edit_leaderboard(
        bundle,
        lambda leaderboard: next(
            entry
            for entry in leaderboard["models"]
            if entry["key"] == "beta-model"
        ).__setitem__("score", rounded_mean),
    )

    errors = VALIDATOR.validate(bundle, require_data=True)

    assert any("scoring_v2.summarize" in error for error in errors), errors


def test_v2_diagnostics_must_match_summarize(results_root: Path, tmp_path: Path) -> None:
    bundle = _stage(tmp_path, results_root / "batches" / "batch-a")

    def change(value: dict) -> None:
        value["sequence_scores"][0] = value["sequence_scores"][0] + 0.1

    _edit_model(bundle, "alpha-model", lambda model: change(model["diagnostics"]))
    _edit_leaderboard(
        bundle,
        lambda leaderboard: change(
            next(
                entry
                for entry in leaderboard["models"]
                if entry["key"] == "alpha-model"
            )["diagnostics"]
        ),
    )

    errors = VALIDATOR.validate(bundle, require_data=True)

    assert any("diagnostics.sequence_scores[0]" in error for error in errors), errors


def test_v2_usage_counts_and_batch_integrity(results_root: Path, tmp_path: Path) -> None:
    source = results_root / "batches" / "batch-a"

    def edit(bundle: Path, target: str, mutate) -> None:
        if target == "run":
            model = _read_json(bundle / "models" / "alpha-model.json")
            _edit_run(bundle, model["runs"][0]["run_id"], mutate)
        elif target == "model":
            _edit_model(bundle, "alpha-model", mutate)
        elif target == "entry":
            _edit_leaderboard(
                bundle,
                lambda leaderboard: mutate(
                    next(
                        entry
                        for entry in leaderboard["models"]
                        if entry["key"] == "alpha-model"
                    )
                ),
            )
        else:
            _edit_manifest(bundle, lambda manifest: mutate(manifest["batches"][0]))

    cases = [
        (
            "run total",
            "run",
            lambda run: run["usage"].__setitem__(
                "total", run["usage"]["total"] + 1
            ),
            "total must be input + output",
        ),
        (
            "model usage",
            "model",
            lambda model: model["usage"].__setitem__(
                "input", model["usage"]["input"] + 1
            ),
            "usage.input does not match",
        ),
        (
            "entry usage",
            "entry",
            lambda entry: entry["usage"].__setitem__(
                "total", entry["usage"]["total"] + 1
            ),
            "total must be input + output",
        ),
        (
            "runs_total",
            "model",
            lambda model: model.__setitem__("runs_total", 99),
            "runs_total must be 100",
        ),
        (
            "runs_scored",
            "model",
            lambda model: model.__setitem__("runs_scored", 99),
            "runs_scored must be 100",
        ),
        (
            "batch runs_total",
            "batch",
            lambda batch: batch.__setitem__("runs_total", batch["runs_total"] - 1),
            "runs_total does not match",
        ),
        (
            "batch runs_scored",
            "batch",
            lambda batch: batch.__setitem__("runs_scored", 0),
            "every v2 run must be scored",
        ),
    ]

    for name, target, mutate, expected in cases:
        bundle = _stage(tmp_path, source, f"counts-{name.replace(' ', '-')}")
        assert VALIDATOR.validate(bundle, require_data=True) == []
        edit(bundle, target, mutate)
        errors = VALIDATOR.validate(bundle, require_data=True)
        assert any(expected in error for error in errors), (name, errors)


def test_v2_seed_uniqueness_across_batches_and_legacy(
    results_root: Path, tmp_path: Path
) -> None:
    assert VALIDATOR.validate(results_root, allow_empty=True, require_data=True) == []

    duplicate = _stage(
        tmp_path,
        results_root / "batches" / "batch-a",
        "batch-copy",
    )
    _edit_manifest(
        duplicate,
        lambda manifest: manifest["batches"][0].__setitem__("id", "batch-copy"),
    )
    for key in MODEL_KEYS:
        _edit_model(
            duplicate,
            key,
            lambda model: model.__setitem__("batch_ids", ["batch-copy"]),
        )
    duplicate_root = tmp_path / "duplicate-root"
    _write_v1_root(duplicate_root, ["LEG000"])
    (duplicate_root / "batches").mkdir()
    shutil.copytree(
        results_root / "batches" / "batch-a", duplicate_root / "batches" / "batch-a"
    )
    shutil.copytree(duplicate, duplicate_root / "batches" / "batch-copy")

    errors = VALIDATOR.validate(duplicate_root, allow_empty=True, require_data=True)
    assert any("seeds also published in batch" in error for error in errors), errors

    legacy_root = tmp_path / "legacy-root"
    _write_v1_root(legacy_root, ["A00000"])
    (legacy_root / "batches").mkdir()
    shutil.copytree(
        results_root / "batches" / "batch-a", legacy_root / "batches" / "batch-a"
    )

    errors = VALIDATOR.validate(legacy_root, allow_empty=True, require_data=True)
    assert any("overlap the legacy v1 panel" in error for error in errors), errors


def test_v2_published_batch_directory_must_match_its_id(
    results_root: Path, tmp_path: Path
) -> None:
    root = tmp_path / "v1"
    _write_v1_root(root, ["LEG000"])
    batches = root / "batches"
    batches.mkdir()
    bundle = batches / "batch-directory"
    shutil.copytree(results_root / "batches" / "batch-a", bundle)

    errors = VALIDATOR.validate(bundle, require_data=True)

    assert any("must match its directory" in error for error in errors), errors


def test_v2_learning_uses_unrounded_half_means(results_root: Path, tmp_path: Path) -> None:
    source = results_root / "batches" / "batch-a"
    model = _read_json(source / "models" / "beta-model.json")
    learning = model["learning"]
    displayed_early = _half_up(
        sum(run["score"] for run in learning["run_scores"][:50]) / 50
    )
    displayed_delta = _half_up(
        learning["late_mean"] - learning["early_mean"]
    )
    assert displayed_early != learning["early_mean"]
    assert displayed_delta != learning["delta"]

    bundle = _stage(tmp_path, source, "learning-early")
    _edit_model(
        bundle,
        "beta-model",
        lambda current: current["learning"].__setitem__(
            "early_mean", displayed_early
        ),
    )
    errors = VALIDATOR.validate(bundle, require_data=True)
    assert any("learning.early_mean" in error for error in errors), errors

    bundle = _stage(tmp_path, source, "learning-delta")
    _edit_model(
        bundle,
        "beta-model",
        lambda current: current["learning"].__setitem__(
            "delta", displayed_delta
        ),
    )
    errors = VALIDATOR.validate(bundle, require_data=True)
    assert any("learning.delta" in error for error in errors), errors


def test_a_published_batch_must_declare_v2(results_root: Path, tmp_path: Path) -> None:
    root = tmp_path / "v1"
    _write_v1_root(root, ["LEG000"])
    shutil.copytree(results_root / "batches" / "batch-a", root / "batches" / "batch-a")
    _edit_manifest(
        root / "batches" / "batch-a",
        lambda manifest: manifest.__setitem__("standard", "v1"),
    )

    errors = VALIDATOR.validate(root, allow_empty=True, require_data=True)

    assert any("must declare standard 'v2'" in error for error in errors), errors


def test_v2_keeps_the_public_airlock_and_layout_checks(
    results_root: Path, tmp_path: Path
) -> None:
    source = results_root / "batches" / "batch-a"

    bundle = _stage(tmp_path, source, "private-run")
    model = _read_json(bundle / "models" / "alpha-model.json")
    run_id = model["runs"][0]["run_id"]
    _edit_run(bundle, run_id, lambda run: run.__setitem__("raw_events", []))
    assert any(
        "forbidden key" in error
        for error in VALIDATOR.validate(bundle, require_data=True)
    )

    bundle = _stage(tmp_path, source, "private-string")
    _edit_model(
        bundle,
        "alpha-model",
        lambda model: model.__setitem__("name", "leaked PRIVATE KEY"),
    )
    assert any(
        "forbidden string" in error
        for error in VALIDATOR.validate(bundle, require_data=True)
    )

    bundle = _stage(tmp_path, source, "forbidden-file")
    (bundle / "compose.log").write_text("log", encoding="utf-8")
    assert any(
        "forbidden file" in error
        for error in VALIDATOR.validate(bundle, require_data=True)
    )

    bundle = _stage(tmp_path, source, "forbidden-database")
    (bundle / "runs" / "leak.sqlite").write_text("blob", encoding="utf-8")
    assert any(
        "forbidden database file" in error
        for error in VALIDATOR.validate(bundle, require_data=True)
    )

    bundle = _stage(tmp_path, source, "workspace")
    (bundle / "workspace").mkdir()
    (bundle / "workspace" / "notes.txt").write_text("private", encoding="utf-8")
    assert any(
        "workspace contents" in error
        for error in VALIDATOR.validate(bundle, require_data=True)
    )

    bundle = _stage(tmp_path, source, "orphan")
    (bundle / "runs" / "orphan.json").write_text("{}", encoding="utf-8")
    assert any(
        "orphan run record" in error
        for error in VALIDATOR.validate(bundle, require_data=True)
    )

    bundle = _stage(tmp_path, source, "missing-run")
    model = _read_json(bundle / "models" / "alpha-model.json")
    (bundle / "runs" / f"{model['runs'][0]['run_id']}.json").unlink()
    assert any(
        "missing run record" in error
        for error in VALIDATOR.validate(bundle, require_data=True)
    )

    bundle = _stage(tmp_path, source, "oversized")
    model = _read_json(bundle / "models" / "alpha-model.json")
    path = bundle / "runs" / f"{model['runs'][0]['run_id']}.json"
    path.write_text(path.read_text(encoding="utf-8") + " " * 600_000, encoding="utf-8")
    assert any(
        "limit" in error for error in VALIDATOR.validate(bundle, require_data=True)
    )


def test_v2_run_score_is_half_up_per_run(results_root: Path, tmp_path: Path) -> None:
    bundle = _stage(tmp_path, results_root / "batches" / "batch-a")
    model = _read_json(bundle / "models" / "beta-model.json")
    summary = model["runs"][0]
    run = _read_json(bundle / "runs" / f"{summary['run_id']}.json")
    expected = _half_up(run_score(run["outcome"]["max_ante"], run["outcome"]["won"]))
    assert summary["score"] == expected

    def truncate(current: dict) -> None:
        current["score"] = round(current["score"], 1) - 0.1

    _edit_run(bundle, run["run_id"], truncate)
    errors = VALIDATOR.validate(bundle, require_data=True)
    assert any("v2 run score" in error for error in errors), errors
