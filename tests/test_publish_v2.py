from __future__ import annotations

import json
import shutil
import subprocess
import sys
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Callable

import pytest

from balatro_bench.publish import (
    MAX_RUN_BYTES,
    _fit_run_record,
    _v2_learning_diagnostic,
    load_panel,
    publish_results,
    resolve_public_model_meta,
)
from balatro_bench.scoring_v2 import run_score, summarize
from tests.wrap_up_fixtures import install_run, wrap_up_case

ROOT = Path(__file__).resolve().parents[1]
BATCH_ID = "v2-2026-12-12"
CUSTOM_KEY = "acme-custom"
MODEL_META = {
    CUSTOM_KEY: {
        "name": "Acme Custom",
        "provider": "Acme",
        "model_id": "acme/custom-1",
    }
}
SEQUENCES = [[f"Q{sequence}{game:02d}AB" for game in range(20)] for sequence in range(5)]
SEEDS = [seed for sequence in SEQUENCES for seed in sequence]
PRIVATE = {
    "model": "private-invocation-model",
    "model_id": "private/gateway-model",
    "provider": "Private Gateway",
    "runtime_id": "private-runtime-id",
}


def _write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding="utf-8")


def _write_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")


def _read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _read_events(run: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in (run / "events.jsonl").read_text().splitlines()]


def _write_events(run: Path, events: list[dict[str, Any]]) -> None:
    _write_jsonl(run / "events.jsonl", events)


def _half_up(value: float, places: int = 1) -> float:
    quantum = Decimal(1).scaleb(-places)
    return float(Decimal(str(value)).quantize(quantum, rounding=ROUND_HALF_UP))


def _panel_data() -> dict[str, Any]:
    return {
        "batch_id": BATCH_ID,
        "sequences": [list(sequence) for sequence in SEQUENCES],
        "models": [CUSTOM_KEY],
        "pi_version": "1.10.0",
        "thinking": "max",
        "max_steps": None,
    }


def _result(
    run_id: str,
    seed: str,
    *,
    won: bool,
    max_ante: int,
    ended: str,
    steps: int,
    state_hash: str,
) -> dict[str, Any]:
    zero_moves = steps == 0
    return {
        "schema": "balatro-bench/result/1",
        "seed": seed,
        "deck": "b_red",
        "stake": 1,
        "ended": ended,
        "won": won,
        "phase": ended,
        "max_ante": max_ante,
        "rounds_played": 0 if zero_moves else 3 * max_ante,
        "best_hand": 0 if zero_moves else 100 * max_ante,
        "best_hand_name": None if zero_moves else "Flush",
        "hands_played": 0 if zero_moves else 2,
        "dollars": 4,
        "blinds_seen": [] if zero_moves else ["bl_small"],
        "steps": steps,
        "tool_calls": 0 if zero_moves else 1,
        "invalid_tool_calls": 0,
        "state_hash": state_hash,
        "run_id": run_id,
    }


