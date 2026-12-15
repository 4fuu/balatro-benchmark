from __future__ import annotations

import importlib.util
import json
import shutil
from decimal import ROUND_HALF_UP, Decimal
from math import fsum
from pathlib import Path

import pytest

from balatro_bench.scoring import RADAR_KEYS, axis_definitions, group_definitions
from balatro_bench.scoring_v2 import STANDARD_NAME, run_score, summarize

ROOT = Path(__file__).resolve().parents[1]
MODEL_KEYS = ("alpha-model", "beta-model")
RADAR = {key: 0.5 for key in RADAR_KEYS}
MODEL_ONLY = {"schema_version", "standard", "axes_mean", "radar", "skipped", "runs", "learning", "batch_ids"}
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


def _read(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def _write(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=1) + "\n", encoding="utf-8")


def _seed(batch: int, index: int) -> str:
    return f"{chr(ord('A') + batch)}{index:05d}"


def _half_up(value: float) -> float:
    return float(Decimal(str(value)).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP))


def _outcome(model: int, index: int) -> tuple[bool, int, str]:
    if model == 1:
        max_ante = 3 if index == 0 else (9 if index == 99 else 2)
        return False, max_ante, ("game_over", "step_budget", "agent_exit")[index % 3]
    won = index % 13 == 0
    if won:
        return True, 9, "won"
    return False, 1 + index % 8, ("game_over", "step_budget", "agent_exit")[index % 3]


def _timeline(model: int, index: int, max_ante: int) -> list[dict]:
    event = {
        "seq": index + 1, "name": "balatro_select_blind", "ok": True,
        "ante": min(max_ante, 8), "round": 1, "phase": "blind_select",
        "dollars": index % 17, "score_total": None, "hand_type": None,
        "blind_key": "bl_small",
    }
    if max_ante >= 8 and (index + model * 3) % 11 == 0:
        event["ante"] = 8
        event["blind_key"] = "bl_final_acorn"
    return [event]


def _run(model_key: str, model: int, index: int, seed: str) -> tuple[dict, dict, dict]:
    won, max_ante, ending = _outcome(model, index)
    run_id = f"20261212-{model}{99 - index:03d}Z-{model_key}-{seed}"
    best_hand = 1000 + (index * 37 + model * 11) % 5000
    outcome = {
        "won": won, "ending": ending, "max_ante": max_ante,
        "depth": 9 if won else max_ante, "rounds_played": max_ante * 2,
        "best_hand": best_hand, "best_hand_type": HAND_TYPES[(index + model) % len(HAND_TYPES)],
        "dollars": index % 17, "tool_calls": 50 + index, "invalid_tool_calls": index % 4,
        "wall_time_seconds": round(100.0 + index * 0.5 + model * 0.25, 3),
    }
    usage = {
        "input": 1000 + index,
        "output": 200 + index * 2,
        "reasoning": 50 + index,
        "cache_read": 300 + index * 3,
        "cache_write": index % 3,
    }
    usage["total"] = usage["input"] + usage["output"] + usage["cache_read"] + usage["cache_write"]
    record = {
        "schema_version": "balatro-bench/run/v1",
        "standard": "v2",
        "run_id": run_id,
        "model_key": model_key,
        "seed": seed,
        "scored": True,
        "replay_verified": True,
        "outcome": outcome,
        "usage": usage,
        "score": _half_up(run_score(max_ante, won)),
        "axes": None,
        "final_board": {"jokers": ["Joker"], "hand_levels": {"Pair": 1}, "vouchers": [], "dollars": index % 17},
        "build_changes": [],
        "tool_counts": {"balatro_play_hand": 10},
        "timeline": _timeline(model, index, max_ante),
    }
    summary = {
        "run_id": run_id,
        "seed": seed,
        "score": record["score"],
        "depth": outcome["depth"],
        "won": won,
        "scored": True,
        "replay_verified": True,
    }
    learning = {
        "run_id": run_id,
        "seed": seed,
        "score": record["score"],
        "max_ante": max_ante,
        "won": won,
    }
    return record, summary, learning


def _learning(records: list[dict], entries: list[dict]) -> dict:
    raw = [run_score(record["outcome"]["max_ante"], record["outcome"]["won"]) for record in records]
    mid = len(raw) // 2
    if mid == 0:
        early = late = raw[0]
    else:
        early = fsum(raw[:mid]) / mid
        late = fsum(raw[mid:]) / (len(raw) - mid)
    return {
        "scored_count": len(raw),
        "early_mean": _half_up(early),
        "late_mean": _half_up(late),
        "delta": _half_up(late - early),
        "run_scores": entries,
    }


