from __future__ import annotations

import asyncio
import importlib.util
import json
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest
from mcp import Client

from balatro_bench.publish import (
    MAX_RUN_BYTES,
    _fit_run_record,
    assert_public,
    discover_runs,
    extract_usage,
    learning_diagnostic,
    publish_results,
    resolve_model_meta,
)
from balatro_bench.replay import replay_run
from balatro_bench.scoring import axis_definitions, evaluate_run, group_definitions
from balatro_bench.server import BenchServer, Config
from tests.e2e_bot import drive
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
        compose_text="agent-1 | BEGIN PRIVATE KEY sk-wouldleak API_KEY",
        final_text="done BEGIN PRIVATE KEY sk-wouldleak",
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


def _enrich_run(run: Path) -> None:
    """Attach replay-frame state to one synthetic run without changing its score."""
    path = run / "events.enriched.jsonl"
    events = [
        json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()
    ]
    play = next(event for event in events if event["name"] == "balatro_play_hand")
    play["state"]["chips"] = 450
    play["state"]["last_score"] = {
        "chips": 50,
        "mult": 3,
        "total": play["state"]["last_score"]["total"],
        "hand_type": "Flush",
    }
    play["replay"].update(
        {
            "blind": {"key": "bl_hook", "name": "The Hook", "chips": 300},
            "last_score": {"chips": 80, "mult": 5.0},
            "hand": [
                {
                    "id": 987654321012345,
                    "rank": "Ace",
                    "suit": "Spades",
                    "key": "m_glass",
                    "edition": "foil",
                    "seal": "red",
                    "debuff": True,
                },
                {"id": 1, "rank": "T", "suit": "Hearts", "key": "c_base"},
                {
                    "id": 2,
                    "rank": "King",
                    "suit": "Diamonds",
                    "key": "c_base",
                    "face_down": True,
                },
                {"id": 3, "rank": None, "suit": "Clubs", "key": "c_base"},
                {"id": 4, "rank": "Jack", "suit": "hearts", "key": None},
            ],
            "jokers": [
                {"key": "j_hanging_chad", "name": "Hanging Chad"},
                {"key": "j_abstract", "name": "Abstract Joker", "edition": "negative"},
            ],
            "consumables": [{"key": "c_hermit", "name": "The Hermit"}],
            "tags": [{"key": "tag_d_six", "name": "D6"}, "tag_handy"],
            "pre": {"played_labels": ["A♠", "", 7, "K♥"]},
        }
    )
    cash_out = next(event for event in events if event["name"] == "balatro_cash_out")
    cash_out["replay"]["shop"] = {
        "jokers": [
            {"key": "j_blueprint", "name": "Blueprint", "cost": 10, "edition": "foil"},
            {"key": "c_hermit", "name": "The Hermit", "cost": 3},
        ],
        "boosters": [{"key": "p_buffoon_normal_1", "name": "Buffoon Pack", "cost": 4}],
        "vouchers": [{"key": "v_overstock", "name": "Overstock", "cost": 10}],
    }
    path.write_text(
        "".join(json.dumps(event) + "\n" for event in events), encoding="utf-8"
    )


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


def test_agent_exit_with_zero_moves_publishes_as_a_loss(tmp_path: Path) -> None:
    runs = tmp_path / "runs"
    run = make_run(runs, ALPHA_WIN, seed="AAAAAA", max_ante=1, enriched=False)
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
            "replay": {"ante": 1, "phase": "blind_select", "dollars": 4},
            "run": {"seed": "AAAAAA", "deck": "b_red", "stake": 1},
        },
        {
            "seq": 2,
            "kind": "lifecycle",
            "name": "result",
            "ok": True,
            "state": {"ante": 1, "steps": 0, "state_hash": "initial-hash"},
            "replay": {"ante": 1, "phase": "blind_select", "dollars": 4},
            "result": result,
        },
    ]
    (run / "events.jsonl").write_text(
        "".join(json.dumps(event) + "\n" for event in events), encoding="utf-8"
    )

    out = tmp_path / "results" / "v1"
    publish_results(
        runs,
        labels=["alpha-model"],
        out=out,
        batch_id="agent-exit",
        source_commit="deadbeef",
    )

    record = json.loads((out / "runs" / f"{ALPHA_WIN}.json").read_text(encoding="utf-8"))
    assert record["scored"] is True
    assert record["outcome"]["ending"] == "agent_exit"
    assert record["outcome"]["depth"] == 1
    assert record["timeline"] == []
    assert record["final_board"]["dollars"] == 4