def _write_live_run(
    runs_dir: Path,
    *,
    run_id: str,
    seed: str,
    won: bool,
    max_ante: int,
    ended: str,
    zero_moves: bool,
) -> Path:
    run = runs_dir / run_id
    run.mkdir(parents=True)
    state_hash = f"hash-{run_id}"
    start_state = {
        "phase": "blind_select",
        "ante": 0,
        "round": 1,
        "dollars": 4,
        "chips": 0,
        "hands_played": 0,
        "unused_discards": 0,
        "blind": None,
        "blind_target": None,
        "won": False,
        "steps": 0,
        "state_hash": state_hash,
        "last_score": None,
    }
    run_meta = {"seed": seed, "deck": "b_red", "stake": 1, "token": "RUN"}
    start_replay = {
        "phase": "blind_select",
        "ante": 0,
        "round": 1,
        "dollars": 4,
        "hand": [],
        "jokers": [],
        "consumables": [],
        "hand_levels": {},
        "vouchers": [],
        "shop": None,
        "tags": None,
        "last_score": None,
        "blind": {"key": None, "name": None, "chips": None},
    }
    events = [
        {
            "seq": 1,
            "ts": "2026-12-12T00:00:00Z",
            "kind": "lifecycle",
            "name": "start",
            "arguments": {},
            "ok": True,
            "error": None,
            "duration_ms": 0.0,
            "run": run_meta,
            "state": start_state,
            "replay": start_replay,
        }
    ]
    if not zero_moves:
        events.append(
            {
                "seq": 2,
                "ts": "2026-12-12T00:00:01Z",
                "kind": "tool",
                "name": "balatro_select_blind",
                "arguments": {},
                "ok": True,
                "error": None,
                "duration_ms": 1.0,
                "state": {
                    **start_state,
                    "ante": max_ante,
                    "phase": "blind_select",
                    "steps": 1,
                },
                "replay": {
                    "phase": "blind_select",
                    "ante": max_ante,
                    "round": 1,
                    "dollars": 4,
                    "hand": [],
                    "jokers": [],
                    "consumables": [],
                    "hand_levels": {"Flush": 1},
                    "vouchers": [],
                    "shop": None,
                    "tags": None,
                    "blind": {
                        "key": "bl_final_heart" if max_ante == 8 else "bl_hook",
                        "name": "The Heart" if max_ante == 8 else "The Hook",
                        "chips": 300,
                    },
                    "last_score": None,
                },
            }
        )
    result = _result(
        run_id,
        seed,
        won=won,
        max_ante=max_ante,
        ended=ended,
        steps=0 if zero_moves else 1,
        state_hash=state_hash,
    )
    final = events[-1]
    if won or ended == "game_over":
        result["phase"] = "round_eval" if won else "game_over"
        final["state"].update(phase=result["phase"], won=won)
        final["replay"]["phase"] = result["phase"]
    events.append(
        {
            "seq": len(events) + 1,
            "ts": "2026-12-12T00:00:02Z",
            "kind": "lifecycle",
            "name": "result",
            "arguments": {},
            "ok": True,
            "error": None,
            "duration_ms": 0.0,
            "state": final["state"],
            "replay": final.get("replay", start_replay),
            "result": result,
            "run": run_meta,
        }
    )
    _write_jsonl(run / "events.jsonl", events)
    _write_json(run / "server-result.json", result)
    _write_json(
        run / "transcript.json",
        {
            "schema": "balatro-bench/transcript/1",
            "client": "pi",
            "final_text": "done",
            "tool_calls": [],
            "error": None,
            "usage": {
                "input": 1000,
                "output": 200,
                "cacheRead": 50,
                "cacheWrite": 0,
            },
            "raw_events": [],
            **PRIVATE,
        },
    )
    return run


@pytest.fixture(scope="module")
def batch(tmp_path_factory: pytest.TempPathFactory) -> SimpleNamespace:
    root = tmp_path_factory.mktemp("v2-live")
    runs = root / "runs"
    panel_dir = runs / BATCH_ID
    panel_dir.mkdir(parents=True)
    run_ids: list[str] = []
    for index, seed in enumerate(SEEDS):
        if index == 0:
            won, max_ante, ended, zero = False, 1, "agent_exit", True
        elif index == 1:
            won, max_ante, ended, zero = True, 9, "won", False
        elif index == 2:
            won, max_ante, ended, zero = False, 8, "game_over", False
        elif index == 3:
            won, max_ante, ended, zero = False, 3, "step_budget", False
        elif index == 4:
            won, max_ante, ended, zero = False, 9, "game_over", False
        else:
            won, max_ante, ended, zero = False, 1 + (index % 7), "game_over", False
        run_id = f"20261212-{index:06d}Z-{BATCH_ID}-{CUSTOM_KEY}-{seed}"
        _write_live_run(
            runs,
            run_id=run_id,
            seed=seed,
            won=won,
            max_ante=max_ante,
            ended=ended,
            zero_moves=zero,
        )
        run_ids.append(run_id)
    _write_json(panel_dir / f"{CUSTOM_KEY}.json", run_ids)
    _write_json(panel_dir / "panel.json", _panel_data())
    # Neither an unselected withdrawn attempt nor a shadow beside panel.json
    # may influence the published runs.
    _write_live_run(
        runs,
        run_id=f"20261212-999999Z-{BATCH_ID}-withdrawn-ZZZZZZ",
        seed="ZZZZZZ",
        won=False,
        max_ante=1,
        ended="game_over",
        zero_moves=True,
    )
    (panel_dir / run_ids[0]).mkdir()
    return SimpleNamespace(
        root=root,
        runs=runs,
        panel_dir=panel_dir,
        panel=panel_dir / "panel.json",
        run_ids=run_ids,
    )