def _model(
    key: str,
    model: int,
    batch_id: str,
    records: list[dict],
    summaries: list[dict],
    learning: dict,
    provisional: bool | None = None,
) -> dict:
    outcomes = [record["outcome"] for record in records]
    wins = sum(1 for outcome in outcomes if outcome["won"])
    aggregate = summarize(records, sequence_length=20)
    usage = {name: sum(record["usage"][name] for record in records) for name in ("input", "output", "reasoning", "cache_read", "cache_write")}
    usage["total"] = usage["input"] + usage["output"] + usage["cache_read"] + usage["cache_write"]
    best_hand = max(outcome["best_hand"] for outcome in outcomes)
    best_types = sorted({outcome["best_hand_type"] for outcome in outcomes if outcome["best_hand"] == best_hand})
    tool_calls = sum(outcome["tool_calls"] for outcome in outcomes)
    invalid = sum(outcome["invalid_tool_calls"] for outcome in outcomes)
    data = {
        "schema_version": "balatro-bench/model/v1", "standard": "v2", "key": key,
        "name": key.replace("-", " ").title(), "provider": "Test", "model_id": f"test/{key}",
        "score": aggregate["score"], "group_scores": {}, "axes_mean": {}, "radar": RADAR,
        "runs_total": len(records), "runs_scored": len(records), "wins": wins,
        "win_rate": round(wins / len(records), 4),
        "mean_ante": round(sum(8 if outcome["won"] else min(8, outcome["max_ante"]) for outcome in outcomes) / len(records), 3),
        "max_ante": max(outcome["max_ante"] for outcome in outcomes),
        "worst_depth": min(outcome["depth"] for outcome in outcomes),
        "best_hand": best_hand, "best_hand_type": best_types[0],
        "invalid_rate": round(invalid / tool_calls, 4) if tool_calls else 0.0,
        "usage": usage, "wall_time_seconds": round(sum(outcome["wall_time_seconds"] for outcome in outcomes), 3),
        "skipped": [], "runs": summaries, "learning": learning,
        "batch_ids": [batch_id], "diagnostics": aggregate["diagnostics"],
    }
    if provisional is not None:
        data["provisional"] = provisional
    return data


def _v2_batch(
    bundle: Path,
    batch_id: str,
    batch: int,
    plans: dict[str, tuple[int, bool | None]] | None = None,
) -> None:
    sequences = [[_seed(batch, index) for index in range(start, start + 20)] for start in range(0, 100, 20)]
    panel = [seed for sequence in sequences for seed in sequence]
    all_runs: list[str] = []
    models: list[dict] = []
    for model, key in enumerate(MODEL_KEYS):
        if plans and key in plans:
            run_count, provisional = plans[key]
        else:
            run_count, provisional = len(panel), None
        records, summaries, entries = [], [], []
        for index, seed in enumerate(panel[:run_count]):
            record, summary, entry = _run(key, model, index, seed)
            _write(bundle / "runs" / f"{record['run_id']}.json", record)
            records.append(record)
            summaries.append(summary)
            entries.append(entry)
            all_runs.append(record["run_id"])
        models.append(
            _model(
                key,
                model,
                batch_id,
                records,
                summaries,
                _learning(records, entries),
                provisional,
            )
        )
    ordered = sorted(models, key=lambda model: (-model["score"], model["key"]))
    _write(
        bundle / "leaderboard.json",
        {
            "schema_version": "balatro-bench/leaderboard/v1",
            "standard": "v2",
            "generated_at": "2026-12-12T00:00:00Z",
            "models": [{key: value for key, value in model.items() if key not in MODEL_ONLY} for model in ordered],
        },
    )
    _write(
        bundle / "manifest.json",
        {
            "schema_version": "balatro-bench/results/v1", "standard": "v2",
            "standard_name": STANDARD_NAME, "generated_at": "2026-12-12T00:00:00Z",
            "source_commit": "deadbeef", "seeds": panel,
            "deck": "b_red", "stake": 1, "client": "pi", "clients": ["pi"],
            "groups": {}, "axes": {}, "sequences": sequences,
            "pi_version": "1.10.0", "thinking": "max", "max_steps": None, "history": True,
            "batches": [{
                "id": batch_id, "generated_at": "2026-12-12T00:00:00Z", "source_commit": "deadbeef",
                "models": sorted(model["key"] for model in models), "runs": all_runs,
                "runs_total": len(all_runs), "runs_scored": len(all_runs),
            }],
        },
    )
    for model in models:
        _write(bundle / "models" / f"{model['key']}.json", model)


def _v1_root(root: Path, seeds: list[str]) -> None:
    _write(
        root / "manifest.json",
        {
            "schema_version": "balatro-bench/results/v1", "standard": "v1",
            "standard_name": "Balatro Benchmark Scoring Standard v1",
            "generated_at": "2026-12-11T00:00:00Z", "source_commit": "deadbeef",
            "seeds": seeds, "deck": "b_red", "stake": 1, "client": "pi", "clients": ["pi"],
            "groups": group_definitions(), "axes": axis_definitions(), "batches": [],
        },
    )
    _write(
        root / "leaderboard.json",
        {"schema_version": "balatro-bench/leaderboard/v1", "standard": "v1", "generated_at": "2026-12-11T00:00:00Z", "models": []},
    )
    (root / "models").mkdir(parents=True, exist_ok=True)
    (root / "runs").mkdir(parents=True, exist_ok=True)


