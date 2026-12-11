from __future__ import annotations

import importlib.util
import json
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

from balatro_bench.publish import (
    MAX_RUN_BYTES,
    assert_public,
    discover_runs,
    extract_usage,
    publish_results,
    resolve_model_meta,
)
from balatro_bench.scoring import axis_definitions, group_definitions
from tests.synthetic_runs import make_run

ROOT = Path(__file__).resolve().parents[1]

ALPHA_WIN = "20261210-000100Z-alpha-model-AAAAAA"
ALPHA_SKIPPED = "20261210-000101Z-alpha-model-CCCCCC"
BETA_LOSS = "20261210-000102Z-beta-model-BBBBBB"
ALPHA_NEW = "20261210-000103Z-alpha-model-DDDDDD"


def _validator():
    spec = importlib.util.spec_from_file_location(
        "validate_results", ROOT / "tools" / "validate_results.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


VALIDATOR = _validator()


def _recorded_runs(root: Path) -> Path:
    runs = root / "runs"
    make_run(
        runs,
        ALPHA_WIN,
        seed="AAAAAA",
        won=True,
        max_ante=8,
        jokers=[
            {"key": "j_hanging_chad", "name": "Hanging Chad"},
            {"key": "j_photograph", "name": "Photograph"},
            {"key": "j_throwback", "name": "Throwback"},
            {"key": "j_acrobat", "name": "Acrobat"},
        ],
        dollars={ante: 30 for ante in range(1, 9)},
        rerolls=True,
        agent_sqlite=123,
        compose_text="agent-1 | https://magpie-gateway.invalid sk-wouldleak API_KEY",
        final_text="done https://magpie-gateway.invalid sk-wouldleak",
        workspace_text="notes with sk-wouldleak and API_KEY",
    )
    make_run(
        runs,
        ALPHA_SKIPPED,
        seed="CCCCCC",
        won=False,
        max_ante=4,
        enriched=False,
    )
    make_run(
        runs,
        BETA_LOSS,
        seed="BBBBBB",
        won=False,
        max_ante=5,
        levels=[1, 1, 1, 1, 1],
        dollars={ante: 5 for ante in range(1, 6)},
    )
    return runs


def _publish(out: Path, **kwargs) -> dict:
    runs = kwargs.pop("runs", None) or _recorded_runs(out.parent)
    return publish_results(
        runs,
        out=out,
        batch_id=kwargs.pop("batch_id", "batch-a"),
        source_commit=kwargs.pop("source_commit", "deadbeef"),
        **kwargs,
    )


def _models(out: Path) -> dict[str, dict]:
    return {
        path.stem: json.loads(path.read_text(encoding="utf-8"))
        for path in (out / "models").glob("*.json")
    }


def test_discover_runs_filters_by_label_since_pattern_and_seed(tmp_path: Path) -> None:
    runs = _recorded_runs(tmp_path)

    assert {ref.run_id for ref in discover_runs(runs)} == {
        ALPHA_WIN,
        ALPHA_SKIPPED,
        BETA_LOSS,
    }
    assert {ref.run_id for ref in discover_runs(runs, labels=["alpha-model"])} == {
        ALPHA_WIN,
        ALPHA_SKIPPED,
    }
    assert {ref.run_id for ref in discover_runs(runs, since="20261210-000101")} == {
        ALPHA_SKIPPED,
        BETA_LOSS,
    }
    assert {ref.run_id for ref in discover_runs(runs, pattern="*beta*")} == {BETA_LOSS}
    assert {ref.run_id for ref in discover_runs(runs, seeds=["AAAAAA"])} == {ALPHA_WIN}


def test_published_run_records_stay_below_the_size_limit(tmp_path: Path) -> None:
    runs = tmp_path / "runs"
    run = make_run(runs, ALPHA_WIN, seed="AAAAAA", won=True, max_ante=8)
    enriched = [
        json.loads(line)
        for line in (run / "events.enriched.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    plain = [
        json.loads(line)
        for line in (run / "events.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    seq = max(event["seq"] for event in plain)
    for _ in range(20000):
        seq += 1
        event = {
            "seq": seq,
            "ts": "2026-12-10T00:00:00Z",
            "kind": "tool",
            "name": "balatro_wiki_search",
            "arguments": {"query": "flush"},
            "ok": True,
            "error": None,
            "duration_ms": 1.0,
            "state": {
                "phase": "selecting_hand",
                "ante": 8,
                "round": 24,
                "dollars": 10,
                "won": True,
                "last_score": None,
            },
        }
        enriched.append(event)
        plain.append(event)
    (run / "events.enriched.jsonl").write_text(
        "".join(json.dumps(event) + "\n" for event in enriched), encoding="utf-8"
    )
    (run / "events.jsonl").write_text(
        "".join(json.dumps(event) + "\n" for event in plain), encoding="utf-8"
    )

    out = tmp_path / "results" / "v1"
    publish_results(
        runs,
        labels=["alpha-model"],
        out=out,
        batch_id="huge",
        source_commit="deadbeef",
    )

    path = out / "runs" / f"{ALPHA_WIN}.json"
    assert path.stat().st_size <= MAX_RUN_BYTES
    assert len(json.loads(path.read_text(encoding="utf-8"))["timeline"]) < 20000


def test_publish_writes_the_public_bundle_and_passes_validation(tmp_path: Path) -> None:
    out = tmp_path / "results" / "v1"
    summary = _publish(
        out,
        model_meta={
            "beta-model": {
                "name": "Beta Model",
                "provider": "beta",
                "model_id": "beta-1",
            }
        },
    )

    assert summary["published_models"] == ["alpha-model", "beta-model"]
    assert summary["runs_total"] == 3
    assert summary["runs_scored"] == 2
    assert summary["skipped"] == [ALPHA_SKIPPED]

    manifest = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["schema_version"] == "balatro-bench/results/v1"
    assert manifest["standard"] == "v1"
    assert manifest["source_commit"] == "deadbeef"
    assert manifest["deck"] == "b_red"
    assert manifest["stake"] == 1
    assert manifest["seeds"] == ["AAAAAA", "BBBBBB", "CCCCCC"]
    assert sum(axis["weight"] for axis in manifest["axes"].values()) == pytest.approx(1.0)
    assert set(manifest["groups"]) == {"outcome", "strategy", "execution"}
    assert manifest["batches"][0]["id"] == "batch-a"
    assert set(manifest["batches"][0]["models"]) == {"alpha-model", "beta-model"}

    leaderboard = json.loads((out / "leaderboard.json").read_text(encoding="utf-8"))
    assert leaderboard["schema_version"] == "balatro-bench/leaderboard/v1"
    assert [model["key"] for model in leaderboard["models"]] == [
        "alpha-model",
        "beta-model",
    ]
    alpha = leaderboard["models"][0]
    assert alpha["score"] > leaderboard["models"][1]["score"]
    assert alpha["runs_total"] == 2
    assert alpha["runs_scored"] == 1
    assert alpha["wins"] == 1
    assert alpha["usage"]["reasoning"] == 123
    beta = leaderboard["models"][1]
    assert beta["name"] == "Beta Model"
    assert beta["provider"] == "beta"
    assert beta["model_id"] == "beta-1"

    alpha_model = _models(out)["alpha-model"]
    assert len(alpha_model["axes_mean"]) == 10
    assert len(alpha_model["radar"]) == 6
    assert alpha_model["skipped"] == [ALPHA_SKIPPED]
    assert [run["run_id"] for run in alpha_model["runs"]] == [
        ALPHA_WIN,
        ALPHA_SKIPPED,
    ]
    assert [run["scored"] for run in alpha_model["runs"]] == [True, False]

    scored_run = json.loads(
        (out / "runs" / f"{ALPHA_WIN}.json").read_text(encoding="utf-8")
    )
    skipped_run = json.loads(
        (out / "runs" / f"{ALPHA_SKIPPED}.json").read_text(encoding="utf-8")
    )
    assert scored_run["scored"] is True
    assert scored_run["replay_verified"] is True
    assert scored_run["axes"] is not None
    assert scored_run["score"] is not None
    assert scored_run["outcome"]["won"] is True
    assert scored_run["final_board"]["jokers"]
    assert scored_run["tool_counts"]["balatro_play_hand"] >= 1
    assert scored_run["timeline"]
    assert skipped_run["scored"] is False
    assert skipped_run["replay_verified"] is False
    assert skipped_run["score"] is None
    assert skipped_run["axes"] is None

    for path in (out / "runs").glob("*.json"):
        assert path.stat().st_size < MAX_RUN_BYTES

    assert VALIDATOR.validate(out, require_data=True) == []


def test_the_published_bundle_never_carries_private_run_data(tmp_path: Path) -> None:
    out = tmp_path / "results" / "v1"
    _publish(out)

    for path in out.rglob("*.json"):
        text = path.read_text(encoding="utf-8")
        assert "raw_events" not in text
        assert "compose_log" not in text
        assert "magpie-gateway" not in text
        assert "sk-wouldleak" not in text
        assert "API_KEY" not in text
        assert "workspace" not in text


def test_publish_merge_appends_and_updates_models(tmp_path: Path) -> None:
    runs = _recorded_runs(tmp_path)
    out = tmp_path / "results" / "v1"

    first = publish_results(
        runs,
        labels=["alpha-model"],
        seeds=["AAAAAA"],
        out=out,
        batch_id="batch-a",
        source_commit="one",
    )
    assert first["published_models"] == ["alpha-model"]

    second = publish_results(
        runs,
        labels=["beta-model"],
        out=out,
        batch_id="batch-b",
        source_commit="two",
        merge=True,
    )
    assert second["published_models"] == ["beta-model"]
    assert set(_models(out)) == {"alpha-model", "beta-model"}

    make_run(
        runs,
        ALPHA_NEW,
        seed="DDDDDD",
        won=True,
        max_ante=8,
    )
    third = publish_results(
        runs,
        labels=["alpha-model"],
        seeds=["DDDDDD"],
        out=out,
        batch_id="batch-c",
        source_commit="three",
        merge=True,
    )
    assert third["published_models"] == ["alpha-model"]

    manifest = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
    assert [batch["id"] for batch in manifest["batches"]] == [
        "batch-a",
        "batch-b",
        "batch-c",
    ]
    assert manifest["seeds"] == ["AAAAAA", "BBBBBB", "DDDDDD"]

    alpha = _models(out)["alpha-model"]
    assert alpha["runs_total"] == 1
    assert alpha["runs_scored"] == 1
    assert [run["run_id"] for run in alpha["runs"]] == [ALPHA_NEW]
    assert not (out / "runs" / f"{ALPHA_WIN}.json").exists()
    assert (out / "runs" / f"{BETA_LOSS}.json").exists()
    assert VALIDATOR.validate(out, require_data=True) == []


def test_publish_without_merge_replaces_the_bundle(tmp_path: Path) -> None:
    runs = _recorded_runs(tmp_path)
    out = tmp_path / "results" / "v1"
    publish_results(
        runs, labels=["alpha-model"], out=out, batch_id="batch-a", source_commit="one"
    )

    publish_results(
        runs,
        labels=["beta-model"],
        out=out,
        batch_id="batch-b",
        source_commit="two",
    )

    assert set(_models(out)) == {"beta-model"}
    assert not (out / "runs" / f"{ALPHA_WIN}.json").exists()
    manifest = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
    assert [batch["id"] for batch in manifest["batches"]] == ["batch-b"]


def test_publish_refuses_a_model_with_no_replay_verified_runs(tmp_path: Path) -> None:
    runs = tmp_path / "runs"
    make_run(runs, ALPHA_SKIPPED, seed="CCCCCC", enriched=False)

    with pytest.raises(ValueError, match="no replay-verified runs"):
        publish_results(runs, out=tmp_path / "out", batch_id="batch-x")


def test_model_catalog_and_metadata_overrides() -> None:
    deepseek = resolve_model_meta("deepseek-flash")
    assert deepseek == {
        "key": "deepseek-flash",
        "name": "DeepSeek V4.1 Flash",
        "provider": "deepseek",
        "model_id": "group/deepseek-flash",
    }
    override = resolve_model_meta(
        "custom",
        {"custom": {"name": "Custom", "provider": "acme", "model_id": "c-1"}},
    )
    assert override == {
        "key": "custom",
        "name": "Custom",
        "provider": "acme",
        "model_id": "c-1",
    }


def test_reasoning_tokens_are_read_from_the_session_database(tmp_path: Path) -> None:
    run = make_run(
        tmp_path / "runs",
        "20261210-000200Z-alpha-model-EEEEEE",
        seed="EEEEEE",
        agent_sqlite=321,
    )
    usage = extract_usage(run)
    assert usage["reasoning"] == 321
    assert usage["input"] == 1000
    assert usage["output"] == 200
    assert usage["cache_read"] == 50
    assert usage["total"] == 1250

    wrong_schema = make_run(
        tmp_path / "runs",
        "20261210-000201Z-alpha-model-FFFFFF",
        seed="FFFFFF",
    )
    connection = sqlite3.connect(wrong_schema / "agent-sessions.sqlite")
    connection.execute("create table unrelated (value text)")
    connection.execute("insert into unrelated values ('nothing')")
    connection.commit()
    connection.close()
    assert extract_usage(wrong_schema)["reasoning"] == 0

    corrupt = make_run(
        tmp_path / "runs",
        "20261210-000202Z-alpha-model-111111",
        seed="111111",
    )
    (corrupt / "agent-sessions.sqlite").write_text("not a database", encoding="utf-8")
    assert extract_usage(corrupt)["reasoning"] == 0


def test_the_airlock_rejects_forbidden_keys_and_strings() -> None:
    with pytest.raises(ValueError, match="forbidden key"):
        assert_public({"raw_events": []}, "test")
    with pytest.raises(ValueError, match="forbidden string"):
        assert_public({"url": "https://magpie-gateway.invalid/v1"}, "test")
    with pytest.raises(ValueError, match="forbidden string"):
        assert_public({"token": "sk-abc"}, "test")
    with pytest.raises(ValueError, match="forbidden string"):
        assert_public({"token": "API_KEY"}, "test")


def test_validator_rejects_a_tampered_score_and_private_keys(tmp_path: Path) -> None:
    out = tmp_path / "results" / "v1"
    _publish(out)
    assert VALIDATOR.validate(out, require_data=True) == []

    run_path = out / "runs" / f"{ALPHA_WIN}.json"
    original = run_path.read_text(encoding="utf-8")
    run = json.loads(original)
    run["raw_events"] = []
    run_path.write_text(json.dumps(run), encoding="utf-8")
    errors = VALIDATOR.validate(out, require_data=True)
    assert any("forbidden key" in error for error in errors)

    run_path.write_text(original, encoding="utf-8")
    leaderboard_path = out / "leaderboard.json"
    leaderboard = json.loads(leaderboard_path.read_text(encoding="utf-8"))
    leaderboard["models"][0]["score"] = leaderboard["models"][0]["score"] + 5
    leaderboard_path.write_text(json.dumps(leaderboard), encoding="utf-8")
    errors = VALIDATOR.validate(out, require_data=True)
    assert any("does not match" in error for error in errors)


def test_validator_rejects_forbidden_strings_orphans_and_oversized_runs(
    tmp_path: Path,
) -> None:
    out = tmp_path / "results" / "v1"
    _publish(out)
    model_path = out / "models" / "alpha-model.json"
    original = model_path.read_text(encoding="utf-8")
    model = json.loads(original)
    model["name"] = "leaked magpie-gateway"
    model_path.write_text(json.dumps(model), encoding="utf-8")
    errors = VALIDATOR.validate(out, require_data=True)
    assert any("forbidden string" in error for error in errors)
    model_path.write_text(original, encoding="utf-8")

    (out / "runs" / "orphan.json").write_text("{}", encoding="utf-8")
    errors = VALIDATOR.validate(out, require_data=True)
    assert any("orphan run record" in error for error in errors)
    (out / "runs" / "orphan.json").unlink()

    (out / "runs" / "leak.sqlite").write_text("blob", encoding="utf-8")
    errors = VALIDATOR.validate(out, require_data=True)
    assert any("forbidden database file" in error for error in errors)
    (out / "runs" / "leak.sqlite").unlink()

    run_path = out / "runs" / f"{ALPHA_WIN}.json"
    text = run_path.read_text(encoding="utf-8")
    run_path.write_text(text + " " * MAX_RUN_BYTES, encoding="utf-8")
    errors = VALIDATOR.validate(out, require_data=True)
    assert any("limit" in error for error in errors)


def test_validator_reports_malformed_records_without_crashing(tmp_path: Path) -> None:
    out = tmp_path / "results" / "v1"
    _publish(out)
    model_path = out / "models" / "alpha-model.json"
    model = json.loads(model_path.read_text(encoding="utf-8"))
    model["runs"][0]["score"] = None
    model_path.write_text(json.dumps(model), encoding="utf-8")

    errors = VALIDATOR.validate(out, require_data=True)

    assert errors
    assert any("score" in error for error in errors)


def test_validator_handles_a_missing_manifest_and_empty_bundles(tmp_path: Path) -> None:
    missing = tmp_path / "missing"
    assert VALIDATOR.validate(missing, require_data=False) == []
    assert VALIDATOR.validate(missing, require_data=True) != []

    empty = tmp_path / "empty"
    empty.mkdir()
    manifest = {
        "schema_version": "balatro-bench/results/v1",
        "standard": "v1",
        "generated_at": "2026-12-11T00:00:00Z",
        "source_commit": "deadbeef",
        "seeds": [],
        "deck": "b_red",
        "stake": 1,
        "client": "pi",
        "groups": group_definitions(),
        "axes": axis_definitions(),
        "batches": [],
    }
    leaderboard = {
        "schema_version": "balatro-bench/leaderboard/v1",
        "standard": "v1",
        "generated_at": "2026-12-11T00:00:00Z",
        "models": [],
    }
    (empty / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    (empty / "leaderboard.json").write_text(json.dumps(leaderboard), encoding="utf-8")

    assert VALIDATOR.validate(empty, allow_empty=True, require_data=True) == []
    assert any(
        "no models" in error
        for error in VALIDATOR.validate(empty, allow_empty=False, require_data=True)
    )


def test_publish_cli_writes_a_valid_bundle(tmp_path: Path) -> None:
    runs = _recorded_runs(tmp_path)
    out = tmp_path / "results" / "v1"
    completed = subprocess.run(
        [
            sys.executable,
            str(ROOT / "tools" / "publish_results.py"),
            "--runs-dir",
            str(runs),
            "--labels",
            "alpha-model",
            "--batch-id",
            "cli-batch",
            "--out",
            str(out),
        ],
        capture_output=True,
        text=True,
        check=False,
    )

    assert completed.returncode == 0, completed.stderr
    assert "alpha-model" in completed.stdout
    assert VALIDATOR.validate(out, require_data=True) == []