def _out(root: Path, batch_id: str = BATCH_ID) -> Path:
    return root / "results" / "v1" / "batches" / batch_id


def _publish(batch: SimpleNamespace, out: Path, **kwargs: Any) -> dict[str, Any]:
    return publish_results(
        batch.runs,
        panel=batch.panel,
        out=out,
        source_commit=kwargs.pop("source_commit", "deadbeef"),
        model_meta=kwargs.pop("model_meta", MODEL_META),
        **kwargs,
    )


def _clone_batch(batch: SimpleNamespace, tmp_path: Path) -> SimpleNamespace:
    runs = tmp_path / "runs"
    shutil.copytree(batch.runs, runs)
    panel_dir = runs / BATCH_ID
    return SimpleNamespace(
        root=tmp_path,
        runs=runs,
        panel_dir=panel_dir,
        panel=panel_dir / "panel.json",
        run_ids=list(batch.run_ids),
    )


def test_publish_v2_panel_roundtrips_live_lifecycle_runs(
    batch: SimpleNamespace, tmp_path: Path
) -> None:
    out = _out(tmp_path)
    summary = _publish(batch, out)

    assert summary["runs_total"] == 100
    assert summary["published_models"] == [CUSTOM_KEY]
    manifest = _read_json(out / "manifest.json")
    model = _read_json(out / "models" / f"{CUSTOM_KEY}.json")
    records = [_read_json(out / "runs" / f"{run_id}.json") for run_id in batch.run_ids]
    expected = summarize(records)

    assert manifest["standard"] == "v2"
    assert manifest["seeds"] == SEEDS
    assert manifest["sequences"] == SEQUENCES
    assert manifest["source_commit"] == "deadbeef"
    assert manifest["history"] is True
    assert manifest["groups"] == {} and manifest["axes"] == {}
    assert len(manifest["batches"]) == 1
    assert manifest["batches"][0]["runs"] == batch.run_ids
    assert model["key"] == CUSTOM_KEY
    assert model["name"] == "Acme Custom"
    assert model["provider"] == "Acme"
    assert model["model_id"] == "acme/custom-1"
    assert model["score"] == expected["score"]
    assert model["diagnostics"] == expected["diagnostics"]
    assert model["axes_mean"] == {} and model["group_scores"] == {}
    assert [run["seed"] for run in model["runs"]] == SEEDS
    assert [run["seed"] for run in model["learning"]["run_scores"]] == SEEDS
    assert [entry["score"] for entry in model["learning"]["run_scores"]] == [
        record["score"] for record in records
    ]
    unrounded = [
        run_score(record["outcome"]["max_ante"], record["outcome"]["won"])
        for record in records
    ]
    mid = len(unrounded) // 2
    early = sum(unrounded[:mid]) / mid
    late = sum(unrounded[mid:]) / mid
    assert model["learning"]["early_mean"] == _half_up(early)
    assert model["learning"]["late_mean"] == _half_up(late)
    assert model["learning"]["delta"] == _half_up(late - early)
    assert model["mean_ante"] == round(
        sum(
            8
            if record["outcome"]["won"]
            else min(8, record["outcome"]["max_ante"])
            for record in records
        )
        / 100,
        3,
    )
    assert model["max_ante"] == 9
    assert model["diagnostics"]["final_boss_count"] > 0
    assert records[0]["outcome"]["ending"] == "agent_exit"
    assert records[0]["timeline"] == []
    assert records[0]["score"] == 0.0
    assert records[0]["outcome"]["depth"] == 1
    assert records[1]["outcome"]["ending"] == "won"
    assert records[1]["outcome"]["max_ante"] == 9
    assert records[1]["score"] == 100.0
    for record in records:
        assert record["standard"] == "v2"
        assert record["axes"] is None
        assert record["score"] == _half_up(
            run_score(record["outcome"]["max_ante"], record["outcome"]["won"])
        )
        assert run_score(record["outcome"]["max_ante"], record["outcome"]["won"]) >= 0
    assert len(list((out / "runs").glob("*.json"))) == 100
    assert not (out / "runs" / f"20261212-999999Z-{BATCH_ID}-withdrawn-ZZZZZZ.json").exists()
    for path in out.rglob("*.json"):
        text = path.read_text(encoding="utf-8")
        assert "private-invocation-model" not in text
        assert "private/gateway-model" not in text
        assert "private-runtime-id" not in text

    before = (out / "manifest.json").read_text(encoding="utf-8")
    with pytest.raises(ValueError, match="must be empty"):
        _publish(batch, out)
    assert (out / "manifest.json").read_text(encoding="utf-8") == before


