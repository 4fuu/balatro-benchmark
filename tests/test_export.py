from __future__ import annotations

import base64
import csv
import json
from pathlib import Path

from balatro_bench import cli
from balatro_bench.export import export_runs


def _write_json(path: Path, data: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding="utf-8")


def _rows(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def _recorded_runs(tmp_path: Path) -> Path:
    """One harness-shaped run and one container-shaped run, as they land on disk."""
    runs = tmp_path / "runs"

    local = runs / "20261209-000000Z-scripted-ALPHA-aaa"
    (local / "workspace").mkdir(parents=True)
    (local / "workspace" / "AGENTS.md").write_text("the briefing", encoding="utf-8")
    (local / "workspace" / "notes.md").write_text("hold pairs", encoding="utf-8")
    (local / "workspace" / "blob.bin").write_bytes(b"\x00\xff\xfe")
    _write_json(
        local / "result.json",
        {
            "schema": "balatro-bench/result/1",
            "seed": "ALPHA",
            "ended": "game_over",
            "won": False,
            "blinds_seen": ["bl_small", "bl_big"],
            "usage": {"input_tokens": 10},
            "run_dir": str(local / "workspace"),
            "agent_files": ["notes.md", "blob.bin"],
        },
    )
    _write_json(
        local / "transcript.json",
        {
            "client": "scripted",
            "prompt": "play the night",
            "final_text": "done",
            "error": None,
            "tool_calls": [{"name": "balatro_play_hand", "arguments": {"card_ids": [1]}, "ok": True}],
            "raw_events": [{"type": "message_end"}],
        },
    )
    (local / "events.jsonl").write_text(
        json.dumps({"seq": 1, "name": "balatro_play_hand", "state": {"last_score": {"total": 60}}})
        + "\n",
        encoding="utf-8",
    )

    container = runs / "20261209-000001Z-pi-BETA-bbb"
    (container / "workspace").mkdir(parents=True)
    (container / "workspace" / "plan.md").write_text("buy blueprint", encoding="utf-8")
    _write_json(
        container / "server-result.json",
        {"schema": "balatro-bench/result/1", "seed": "BETA", "ended": "won", "won": True},
    )
    (container / "events.jsonl").write_text(
        json.dumps({"seq": 1, "name": "turn", "ok": True}) + "\n", encoding="utf-8"
    )
    (container / "compose.log").write_text('agent-1  | {"type":"agent_end"}\n', encoding="utf-8")

    (runs / "not-a-run").mkdir()
    return runs


def test_export_keeps_every_recorded_field(tmp_path: Path) -> None:
    runs = _recorded_runs(tmp_path)
    out = tmp_path / "export"

    summary = export_runs(runs, out)

    assert summary.counts == {"runs": 2, "events": 2, "calls": 1, "raw_events": 1, "notes": 4}

    runs_rows = {row["run_id"]: row for row in _rows(out / "runs.jsonl")}
    assert set(runs_rows) == {
        "20261209-000000Z-scripted-ALPHA-aaa",
        "20261209-000001Z-pi-BETA-bbb",
    }
    alpha = runs_rows["20261209-000000Z-scripted-ALPHA-aaa"]
    assert alpha["blinds_seen"] == ["bl_small", "bl_big"]
    assert alpha["usage"] == {"input_tokens": 10}
    assert alpha["final_text"] == "done"
    assert runs_rows["20261209-000001Z-pi-BETA-bbb"]["won"] is True

    events = _rows(out / "events.jsonl")
    assert all("run_id" in event for event in events)
    scored = [e for e in events if e["name"] == "balatro_play_hand"]
    assert scored[0]["state"]["last_score"]["total"] == 60

    assert _rows(out / "calls.jsonl")[0]["arguments"] == {"card_ids": [1]}
    assert _rows(out / "raw_events.jsonl")[0]["event"] == {"type": "message_end"}

    notes = {(row["run_id"], row["path"]): row for row in _rows(out / "notes.jsonl")}
    blob = notes[("20261209-000000Z-scripted-ALPHA-aaa", "blob.bin")]
    assert blob["encoding"] == "base64"
    assert base64.b64decode(blob["content"]) == b"\x00\xff\xfe"
    assert notes[("20261209-000000Z-scripted-ALPHA-aaa", "notes.md")]["content"] == "hold pairs"
    assert ("20261209-000001Z-pi-BETA-bbb", "compose.log") in notes
    assert not any(path == "AGENTS.md" for _, path in notes)

    manifest = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["counts"] == summary.counts
    assert manifest["prompt"] == "play the night"


def test_export_csv_flattens_nested_values_without_dropping_them(tmp_path: Path) -> None:
    runs = _recorded_runs(tmp_path)
    out = tmp_path / "export"
    export_runs(runs, out)

    with (out / "runs.csv").open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert len(rows) == 2
    alpha = next(row for row in rows if row["seed"] == "ALPHA")
    assert json.loads(alpha["blinds_seen"]) == ["bl_small", "bl_big"]
    assert json.loads(alpha["usage"]) == {"input_tokens": 10}

    with (out / "events.csv").open(encoding="utf-8", newline="") as handle:
        event_rows = list(csv.DictReader(handle))
    assert len(event_rows) == 2
    assert all(row["run_id"] for row in event_rows)


def test_export_keeps_a_run_that_failed_before_any_result(tmp_path: Path) -> None:
    runs = tmp_path / "runs"
    failed = runs / "20261209-000002Z-pi-GAMMA-ccc"
    (failed / "workspace").mkdir(parents=True)
    (failed / "compose.log").write_text(
        "agent-1  | no models.json in the config\n", encoding="utf-8"
    )
    (runs / "empty").mkdir()

    out = tmp_path / "export"
    summary = export_runs(runs, out)

    assert summary.counts["runs"] == 1
    assert summary.counts["notes"] == 1
    assert _rows(out / "runs.jsonl")[0]["run_id"] == "20261209-000002Z-pi-GAMMA-ccc"
    assert "no models.json" in _rows(out / "notes.jsonl")[0]["content"]


def test_export_command_reports_counts(tmp_path: Path, capsys) -> None:
    runs = _recorded_runs(tmp_path)
    out = tmp_path / "export"

    assert cli.main(["export", "--runs-dir", str(runs), "--out", str(out)]) == 0

    printed = capsys.readouterr().out
    assert "runs: 2" in printed
    assert "events: 2" in printed
    assert (out / "runs.jsonl").is_file()