def test_enriched_timeline_carries_compact_frame_state(tmp_path: Path) -> None:
    runs = tmp_path / "runs"
    run = make_run(runs, ALPHA_WIN, seed="AAAAAA", won=True, max_ante=3)
    _enrich_run(run)
    out = tmp_path / "results" / "v1"

    publish_results(
        runs,
        labels=["alpha-model"],
        out=out,
        batch_id="enriched",
        source_commit="deadbeef",
    )

    path = out / "runs" / f"{ALPHA_WIN}.json"
    record = json.loads(path.read_text(encoding="utf-8"))
    play = next(frame for frame in record["timeline"] if "hand" in frame)
    assert play["blind_key"] == "bl_hook"
    assert play["blind_name"] == "The Hook"
    assert play["blind_target"] == 300
    assert play["round_chips"] == 450
    assert play["score_chips"] == 80
    assert play["score_mult"] == 5.0
    assert play["played"] == ["A♠", "K♥"]
    assert play["hand"] == [
        {"r": "A", "s": "S", "e": "m_glass", "ed": "foil", "sl": "red", "d": True},
        {"r": "10", "s": "H"},
        {"r": "?", "s": "D", "f": True},
        {"r": "?", "s": "C"},
        {"r": "J", "s": "H"},
    ]
    assert play["jokers"] == [
        {"k": "j_hanging_chad", "n": "Hanging Chad"},
        {"k": "j_abstract", "n": "Abstract Joker", "ed": "negative"},
    ]
    assert play["consumables"] == [{"k": "c_hermit", "n": "The Hermit"}]
    assert play["tags"] == ["D6", "tag_handy"]
    assert "shop" not in play

    shop = next(frame for frame in record["timeline"] if "shop" in frame)
    assert shop["phase"] == "shop"
    assert shop["shop"] == {
        "cards": [
            {"k": "j_blueprint", "n": "Blueprint", "cost": 10, "ed": "foil"},
            {"k": "c_hermit", "n": "The Hermit", "cost": 3},
        ],
        "boosters": [
            {"k": "p_buffoon_normal_1", "n": "Buffoon Pack", "cost": 4}
        ],
        "vouchers": [{"k": "v_overstock", "n": "Overstock", "cost": 10}],
    }

    blind = next(
        frame
        for frame in record["timeline"]
        if frame["name"] == "balatro_select_blind"
    )
    assert blind["blind_key"] == "bl_small"
    assert blind["blind_target"] == 300
    assert blind["round_chips"] == 0
    assert "blind_name" not in blind
    assert "hand" not in blind

    optional_keys = {
        "blind_key",
        "blind_name",
        "blind_target",
        "round_chips",
        "score_chips",
        "score_mult",
        "played",
        "hand",
        "jokers",
        "consumables",
        "shop",
        "tags",
    }
    for frame in record["timeline"]:
        for key in optional_keys & set(frame):
            assert frame[key] not in (None, [], {})
    assert "987654321012345" not in path.read_text(encoding="utf-8")
    assert VALIDATOR.validate(out, require_data=True) == []