def test_publish_v2_keeps_verified_wrap_up_win_and_loss(
    batch: SimpleNamespace, tmp_path: Path
) -> None:
    cloned = _clone_batch(batch, tmp_path)
    cases = (
        (1, "won", True, 9, 100.0),
        (2, "game_over", False, 8, 83.7),
    )
    for index, ended, won, max_ante, _ in cases:
        result, transcript, events = wrap_up_case(
            seed=SEEDS[index],
            ended=ended,
            won=won,
            max_ante=max_ante,
            state_hash=f"wrap-up-{index}",
        )
        install_run(cloned.runs / cloned.run_ids[index], result, transcript, events)

    out = _out(tmp_path)
    summary = _publish(cloned, out)
    assert summary["runs_total"] == 100
    records = {
        run_id: _read_json(out / "runs" / f"{run_id}.json")
        for run_id in cloned.run_ids
    }
    for index, ended, won, max_ante, score in cases:
        record = records[cloned.run_ids[index]]
        assert record["outcome"]["ending"] == ended
        assert record["outcome"]["won"] is won
        assert record["outcome"]["max_ante"] == max_ante
        assert record["score"] == score


@pytest.mark.parametrize("rendering", ["full", "compact"])
def test_publish_v2_rejects_an_unverified_wrap_up(
    batch: SimpleNamespace, tmp_path: Path, rendering: str
) -> None:
    cloned = _clone_batch(batch, tmp_path)
    result, transcript, events = wrap_up_case(
        rendering=rendering,
        seed=SEEDS[2],
        ended="game_over",
        won=False,
        max_ante=8,
        legal=["balatro_play_hand(card_ids)"],
    )
    install_run(cloned.runs / cloned.run_ids[2], result, transcript, events)

    with pytest.raises(ValueError, match="transcript records an agent error"):
        _publish(cloned, _out(tmp_path))
    assert not _out(tmp_path).exists()


def test_publish_v2_settles_a_wrap_up_premature_win_as_a_loss(
    batch: SimpleNamespace, tmp_path: Path
) -> None:
    cloned = _clone_batch(batch, tmp_path)
    result, transcript, events = wrap_up_case(
        seed=SEEDS[2],
        ended="won",
        won=True,
        phase="game_over",
        max_ante=8,
        state_hash="premature-win",
    )
    install_run(cloned.runs / cloned.run_ids[2], result, transcript, events)

    out = _out(tmp_path)
    _publish(cloned, out)
    record = _read_json(out / "runs" / f"{cloned.run_ids[2]}.json")
    assert record["outcome"]["won"] is False
    assert record["outcome"]["ending"] == "game_over"
    assert record["outcome"]["max_ante"] == 8
    assert record["score"] == 83.7


def test_publish_v2_cli_defaults_to_the_exact_batch_output(
    batch: SimpleNamespace, tmp_path: Path
) -> None:
    meta_path = tmp_path / "model-meta.json"
    _write_json(meta_path, MODEL_META)
    completed = subprocess.run(
        [
            sys.executable,
            str(ROOT / "tools" / "publish_results.py"),
            "--panel",
            str(batch.panel),
            "--runs-dir",
            str(batch.runs),
            "--model-meta",
            str(meta_path),
            "--source-commit",
            "deadbeef",
        ],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=False,
    )

    assert completed.returncode == 0, completed.stderr
    out = _out(tmp_path)
    assert (out / "manifest.json").is_file()
    assert len(list((out / "runs").glob("*.json"))) == 100