@pytest.fixture(scope="module")
def results_root(tmp_path_factory: pytest.TempPathFactory) -> Path:
    root = tmp_path_factory.mktemp("published") / "v1"
    _v1_root(root, ["LEG000"])
    for batch, batch_id in enumerate(("batch-a", "batch-b")):
        _v2_batch(root / "batches" / batch_id, batch_id, batch)
    return root


def _stage(tmp_path: Path, source: Path, name: str) -> Path:
    target = tmp_path / name
    shutil.copytree(source, target)
    return target


def _edit(path: Path, mutate) -> None:
    data = _read(path)
    mutate(data)
    _write(path, data)


def _edit_model(bundle: Path, mutate, key: str = "alpha-model") -> None:
    _edit(bundle / "models" / f"{key}.json", mutate)


def _edit_entry(bundle: Path, mutate, key: str = "alpha-model") -> None:
    def apply(leaderboard: dict) -> None:
        mutate(next(entry for entry in leaderboard["models"] if entry["key"] == key))
    _edit(bundle / "leaderboard.json", apply)


def _edit_summary(bundle: Path, index: int, mutate, key: str = "alpha-model") -> None:
    _edit_model(bundle, lambda model: mutate(model["runs"][index]), key)


def _edit_run(bundle: Path, index: int, mutate, key: str = "alpha-model") -> None:
    model = _read(bundle / "models" / f"{key}.json")
    _edit(bundle / "runs" / f"{model['runs'][index]['run_id']}.json", mutate)


def _errors(bundle: Path) -> list[str]:
    return VALIDATOR.validate(bundle, require_data=True)


def _check_cases(tmp_path: Path, source: Path, cases: list[tuple[str, object, str]]) -> None:
    for name, mutate, expected in cases:
        bundle = _stage(tmp_path, source, name.replace(" ", "-"))
        assert _errors(bundle) == []
        mutate(bundle)
        errors = _errors(bundle)
        assert any(expected in error for error in errors), (name, errors)


def _zero_run(bundle: Path, key: str, index: int) -> None:
    def zero(record: dict) -> None:
        record["outcome"].update({"best_hand": 0, "best_hand_type": None, "ending": "agent_exit"})
        record["timeline"] = []
    _edit_run(bundle, index, zero, key)


def _zero_model(bundle: Path, key: str) -> None:
    model = _read(bundle / "models" / f"{key}.json")
    for index in range(len(model["runs"])):
        _zero_run(bundle, key, index)
    _edit_model(bundle, lambda value: value.update(best_hand=0, best_hand_type=None), key)
    _edit_entry(bundle, lambda value: value.update(best_hand=0, best_hand_type=None), key)


def test_zero_move_run_and_all_zero_model_are_valid(results_root: Path, tmp_path: Path) -> None:
    source = results_root / "batches" / "batch-a"

    single = _stage(tmp_path, source, "zero-run")
    _zero_run(single, "beta-model", 0)
    assert _errors(single) == []

    all_zero = _stage(tmp_path, source, "zero-model")
    _zero_model(all_zero, "beta-model")
    assert _errors(all_zero) == []


def test_malformed_published_seed_returns_no_panel(results_root: Path, tmp_path: Path) -> None:
    root = tmp_path / "v1"
    _v1_root(root, ["LEG000"])
    (root / "batches").mkdir()
    shutil.copytree(results_root / "batches" / "batch-a", root / "batches" / "batch-a")
    _edit(
        root / "batches" / "batch-a" / "manifest.json",
        lambda manifest: manifest["sequences"][0].__setitem__(0, {}),
    )

    errors = VALIDATOR.validate(root, allow_empty=True, require_data=True)

    assert any("six uppercase alphanumeric" in error for error in errors), errors


def test_valid_published_batches_and_staging_directories(results_root: Path, tmp_path: Path) -> None:
    assert VALIDATOR.validate(results_root, allow_empty=True, require_data=True) == []
    published = results_root / "batches" / "batch-a"
    assert _errors(published) == []
    run_ids = [summary["run_id"] for summary in _read(published / "models" / "alpha-model.json")["runs"]]
    assert run_ids != sorted(run_ids)

    assert _errors(_stage(tmp_path, published, "arbitrary-staging-name")) == []
    loose = tmp_path / "loose" / "batches"
    loose.mkdir(parents=True)
    shutil.copytree(published, loose / "not-a-published-batch")
    assert _errors(loose / "not-a-published-batch") == []