def test_fit_run_record_sheds_optional_fields_before_timeline() -> None:
    def frame(seq: int, **optional: object) -> dict:
        return {
            "seq": seq,
            "name": "balatro_play_hand",
            "ok": True,
            "ante": 1,
            "round": 1,
            "phase": "selecting_hand",
            "dollars": 1,
            "score_total": 1,
            "hand_type": "Flush",
            **optional,
        }

    def record(**sizes: int) -> dict:
        timeline = []
        for seq in range(80):
            optional = {}
            if sizes.get("shop"):
                optional["shop"] = {
                    "cards": [{"k": "j_x", "n": "x" * sizes["shop"]}]
                }
            if sizes.get("hand"):
                optional["hand"] = [
                    {"r": "A", "s": "S", "e": "x" * sizes["hand"]}
                ]
            if sizes.get("jokers"):
                optional["jokers"] = [{"k": "j_x", "n": "x" * sizes["jokers"]}]
            if sizes.get("consumables"):
                optional["consumables"] = [
                    {"k": "c_x", "n": "x" * sizes["consumables"]}
                ]
            timeline.append(frame(seq, **optional))
        return {"run_id": "fit", "timeline": timeline, "build_changes": []}

    shop_only = json.loads(
        _fit_run_record(record(shop=8000, hand=10, jokers=10))
    )
    assert len(shop_only["timeline"]) == 80
    assert all("shop" not in event for event in shop_only["timeline"])
    assert all("hand" in event and "jokers" in event for event in shop_only["timeline"])

    with_hand = json.loads(
        _fit_run_record(record(shop=1000, hand=8000, jokers=10))
    )
    assert len(with_hand["timeline"]) == 80
    assert all("shop" not in event and "hand" not in event for event in with_hand["timeline"])
    assert all("jokers" in event for event in with_hand["timeline"])

    with_jokers = json.loads(
        _fit_run_record(record(shop=1000, hand=8000, jokers=8000, consumables=8000))
    )
    assert len(with_jokers["timeline"]) == 80
    assert all(
        not {"shop", "hand", "jokers", "consumables"} & set(event)
        for event in with_jokers["timeline"]
    )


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
    assert len(alpha_model["axes_mean"]) == 9
    assert len(alpha_model["radar"]) == 6
    assert alpha_model["skipped"] == [ALPHA_SKIPPED]
    assert [run["run_id"] for run in alpha_model["runs"]] == [
        ALPHA_WIN,
        ALPHA_SKIPPED,
    ]
    assert [run["scored"] for run in alpha_model["runs"]] == [True, False]
    learning = alpha_model["learning"]
    assert learning["scored_count"] == 1
    assert learning["early_mean"] == learning["late_mean"]
    assert learning["delta"] == 0.0
    assert [run["run_id"] for run in learning["run_scores"]] == [ALPHA_WIN]
    assert learning["run_scores"][0]["max_ante"] == 8
    assert learning["run_scores"][0]["won"] is True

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


def test_learning_diagnostic_orders_runs_and_splits_the_halves() -> None:
    runs = [
        {"run_id": "20261210-000205Z-alpha-model-EEEEEE", "seed": "E", "score": 90.0, "max_ante": 8, "won": True},
        {"run_id": "20261210-000201Z-alpha-model-AAAAAA", "seed": "A", "score": 40.0, "max_ante": 1, "won": False},
        {"run_id": "20261210-000203Z-alpha-model-CCCCCC", "seed": "C", "score": 60.0, "max_ante": 3, "won": False},
        {"run_id": "20261210-000202Z-alpha-model-BBBBBB", "seed": "B", "score": 50.0, "max_ante": 2, "won": False},
        {"run_id": "20261210-000204Z-alpha-model-DDDDDD", "seed": "D", "score": 70.0, "max_ante": 4, "won": False},
    ]

    learning = learning_diagnostic(runs)

    assert learning["scored_count"] == 5
    assert [run["run_id"] for run in learning["run_scores"]] == sorted(
        run["run_id"] for run in runs
    )
    assert learning["early_mean"] == 45.0
    assert learning["late_mean"] == pytest.approx(73.3)
    assert learning["delta"] == pytest.approx(28.3)

    single = learning_diagnostic([runs[0]])
    assert single["scored_count"] == 1
    assert single["early_mean"] == single["late_mean"] == 90.0
    assert single["delta"] == 0.0

    empty = learning_diagnostic([])
    assert empty == {
        "scored_count": 0,
        "early_mean": 0.0,
        "late_mean": 0.0,
        "delta": 0.0,
        "run_scores": [],
    }

    declining = learning_diagnostic(
        [
            {"run_id": "20261210-000201Z-alpha-model-AAAAAA", "seed": "A", "score": 90.0, "max_ante": 8, "won": True},
            {"run_id": "20261210-000202Z-alpha-model-BBBBBB", "seed": "B", "score": 80.0, "max_ante": 7, "won": False},
            {"run_id": "20261210-000203Z-alpha-model-CCCCCC", "seed": "C", "score": 40.0, "max_ante": 3, "won": False},
            {"run_id": "20261210-000204Z-alpha-model-DDDDDD", "seed": "D", "score": 30.0, "max_ante": 2, "won": False},
            {"run_id": "20261210-000205Z-alpha-model-EEEEEE", "seed": "E", "score": 20.0, "max_ante": 1, "won": False},
        ]
    )
    assert declining["delta"] == -55.0