def _mutate_panel(mutate: Callable[[dict[str, Any]], None], tmp_path: Path) -> None:
    panel = _panel_data()
    mutate(panel)
    _write_json(tmp_path / "panel.json", panel)


@pytest.mark.parametrize(
    "mutate",
    [
        lambda data: data.__setitem__("sequences", data["sequences"][:4]),
        lambda data: data["sequences"][0].pop(),
        lambda data: data["sequences"][1].__setitem__(0, data["sequences"][0][0]),
        lambda data: data["sequences"][0].__setitem__(0, "q000ab"),
        lambda data: data.__setitem__("models", [CUSTOM_KEY, CUSTOM_KEY]),
        lambda data: data.__setitem__("batch_id", "../escape"),
        lambda data: data.__setitem__("pi_version", "1.9.0"),
        lambda data: data.__setitem__("thinking", "high"),
        lambda data: data.__setitem__("max_steps", 5000),
        lambda data: data.pop("max_steps"),
    ],
)
def test_panel_contract_rejects_incomplete_or_unsafe_panels(
    mutate: Callable[[dict[str, Any]], None], tmp_path: Path
) -> None:
    _mutate_panel(mutate, tmp_path)

    with pytest.raises(ValueError, match="invalid panel"):
        load_panel(tmp_path / "panel.json")


def test_panel_requires_a_tested_source_commit_and_exact_output_path(
    tmp_path: Path,
) -> None:
    _write_json(tmp_path / "panel.json", _panel_data())

    with pytest.raises(ValueError, match="source-commit"):
        publish_results(tmp_path / "runs", panel=tmp_path / "panel.json")
    with pytest.raises(ValueError, match="results/v1/batches"):
        publish_results(
            tmp_path / "runs",
            panel=tmp_path / "panel.json",
            source_commit="deadbeef",
            out=tmp_path / "bundle",
        )


def _mutate_key(
    batch: SimpleNamespace, tmp_path: Path, mutate: Callable[[list[str]], None]
) -> Path:
    panel_dir = tmp_path / "panel"
    shutil.copytree(batch.panel_dir, panel_dir)
    path = panel_dir / f"{CUSTOM_KEY}.json"
    values = _read_json(path)
    mutate(values)
    _write_json(path, values)
    return panel_dir


@pytest.mark.parametrize(
    "mutate",
    [
        lambda values: values.pop(),
        lambda values: values.__setitem__(1, values[0]),
        lambda values: values.__setitem__(0, "../escape"),
        lambda values: values.__setitem__(
            0, values[0].replace(SEEDS[0], SEEDS[1])
        ),
        lambda values: values.__setitem__(0, "bad" + values[0][15:]),
        lambda values: values.__setitem__(
            0, values[0].replace(SEEDS[0], "ZZZZZZ")
        ),
    ],
)
def test_panel_rejects_bad_run_lists_before_writing(
    batch: SimpleNamespace,
    tmp_path: Path,
    mutate: Callable[[list[str]], None],
) -> None:
    panel_dir = _mutate_key(batch, tmp_path, mutate)

    with pytest.raises(ValueError):
        publish_results(
            batch.runs,
            panel=panel_dir / "panel.json",
            out=_out(tmp_path),
            source_commit="deadbeef",
            model_meta=MODEL_META,
        )
    assert not _out(tmp_path).exists()


def _set_result(run: Path, mutate: Callable[[dict[str, Any]], None]) -> None:
    path = run / "server-result.json"
    result = _read_json(path)
    mutate(result)
    _write_json(path, result)
    events = _read_events(run)
    events[-1]["result"] = result
    _write_events(run, events)


def _claim_win(run: Path, phase: str) -> None:
    _set_result(run, lambda result: result.update(won=True, ended="won", phase=phase))
    events = _read_events(run)
    for frame in events[-2:]:
        frame["state"].update(won=True, phase=phase)
        frame["replay"]["phase"] = phase
    _write_events(run, events)