def test_manifest_contract(results_root: Path, tmp_path: Path) -> None:
    source = results_root / "batches" / "batch-a"

    def set_manifest(key: str, value):
        return lambda bundle: _edit(bundle / "manifest.json", lambda manifest: manifest.__setitem__(key, value))

    def second_batch(bundle: Path) -> None:
        _edit(bundle / "manifest.json", lambda manifest: manifest["batches"].append(dict(manifest["batches"][0], id="batch-two")))

    cases = [
        ("standard_name", set_manifest("standard_name", "v1"), "wrong standard_name"),
        ("deck", set_manifest("deck", "b_blue"), "deck must be"),
        ("stake", set_manifest("stake", 2), "stake must be 1"),
        ("stake type", set_manifest("stake", True), "stake must be an integer"),
        ("client", set_manifest("client", "other"), "client must be"),
        ("clients", set_manifest("clients", []), "clients must be"),
        ("pi_version", set_manifest("pi_version", "1.9.0"), "pi_version"),
        ("thinking", set_manifest("thinking", "high"), "thinking"),
        ("max_steps", set_manifest("max_steps", 250), "max_steps"),
        ("history", set_manifest("history", False), "history"),
        ("groups", set_manifest("groups", {"outcome": {}}), "groups must be empty"),
        ("axes", set_manifest("axes", {"depth": {}}), "axes must be empty"),
        ("source_commit", lambda bundle: _edit(bundle / "manifest.json", lambda manifest: manifest["batches"][0].__setitem__("source_commit", "other")), "source_commit does not match"),
        ("sequences", lambda bundle: _edit(bundle / "manifest.json", lambda manifest: manifest["sequences"].pop()), "sequences must be 5 arrays"),
        ("sequence length", lambda bundle: _edit(bundle / "manifest.json", lambda manifest: manifest["sequences"][0].pop()), "5 arrays of 20 seeds"),
        ("seed format", lambda bundle: _edit(bundle / "manifest.json", lambda manifest: manifest["sequences"][0].__setitem__(0, "abc123")), "six uppercase alphanumeric"),
        ("duplicate seed", lambda bundle: _edit(bundle / "manifest.json", lambda manifest: manifest["sequences"][0].__setitem__(1, manifest["sequences"][0][0])), "panel seeds must be distinct"),
        ("flattened seeds", lambda bundle: _edit(bundle / "manifest.json", lambda manifest: manifest.__setitem__("seeds", manifest["seeds"][::-1])), "flattened sequences"),
        ("one batch", second_batch, "exactly one batch"),
    ]
    _check_cases(tmp_path, source, cases)


def test_model_run_learning_contract(results_root: Path, tmp_path: Path) -> None:
    source = results_root / "batches" / "batch-a"

    def model(mutate):
        return lambda bundle: _edit_model(bundle, mutate)

    def entry(mutate):
        return lambda bundle: _edit_entry(bundle, mutate)

    def summary(index: int, mutate):
        return lambda bundle: _edit_summary(bundle, index, mutate)

    def run(index: int, mutate):
        return lambda bundle: _edit_run(bundle, index, mutate)

    def batch(mutate):
        return lambda bundle: _edit(bundle / "manifest.json", lambda manifest: mutate(manifest["batches"][0]))

    def swap(items: list) -> None:
        items[0], items[1] = items[1], items[0]

    def uncapped(bundle: Path) -> None:
        current = _read(bundle / "models" / "alpha-model.json")
        values = [_read(bundle / "runs" / f"{item['run_id']}.json")["outcome"]["max_ante"] for item in current["runs"]]
        _edit_model(bundle, lambda model: model.__setitem__("mean_ante", round(sum(values) / 100, 3)))

    def wrong_depth(bundle: Path) -> None:
        _edit_summary(bundle, 0, lambda summary: summary.__setitem__("depth", 8))
        _edit_run(bundle, 0, lambda record: record["outcome"].__setitem__("depth", 8))

    cases = [
        ("group_scores", model(lambda value: value.__setitem__("group_scores", {"depth": 1})), "group_scores must be empty"),
        ("axes_mean", model(lambda value: value.__setitem__("axes_mean", {"depth": 1})), "axes_mean must be empty"),
        ("diagnostics keys", model(lambda value: value["diagnostics"].pop("floor_score")), "diagnostics has wrong keys"),
        ("entry diagnostics", entry(lambda value: value["diagnostics"]["sequence_scores"].__setitem__(0, value["diagnostics"]["sequence_scores"][0] + 0.1)), "diagnostics does not match"),
        ("entry score", entry(lambda value: value.__setitem__("score", value["score"] + 0.1)), "score does not match"),
        ("summary order", model(lambda value: swap(value["runs"])), "out of panel order"),
        ("learning order", model(lambda value: swap(value["learning"]["run_scores"])), "out of panel order"),
        ("duplicate run", model(lambda value: value["runs"].__setitem__(1, dict(value["runs"][0]))), "duplicate run"),
        ("missing run", model(lambda value: value["runs"].pop()), "must carry all 100"),
        ("learning score", model(lambda value: value["learning"]["run_scores"][0].__setitem__("score", value["learning"]["run_scores"][0]["score"] + 0.1)), "learning.run_scores[0].score"),
        ("learning mean", model(lambda value: value["learning"].__setitem__("early_mean", value["learning"]["early_mean"] + 0.1)), "learning.early_mean"),
        ("summary seed", summary(0, lambda value: value.__setitem__("seed", "ZZZZZZ")), "out of panel order"),
        ("axes", run(0, lambda value: value.__setitem__("axes", {})), "axes key set to null"),
        ("missing axes", run(0, lambda value: value.pop("axes")), "axes key set to null"),
        ("positive hand type", run(0, lambda value: value["outcome"].__setitem__("best_hand_type", None)), "positive best hand needs"),
        ("model best hand type", model(lambda value: value.__setitem__("best_hand_type", None)), "best_hand_type"),
        ("run score", run(0, lambda value: value.__setitem__("score", value["score"] + 0.1)), "v2 run score"),
        ("bad ending", run(0, lambda value: value["outcome"].__setitem__("ending", "crashed")), "ending must be one of"),
        ("won ending", run(0, lambda value: value["outcome"].__setitem__("ending", "game_over")), "won run must end with 'won'"),
        ("won game_over state", run(0, lambda value: value["timeline"][-1].__setitem__("phase", "game_over")), "won run cannot end in a 'game_over' replay state"),
        ("depth", wrong_depth, "outcome.depth must be"),
        ("zero usage", run(0, lambda value: value["usage"].update({key: 0 for key in value["usage"]})), "total must be positive"),
        ("unscored", summary(0, lambda value: value.__setitem__("scored", False)), "is not scored"),
        ("skipped", model(lambda value: value.__setitem__("skipped", ["extra"])), "skipped must be empty"),
        ("batch_ids", model(lambda value: value.__setitem__("batch_ids", ["other"])), "batch_ids"),
        ("batch runs", batch(lambda value: value["runs"].pop()), "runs do not match"),
        ("batch models", batch(lambda value: value["models"].append("ghost")), "models do not match"),
        ("wins", model(lambda value: value.__setitem__("wins", value["wins"] + 1)), "wins does not match"),
        ("mean anteced", uncapped, "mean_ante"),
    ]
    _check_cases(tmp_path, source, cases)