def test_publish_reports_learning_for_scored_runs_only(tmp_path: Path) -> None:
    runs = tmp_path / "runs"
    run_ids = [
        "20261210-000200Z-alpha-model-AAAAAA",
        "20261210-000201Z-alpha-model-BBBBBB",
        "20261210-000202Z-alpha-model-CCCCCC",
        "20261210-000203Z-alpha-model-DDDDDD",
    ]
    make_run(runs, run_ids[0], seed="AAAAAA", enriched=False, max_ante=1)
    make_run(runs, run_ids[1], seed="BBBBBB", max_ante=1)
    make_run(runs, run_ids[2], seed="CCCCCC", max_ante=3)
    make_run(runs, run_ids[3], seed="DDDDDD", won=True, max_ante=8)

    out = tmp_path / "results" / "v1"
    publish_results(
        runs,
        labels=["alpha-model"],
        out=out,
        batch_id="learning-batch",
        source_commit="deadbeef",
    )

    model = _models(out)["alpha-model"]
    scored = sorted(
        (run for run in model["runs"] if run["scored"]), key=lambda run: run["run_id"]
    )
    scores = [float(run["score"]) for run in scored]
    mid = len(scores) // 2
    learning = model["learning"]

    assert learning["scored_count"] == 3
    assert [run["run_id"] for run in learning["run_scores"]] == [
        run["run_id"] for run in scored
    ]
    assert run_ids[0] not in [run["run_id"] for run in learning["run_scores"]]
    assert learning["early_mean"] == round(sum(scores[:mid]) / mid, 1)
    assert learning["late_mean"] == round(sum(scores[mid:]) / (len(scores) - mid), 1)
    assert learning["delta"] == round(learning["late_mean"] - learning["early_mean"], 1)
    assert VALIDATOR.validate(out, require_data=True) == []