def test_publish_v2_corrects_a_verified_final_boss_loss(
    batch: SimpleNamespace, tmp_path: Path
) -> None:
    cloned = _clone_batch(batch, tmp_path)
    run_id = cloned.run_ids[2]
    run = cloned.runs / run_id
    _claim_win(run, "game_over")
    before = {
        name: (run / name).read_bytes()
        for name in ("server-result.json", "events.jsonl", "transcript.json")
    }
    assert _read_json(run / "server-result.json")["won"] is True

    out = _out(tmp_path)
    _publish(cloned, out)

    for name, content in before.items():
        assert (run / name).read_bytes() == content
    record = _read_json(out / "runs" / f"{run_id}.json")
    assert record["outcome"]["won"] is False
    assert record["outcome"]["ending"] == "game_over"
    assert record["outcome"]["max_ante"] == 8
    assert record["outcome"]["depth"] == 8
    assert record["timeline"][-1]["phase"] == "game_over"
    assert record["score"] == 83.7

    model = _read_json(out / "models" / f"{CUSTOM_KEY}.json")
    assert model["wins"] == 1
    assert model["win_rate"] == 0.01
    control = _out(tmp_path / "original-loss")
    _publish(batch, control)
    assert model == _read_json(control / "models" / f"{CUSTOM_KEY}.json")


def test_publish_v2_keeps_a_true_win_recorded_at_ante_eight(
    batch: SimpleNamespace, tmp_path: Path
) -> None:
    cloned = _clone_batch(batch, tmp_path)
    run_id = cloned.run_ids[2]
    run = cloned.runs / run_id
    _claim_win(run, "round_eval")

    out = _out(tmp_path)
    _publish(cloned, out)

    record = _read_json(out / "runs" / f"{run_id}.json")
    assert record["outcome"]["won"] is True
    assert record["outcome"]["ending"] == "won"
    assert record["outcome"]["max_ante"] == 8
    assert record["outcome"]["depth"] == 9
    assert record["score"] == 100.0
    model = _read_json(out / "models" / f"{CUSTOM_KEY}.json")
    assert model["wins"] == 2


@pytest.mark.parametrize(
    ("index", "field", "phase", "conflict"),
    [
        (-1, "state", "game_over", "round_eval"),
        (-1, "state", "round_eval", "game_over"),
        (-1, "state", "game_over", None),
        (-1, "replay", "game_over", "round_eval"),
        (-2, "state", "round_eval", "game_over"),
        (-2, "replay", "game_over", "round_eval"),
    ],
)
def test_publish_v2_rejects_conflicting_terminal_evidence(
    batch: SimpleNamespace,
    tmp_path: Path,
    index: int,
    field: str,
    phase: str,
    conflict: str | None,
) -> None:
    cloned = _clone_batch(batch, tmp_path)
    run = cloned.runs / cloned.run_ids[2]
    _claim_win(run, phase)
    events = _read_events(run)
    events[index][field]["phase"] = conflict
    _write_events(run, events)

    with pytest.raises(ValueError, match="contradictory terminal evidence"):
        _publish(cloned, _out(tmp_path))
    assert not _out(tmp_path).exists()


@pytest.mark.parametrize(
    "mutate",
    [
        lambda run: _set_result(run, lambda result: result.update(won=True)),
        lambda run: _set_result(run, lambda result: result.update(deck="b_blue")),
        lambda run: _set_result(run, lambda result: result.update(stake=2)),
        lambda run: _write_json(
            run / "server-result.json",
            {**_read_json(run / "server-result.json"), "max_ante": 7},
        ),
        lambda run: (run / "events.jsonl").rename(run / "events.enriched.jsonl"),
        lambda run: _write_events(run, _read_events(run)[:-1]),
        lambda run: _write_json(
            run / "transcript.json",
            {**_read_json(run / "transcript.json"), "client": "scripted"},
        ),
        lambda run: _write_json(
            run / "transcript.json",
            {**_read_json(run / "transcript.json"), "usage": {}},
        ),
    ],
)
def test_panel_rejects_unaccepted_live_runs_before_writing(
    batch: SimpleNamespace,
    tmp_path: Path,
    mutate: Callable[[Path], Any],
) -> None:
    cloned = _clone_batch(batch, tmp_path)
    mutate(cloned.runs / cloned.run_ids[0])

    with pytest.raises(ValueError):
        _publish(cloned, _out(tmp_path))
    assert not _out(tmp_path).exists()