def test_won_run_rejects_game_over_behind_a_trailing_null_phase(results_root: Path, tmp_path: Path) -> None:
    bundle = _stage(tmp_path, results_root / "batches" / "batch-a", "won-game-over-behind-null")

    def mark(record: dict) -> None:
        last = record["timeline"][-1]
        last["phase"] = "game_over"
        record["timeline"].append(dict(last, seq=last["seq"] + 1, phase=None))

    _edit_run(bundle, 0, mark)
    errors = _errors(bundle)
    assert any("won run cannot end in a 'game_over' replay state" in error for error in errors), errors


def test_scores_diagnostics_usage_and_counts(results_root: Path, tmp_path: Path) -> None:
    source = results_root / "batches" / "batch-a"

    def edit(kind: str, mutate):
        if kind == "run":
            return lambda bundle: _edit_run(bundle, 0, mutate)
        if kind == "model":
            return lambda bundle: _edit_model(bundle, mutate)
        return lambda bundle: _edit_entry(bundle, mutate)

    beta = _read(source / "models" / "beta-model.json")
    rounded_mean = _half_up(sum(item["score"] for item in beta["learning"]["run_scores"]) / 100)
    assert rounded_mean != beta["score"]

    def rounded_score(bundle: Path) -> None:
        _edit_model(bundle, lambda model: model.__setitem__("score", rounded_mean), "beta-model")
        _edit_entry(bundle, lambda entry: entry.__setitem__("score", rounded_mean), "beta-model")

    def tamper_diagnostics(bundle: Path) -> None:
        def change(value: dict) -> None:
            value["sequence_scores"][0] += 0.1
        _edit_model(bundle, lambda model: change(model["diagnostics"]))
        _edit_entry(bundle, lambda entry: change(entry["diagnostics"]))

    def bad_usage(value: dict) -> None:
        value["usage"] = {"input": 14, "output": 3, "cache_read": 10, "reasoning": 2, "total": 0}

    cases = [
        ("rounded aggregate", rounded_score, "scoring_v2.summarize"),
        ("diagnostics", tamper_diagnostics, "diagnostics do not match scoring_v2.summarize"),
        ("run total", edit("run", lambda value: value["usage"].__setitem__("total", value["usage"]["total"] + 1)), "total must be input + output"),
        ("usage without cache_write", edit("run", bad_usage), "total must be input + output"),
        ("model usage", edit("model", lambda value: value["usage"].__setitem__("input", value["usage"]["input"] + 1)), "usage.input does not match"),
        ("entry usage", edit("entry", lambda value: value["usage"].__setitem__("total", value["usage"]["total"] + 1)), "total must be input + output"),
        ("runs_total", edit("model", lambda value: value.__setitem__("runs_total", 99)), "runs_total must be 100"),
        ("runs_scored", edit("model", lambda value: value.__setitem__("runs_scored", 99)), "runs_scored must be 100"),
    ]
    _check_cases(tmp_path, source, cases)

    for field, value in (("runs_total", 199), ("runs_scored", 0)):
        bundle = _stage(tmp_path, source, f"batch-{field}")
        _edit(bundle / "manifest.json", lambda manifest: manifest["batches"][0].__setitem__(field, value))
        assert any("does not match" in error or "must be scored" in error for error in _errors(bundle)), field