def test_the_published_bundle_never_carries_private_run_data(tmp_path: Path) -> None:
    out = tmp_path / "results" / "v1"
    _publish(out)

    for path in out.rglob("*.json"):
        text = path.read_text(encoding="utf-8")
        assert "raw_events" not in text
        assert "compose_log" not in text
        assert "PRIVATE KEY" not in text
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
        "name": "DeepSeek V4.1 Flash 1017",
        "provider": "DeepSeek",
        "model_id": "deepseek/deepseek-v4.1-flash-1017",
    }
    aliased = resolve_model_meta(
        "s5-muse-ember",
        {"s5-muse-ember": {"key": "muse-ember"}},
    )
    assert aliased == {
        "key": "muse-ember",
        "name": "Muse Ember 1.1",
        "provider": "Meta",
        "model_id": "meta/muse-ember-1.1",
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


def test_usage_computes_canonical_total_with_cache_write(tmp_path: Path) -> None:
    run = tmp_path / "20261212-000000Z-s5-muse-ember-AAAAAA"
    run.mkdir()
    (run / "transcript.json").write_text(
        json.dumps(
            {
                "usage": {
                    "input": 1000,
                    "output": 400,
                    "cacheRead": 5000,
                    "cacheWrite": 300,
                    "reasoning": 250,
                    "totalTokens": 999999,
                }
            }
        ),
        encoding="utf-8",
    )
    usage = extract_usage(run)
    assert usage == {
        "input": 1000,
        "output": 400,
        "cache_read": 5000,
        "cache_write": 300,
        "reasoning": 250,
        "total": 6700,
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
        assert_public({"pem": "BEGIN PRIVATE KEY"}, "test")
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
    original_leaderboard = leaderboard_path.read_text(encoding="utf-8")
    leaderboard = json.loads(original_leaderboard)
    leaderboard["models"][0]["score"] = leaderboard["models"][0]["score"] + 5
    leaderboard_path.write_text(json.dumps(leaderboard), encoding="utf-8")
    errors = VALIDATOR.validate(out, require_data=True)
    assert any("does not match" in error for error in errors)

    leaderboard_path.write_text(original_leaderboard, encoding="utf-8")
    model_path = out / "models" / "alpha-model.json"
    original_model = model_path.read_text(encoding="utf-8")
    model = json.loads(original_model)
    model["learning"]["delta"] = 99.0
    model_path.write_text(json.dumps(model), encoding="utf-8")
    errors = VALIDATOR.validate(out, require_data=True)
    assert any("learning.delta" in error for error in errors)

    model = json.loads(original_model)
    del model["learning"]
    model_path.write_text(json.dumps(model), encoding="utf-8")
    errors = VALIDATOR.validate(out, require_data=True)
    assert any("needs a learning block" in error for error in errors)
    model_path.write_text(original_model, encoding="utf-8")


def test_validator_rejects_malformed_optional_timeline_fields(tmp_path: Path) -> None:
    runs = _recorded_runs(tmp_path)
    _enrich_run(runs / ALPHA_WIN)
    out = tmp_path / "results" / "v1"
    _publish(out, runs=runs)
    assert VALIDATOR.validate(out, require_data=True) == []

    path = out / "runs" / f"{ALPHA_WIN}.json"
    original = path.read_text(encoding="utf-8")
    cases = [
        (
            "hand",
            lambda frame: frame.__setitem__("bonus", 1),
            "keys are incomplete or unknown",
        ),
        (
            "blind_target",
            lambda frame: frame.__setitem__("blind_target", "300"),
            ".blind_target must be an integer",
        ),
        (
            "score_mult",
            lambda frame: frame.__setitem__("score_mult", "5"),
            ".score_mult must be a number",
        ),
        (
            "hand",
            lambda frame: frame["hand"][0].__setitem__("r", "ZZ"),
            ".hand[0].r is invalid",
        ),
        (
            "hand",
            lambda frame: frame["hand"][0].__setitem__("id", 1),
            ".hand[0] has wrong keys",
        ),
        (
            "hand",
            lambda frame: frame["hand"][0].__setitem__("e", "c_base"),
            ".hand[0].e must not be c_base",
        ),
        (
            "jokers",
            lambda frame: frame["jokers"][0].pop("n"),
            ".jokers[0] must carry k and n",
        ),
        (
            "shop",
            lambda frame: frame["shop"].__setitem__("cards", []),
            ".shop.cards must be a non-empty list",
        ),
        (
            "hand",
            lambda frame: frame.__setitem__(
                "shop", {"cards": [{"k": "j_x", "n": "Joker"}]}
            ),
            "shop is only valid in the shop phase",
        ),
        (
            "played",
            lambda frame: frame["played"].append(""),
            ".played must be a non-empty list",
        ),
        (
            "tags",
            lambda frame: frame.__setitem__("tags", [1]),
            ".tags must be a non-empty list",
        ),
    ]
    for target, mutate, expected in cases:
        run = json.loads(original)
        frame = next(event for event in run["timeline"] if target in event)
        mutate(frame)
        path.write_text(json.dumps(run), encoding="utf-8")
        errors = VALIDATOR.validate(out, require_data=True)
        assert any(expected in error for error in errors), (target, errors)
    path.write_text(original, encoding="utf-8")
    assert VALIDATOR.validate(out, require_data=True) == []


def test_validator_rejects_forbidden_strings_orphans_and_oversized_runs(
    tmp_path: Path,
) -> None:
    out = tmp_path / "results" / "v1"
    _publish(out)
    model_path = out / "models" / "alpha-model.json"
    original = model_path.read_text(encoding="utf-8")
    model = json.loads(original)
    model["name"] = "leaked PRIVATE KEY"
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


def test_live_capture_scores_and_publishes_without_replay(
    tmp_path: Path,
) -> None:
    runs = tmp_path / "runs"
    run_id = "20261212-000000Z-live-capture-BENCHMRK"
    run_dir = runs / run_id
    server = BenchServer(
        Config(
            seed="BENCHMRK",
            run_dir=run_dir / "workspace",
            result_path=run_dir / "server-result.json",
            events_path=run_dir / "events.jsonl",
        ),
        wiki=None,
    )

    async def play():
        async with Client(server.mcp) as client:
            return await drive(client)

    report = asyncio.run(play())
    assert report.final_phase in ("game_over", "won")
    assert report.errors == []

    (run_dir / "transcript.json").write_text(
        json.dumps(
            {
                "schema": "balatro-bench/transcript/1",
                "client": "scripted",
                "prompt": "play the night",
                "final_text": "done",
                "error": None,
                "tool_calls": [],
                "raw_events": [],
                "usage": {
                    "input": 1000,
                    "output": 200,
                    "cacheRead": 50,
                    "cacheWrite": 0,
                },
            }
        )
        + "\n",
        encoding="utf-8",
    )

    # Scoring works from these three files alone.
    assert sorted(path.name for path in run_dir.iterdir() if path.is_file()) == [
        "events.jsonl",
        "server-result.json",
        "transcript.json",
    ]
    assert not (run_dir / "events.enriched.jsonl").exists()

    events = [
        json.loads(line)
        for line in (run_dir / "events.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    names = {
        event["name"]
        for event in events
        if event["kind"] == "tool" and event["ok"]
    }
    assert {
        "balatro_play_hand",
        "balatro_discard_hand",
        "balatro_buy_card",
        "balatro_cash_out",
    } <= names
    assert all(
        event["replay"]["pre"]["played_labels"]
        for event in events
        if event["name"] == "balatro_discard_hand"
    )

    evaluated = evaluate_run(run_dir)
    assert evaluated is not None
    assert evaluated["best_hand"] > 0
    assert evaluated["depth"] >= 1

    out = tmp_path / "results" / "v1"
    summary = publish_results(
        runs, out=out, batch_id="live-capture", source_commit="deadbeef"
    )
    assert summary["runs_scored"] == 1
    assert summary["skipped"] == []

    record = json.loads(
        (out / "runs" / f"{run_id}.json").read_text(encoding="utf-8")
    )
    timeline = record["timeline"]
    assert any(frame.get("hand") for frame in timeline)
    assert any(frame.get("played") for frame in timeline)
    assert any(frame.get("jokers") for frame in timeline)
    assert any(frame.get("shop") for frame in timeline)
    assert record["final_board"]["jokers"]
    assert record["final_board"]["hand_levels"]
    assert VALIDATOR.validate(out, require_data=True) == []

    # Replay is a no-op for a live-captured run.
    replay_report = replay_run(run_dir)
    assert replay_report["source"] == "live-capture"
    assert replay_report["mismatches"] == []
    assert replay_report["steps"] == len(timeline)
    assert not (run_dir / "events.enriched.jsonl").exists()