def test_panel_only_reads_direct_runs_dir_children(
    batch: SimpleNamespace, tmp_path: Path
) -> None:
    cloned = _clone_batch(batch, tmp_path)
    run = cloned.runs / cloned.run_ids[0]
    nested = cloned.runs / "nested"
    nested.mkdir()
    shutil.move(str(run), str(nested / run.name))

    with pytest.raises(ValueError, match="does not exist"):
        _publish(cloned, _out(tmp_path))
    assert not _out(tmp_path).exists()


def test_panel_rejects_unknown_private_model_metadata_before_writing(
    batch: SimpleNamespace, tmp_path: Path
) -> None:
    with pytest.raises(ValueError, match="no public metadata"):
        _publish(batch, _out(tmp_path), model_meta={})

    with pytest.raises(ValueError, match="forbidden string"):
        _publish(
            batch,
            _out(tmp_path),
            model_meta={
                CUSTOM_KEY: {
                    "name": "PRIVATE KEY",
                    "provider": "Acme",
                    "model_id": "acme/custom-1",
                }
            },
        )
    assert not _out(tmp_path).exists()


def test_public_metadata_uses_catalog_defaults_and_keeps_the_panel_key() -> None:
    deepseek = resolve_public_model_meta("deepseek-flash")
    assert deepseek == {
        "key": "deepseek-flash",
        "name": "DeepSeek V4.1 Flash 1017",
        "provider": "DeepSeek",
        "model_id": "deepseek/deepseek-v4.1-flash-1017",
    }
    custom = resolve_public_model_meta(
        CUSTOM_KEY,
        {CUSTOM_KEY: {**MODEL_META[CUSTOM_KEY], "key": "private-key"}},
    )
    assert custom["key"] == CUSTOM_KEY
    with pytest.raises(ValueError, match="no public metadata"):
        resolve_public_model_meta("unknown-model")
    with pytest.raises(ValueError, match="missing provider"):
        resolve_public_model_meta("unknown-model", {"unknown-model": {"name": "X"}})


def test_v2_learning_uses_unrounded_scores_for_halves_and_delta() -> None:
    records = []
    for index in range(100):
        max_ante = 2 if index < 50 else 4
        records.append(
            {
                "run_id": f"run-{index:03d}",
                "seed": f"S{index:05d}",
                "score": run_score(max_ante, False),
                "outcome": {"won": False, "max_ante": max_ante},
            }
        )

    learning = _v2_learning_diagnostic(records)

    assert learning["early_mean"] == 6.3
    assert learning["late_mean"] == 27.0
    assert learning["delta"] == 20.8
    assert learning["run_scores"][0]["score"] == 6.3
    assert learning["run_scores"][-1]["score"] == 27.0
    assert [entry["run_id"] for entry in learning["run_scores"]] == [
        record["run_id"] for record in records
    ]


def _frame(seq: int, name: str = "balatro_wiki_search") -> dict[str, Any]:
    return {
        "seq": seq,
        "name": name,
        "ok": True,
        "ante": 8,
        "round": 22,
        "phase": "selecting_hand",
        "dollars": 10,
        "score_total": None,
        "hand_type": None,
    }


def test_fit_run_record_keeps_a_final_boss_and_terminates_on_one_build_change() -> None:
    boss = _frame(1, "balatro_select_blind")
    boss["blind_key"] = "bl_final_heart"
    record = {
        "run_id": "trim",
        "timeline": [boss, *[_frame(index + 2) for index in range(20000)]],
        "build_changes": [],
    }
    fitted = json.loads(_fit_run_record(record))
    assert any(
        frame.get("name") == "balatro_select_blind"
        and frame.get("blind_key") == "bl_final_heart"
        for frame in fitted["timeline"]
    )
    assert summarize(
        [{"outcome": {"won": False, "max_ante": 8}, "timeline": fitted["timeline"]}]
    )["diagnostics"]["final_boss_count"] == 1

    single = {
        "run_id": "one-change",
        "timeline": [],
        "build_changes": [{"huge": "x" * (MAX_RUN_BYTES + 1)}],
    }
    assert json.loads(_fit_run_record(single))["build_changes"] == []