def test_learning_uses_unrounded_half_means(results_root: Path, tmp_path: Path) -> None:
    source = results_root / "batches" / "batch-a"
    model = _read(source / "models" / "beta-model.json")
    learning = model["learning"]
    displayed_early = _half_up(sum(item["score"] for item in learning["run_scores"][:50]) / 50)
    displayed_late = _half_up(sum(item["score"] for item in learning["run_scores"][50:]) / 50)
    displayed_delta = _half_up(displayed_late - displayed_early)
    assert displayed_early != learning["early_mean"]
    assert displayed_delta != learning["delta"]

    _check_cases(
        tmp_path,
        source,
        [
            ("early mean", lambda bundle: _edit_model(bundle, lambda value: value["learning"].__setitem__("early_mean", displayed_early), "beta-model"), "learning.early_mean"),
            ("delta", lambda bundle: _edit_model(bundle, lambda value: value["learning"].__setitem__("delta", displayed_delta), "beta-model"), "learning.delta"),
        ],
    )


def test_seed_uniqueness_across_batches_and_legacy(results_root: Path, tmp_path: Path) -> None:
    duplicate = _stage(tmp_path, results_root / "batches" / "batch-a", "batch-copy")
    _edit(duplicate / "manifest.json", lambda manifest: manifest["batches"][0].__setitem__("id", "batch-copy"))
    for key in MODEL_KEYS:
        _edit_model(duplicate, lambda model: model.__setitem__("batch_ids", ["batch-copy"]), key)

    root = tmp_path / "duplicate-root"
    _v1_root(root, ["LEG000"])
    (root / "batches").mkdir()
    shutil.copytree(results_root / "batches" / "batch-a", root / "batches" / "batch-a")
    shutil.copytree(duplicate, root / "batches" / "batch-copy")
    assert any("seeds also published in batch" in error for error in _errors(root))

    legacy = tmp_path / "legacy-root"
    _v1_root(legacy, ["A00000"])
    (legacy / "batches").mkdir()
    shutil.copytree(results_root / "batches" / "batch-a", legacy / "batches" / "batch-a")
    assert any("overlap the legacy v1 panel" in error for error in _errors(legacy))


def test_published_batch_id_and_v2_declaration(results_root: Path, tmp_path: Path) -> None:
    root = tmp_path / "v1"
    _v1_root(root, ["LEG000"])
    (root / "batches").mkdir()
    shutil.copytree(results_root / "batches" / "batch-a", root / "batches" / "batch-directory")
    assert any("must match its directory" in error for error in _errors(root / "batches" / "batch-directory"))

    declared = tmp_path / "declared"
    _v1_root(declared, ["LEG000"])
    (declared / "batches").mkdir()
    shutil.copytree(results_root / "batches" / "batch-a", declared / "batches" / "batch-a")
    _edit(declared / "batches" / "batch-a" / "manifest.json", lambda manifest: manifest.__setitem__("standard", "v1"))
    assert any("must declare standard 'v2'" in error for error in _errors(declared))


def test_airlock_and_allowlist(results_root: Path, tmp_path: Path) -> None:
    source = results_root / "batches" / "batch-a"

    bundle = _stage(tmp_path, source, "raw")
    _edit_run(bundle, 0, lambda value: value.__setitem__("raw_events", []))
    assert any("forbidden key" in error for error in _errors(bundle))

    bundle = _stage(tmp_path, source, "private")
    _edit_model(bundle, lambda value: value.__setitem__("name", "leaked PRIVATE KEY"))
    assert any("forbidden string" in error for error in _errors(bundle))

    for name, setup, expected in (
        ("compose", lambda path: (path / "compose.log").write_text("log", encoding="utf-8"), "forbidden file"),
        ("sqlite", lambda path: (path / "runs" / "leak.sqlite").write_text("blob", encoding="utf-8"), "forbidden database file"),
        ("transcript", lambda path: (path / "transcript.json").write_text("{}", encoding="utf-8"), "unexpected file in bundle"),
        ("workspace", lambda path: ((path / "workspace").mkdir(), (path / "workspace" / "notes.txt").write_text("x", encoding="utf-8")), "workspace contents"),
    ):
        bundle = _stage(tmp_path, source, name)
        setup(bundle)
        assert any(expected in error for error in _errors(bundle)), name

    bundle = _stage(tmp_path, source, "orphan")
    (bundle / "runs" / "orphan.json").write_text("{}", encoding="utf-8")
    assert any("orphan run record" in error for error in _errors(bundle))

    bundle = _stage(tmp_path, source, "missing")
    model = _read(bundle / "models" / "alpha-model.json")
    (bundle / "runs" / f"{model['runs'][0]['run_id']}.json").unlink()
    assert any("missing run record" in error for error in _errors(bundle))

    bundle = _stage(tmp_path, source, "oversized")
    model = _read(bundle / "models" / "alpha-model.json")
    path = bundle / "runs" / f"{model['runs'][0]['run_id']}.json"
    path.write_text(path.read_text(encoding="utf-8") + " " * 600_000, encoding="utf-8")
    assert any("limit" in error for error in _errors(bundle))


@pytest.mark.parametrize(
    "name,mutate",
    [
        ("summary", lambda bundle: _edit_model(bundle, lambda model: model["runs"].__setitem__(0, "bad"))),
        ("ending list", lambda bundle: _edit_run(bundle, 0, lambda value: value["outcome"].__setitem__("ending", []))),
        ("ending int", lambda bundle: _edit_run(bundle, 0, lambda value: value["outcome"].__setitem__("ending", 3))),
        ("depth string", lambda bundle: _edit_run(bundle, 0, lambda value: value["outcome"].__setitem__("depth", "9"))),
        ("diagnostics list", lambda bundle: _edit_model(bundle, lambda model: model.__setitem__("diagnostics", []))),
        ("learning entry", lambda bundle: _edit_model(bundle, lambda model: model["learning"]["run_scores"].__setitem__(0, []))),
        ("usage list", lambda bundle: _edit_run(bundle, 0, lambda value: value.__setitem__("usage", []))),
        ("outcome list", lambda bundle: _edit_run(bundle, 0, lambda value: value.__setitem__("outcome", []))),
        ("sequences null", lambda bundle: _edit(bundle / "manifest.json", lambda manifest: manifest.__setitem__("sequences", [None] * 5))),
        ("batch null", lambda bundle: _edit(bundle / "manifest.json", lambda manifest: manifest.__setitem__("batches", [None]))),
        ("leaderboard entry", lambda bundle: _edit(bundle / "leaderboard.json", lambda leaderboard: leaderboard["models"].__setitem__(0, None))),
        ("batch runs dicts", lambda bundle: _edit(bundle / "manifest.json", lambda manifest: manifest["batches"][0].__setitem__("runs", [{}]))),
    ],
)
def test_wrong_types_do_not_crash(results_root: Path, tmp_path: Path, name: str, mutate) -> None:
    bundle = _stage(tmp_path, results_root / "batches" / "batch-a", name.replace(" ", "-"))
    mutate(bundle)
    errors = _errors(bundle)
    assert errors


def _partial_batch(
    tmp_path: Path,
    name: str,
    plans: dict[str, tuple[int, bool | None]],
) -> Path:
    root = tmp_path / name / "v1"
    _v1_root(root, ["LEG000"])
    bundle = root / "batches" / "batch-p"
    _v2_batch(bundle, "batch-p", 2, plans)
    return bundle


@pytest.fixture(scope="module")
def provisional_root(tmp_path_factory: pytest.TempPathFactory) -> Path:
    root = tmp_path_factory.mktemp("provisional") / "v1"
    _v1_root(root, ["LEG000"])
    _v2_batch(
        root / "batches" / "batch-p",
        "batch-p",
        2,
        {"alpha-model": (20, True), "beta-model": (60, True)},
    )
    return root


@pytest.mark.parametrize("run_count", [20, 40, 60, 80])
def test_provisional_complete_sequence_prefixes_are_valid(tmp_path: Path, run_count: int) -> None:
    bundle = _partial_batch(
        tmp_path,
        f"prefix-{run_count}",
        {"alpha-model": (run_count, True), "beta-model": (run_count, True)},
    )

    assert _errors(bundle) == []


def test_mixed_provisional_prefix_lengths_are_valid(provisional_root: Path) -> None:
    assert _errors(provisional_root / "batches" / "batch-p") == []


def test_non_provisional_partial_and_bad_counts_are_rejected(tmp_path: Path) -> None:
    bundle = _partial_batch(
        tmp_path,
        "fifty",
        {"alpha-model": (50, True), "beta-model": (50, True)},
    )
    errors = _errors(bundle)
    assert any("runs must carry all 100" in error for error in errors), errors

    source = _stage(
        tmp_path,
        _partial_batch(
            tmp_path,
            "visible",
            {"alpha-model": (20, True), "beta-model": (20, True)},
        ),
        "partial-cases",
    )

    def strip_provisional(bundle: Path) -> None:
        _edit_model(bundle, lambda value: value.pop("provisional", None))
        _edit_entry(bundle, lambda value: value.pop("provisional", None))

    def false_provisional(bundle: Path) -> None:
        _edit_model(bundle, lambda value: value.__setitem__("provisional", False))
        _edit_entry(bundle, lambda value: value.__setitem__("provisional", False))

    def drop_entry_provisional(bundle: Path) -> None:
        _edit_entry(bundle, lambda value: value.pop("provisional", None))

    def string_provisional(bundle: Path) -> None:
        _edit_model(bundle, lambda value: value.__setitem__("provisional", "true"))
        _edit_entry(bundle, lambda value: value.__setitem__("provisional", "true"))

    def swapped_runs(bundle: Path) -> None:
        def swap(value: dict) -> None:
            value["runs"][0], value["runs"][1] = value["runs"][1], value["runs"][0]
        _edit_model(bundle, swap)

    def wrong_start_seed(bundle: Path) -> None:
        manifest = _read(bundle / "manifest.json")
        replacement = manifest["sequences"][1][0]
        model = _read(bundle / "models" / "alpha-model.json")
        run_path = bundle / "runs" / f"{model['runs'][0]['run_id']}.json"

        def change_model(value: dict) -> None:
            value["runs"][0]["seed"] = replacement
            value["learning"]["run_scores"][0]["seed"] = replacement
        _edit_model(bundle, change_model)
        _edit(run_path, lambda record: record.__setitem__("seed", replacement))

    def tamper_diagnostics_shape(bundle: Path) -> None:
        def change(value: dict) -> None:
            value["diagnostics"]["sequence_scores"].append(0.0)
        _edit_model(bundle, change)
        _edit_entry(bundle, change)

    def tamper_learning(bundle: Path) -> None:
        _edit_model(
            bundle,
            lambda value: value["learning"].__setitem__(
                "early_mean", value["learning"]["early_mean"] + 0.1
            ),
        )

    def tamper_score(bundle: Path) -> None:
        _edit_model(bundle, lambda value: value.__setitem__("score", value["score"] + 0.1))
        _edit_entry(bundle, lambda value: value.__setitem__("score", value["score"] + 0.1))

    def tamper_runs_total(bundle: Path) -> None:
        _edit_model(bundle, lambda value: value.__setitem__("runs_total", 100))
        _edit_entry(bundle, lambda value: value.__setitem__("runs_total", 100))

    def tamper_replay(bundle: Path) -> None:
        _edit_run(
            bundle,
            0,
            lambda value: value.__setitem__("replay_verified", False),
        )

    def tamper_batch_total(bundle: Path) -> None:
        _edit(
            bundle / "manifest.json",
            lambda manifest: manifest["batches"][0].__setitem__("runs_total", 100),
        )

    cases = [
        ("missing provisional", strip_provisional, "provisional"),
        ("false provisional", false_provisional, "provisional"),
        ("one-sided provisional", drop_entry_provisional, "provisional"),
        ("string provisional", string_provisional, "provisional"),
        ("swapped runs", swapped_runs, "out of panel order"),
        ("starts at s2", wrong_start_seed, "out of panel order"),
        ("diagnostics shape", tamper_diagnostics_shape, "sequence_scores must be 1 numbers"),
        ("learning actual half", tamper_learning, "learning.early_mean"),
        ("score actual count", tamper_score, "scoring_v2.summarize"),
        ("runs total actual count", tamper_runs_total, "runs_total must be 20"),
        ("replay actual runs", tamper_replay, "must be replay verified"),
        ("batch actual total", tamper_batch_total, "runs_total does not match"),
    ]
    for name, mutate, expected in cases:
        copy = _stage(tmp_path, source, name.replace(" ", "-"))
        mutate(copy)
        errors = _errors(copy)
        assert any(expected in error for error in errors), (name, errors)


def test_full_panel_rejects_provisional_marker_mismatch(
    results_root: Path, tmp_path: Path
) -> None:
    source = results_root / "batches" / "batch-a"

    def both(value):
        def mutate(bundle: Path) -> None:
            _edit_model(bundle, lambda model: model.__setitem__("provisional", value))
            _edit_entry(bundle, lambda entry: entry.__setitem__("provisional", value))
        return mutate

    for name, mutate, expected in (
        (
            "model-only",
            lambda bundle: _edit_model(
                bundle, lambda value: value.__setitem__("provisional", True)
            ),
            "must omit provisional",
        ),
        (
            "entry-only",
            lambda bundle: _edit_entry(
                bundle, lambda value: value.__setitem__("provisional", True)
            ),
            "must omit provisional",
        ),
        ("both-true", both(True), "must omit provisional"),
        ("both-false", both(False), "must omit provisional"),
    ):
        bundle = _stage(tmp_path, source, name)
        mutate(bundle)
        errors = _errors(bundle)
        assert any(expected in error for error in errors), (name, errors)
