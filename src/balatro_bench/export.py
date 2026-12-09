"""Lossless export of recorded runs, for analysis done outside the harness.

Nothing here aggregates, scores, ranks, or filters. Every recorded field is
written out as it was recorded, one JSON object per line, with ``run_id`` on
every row so the entities can be joined. CSV copies of the two flat entities
are written alongside for spreadsheets and dataframes; nested values become
JSON strings in those copies only.
"""

from __future__ import annotations

import base64
import csv
import json
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

EXPORT_SCHEMA = "balatro-bench/export/1"


@dataclass(frozen=True)
class ExportSummary:
    out_dir: Path
    counts: dict[str, int]


def _read_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _read_jsonl(path: Path) -> Iterator[dict[str, Any]]:
    if not path.is_file():
        return
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if line:
                yield json.loads(line)


_RUN_MARKERS = (
    "result.json",
    "server-result.json",
    "events.jsonl",
    "transcript.json",
    "compose.log",
)


def _run_dirs(runs_dir: Path) -> list[Path]:
    if not runs_dir.is_dir():
        raise NotADirectoryError(f"runs directory does not exist: {runs_dir}")
    return sorted(
        path
        for path in runs_dir.iterdir()
        if path.is_dir() and any((path / marker).is_file() for marker in _RUN_MARKERS)
    )


def _workspace_files(workspace: Path) -> list[str]:
    if not workspace.is_dir():
        return []
    return [
        path.relative_to(workspace).as_posix()
        for path in sorted(workspace.rglob("*"))
        if path.is_file() and path.name != "AGENTS.md"
    ]


def _file_record(run_id: str, workspace: Path, relative: str) -> dict[str, Any]:
    path = workspace / relative
    raw = path.read_bytes()
    try:
        return {
            "run_id": run_id,
            "path": relative,
            "encoding": "utf-8",
            "content": raw.decode("utf-8"),
        }
    except UnicodeDecodeError:
        return {
            "run_id": run_id,
            "path": relative,
            "encoding": "base64",
            "content": base64.b64encode(raw).decode("ascii"),
        }


def _flat(record: dict[str, Any]) -> dict[str, Any]:
    return {
        key: value if isinstance(value, (str, int, float, bool)) or value is None
        else json.dumps(value, ensure_ascii=False, default=str)
        for key, value in record.items()
    }


def _write_jsonl(path: Path, rows: Iterator[dict[str, Any]] | list[dict[str, Any]]) -> int:
    count = 0
    with path.open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False, default=str) + "\n")
            count += 1
    return count


def _write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    fields: list[str] = []
    for row in rows:
        for key in row:
            if key not in fields:
                fields.append(key)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow(_flat(row))


def export_runs(runs_dir: Path, out_dir: Path) -> ExportSummary:
    """Write every recorded run under ``runs_dir`` into ``out_dir``."""
    runs_dir = runs_dir.expanduser().resolve()
    out_dir = out_dir.expanduser().resolve()
    run_dirs = _run_dirs(runs_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    runs: list[dict[str, Any]] = []
    events: list[dict[str, Any]] = []
    calls: list[dict[str, Any]] = []
    raw_events: list[dict[str, Any]] = []
    notes: list[dict[str, Any]] = []
    prompt = ""

    for run_dir in run_dirs:
        run_id = run_dir.name
        merged = run_dir / "result.json"
        raw = run_dir / "server-result.json"
        source = merged if merged.is_file() else raw
        result = _read_json(source) if source.is_file() else {}
        transcript_path = run_dir / "transcript.json"
        transcript = _read_json(transcript_path) if transcript_path.is_file() else {}
        prompt = transcript.get("prompt") or prompt
        runs.append(
            {
                "run_id": run_id,
                **result,
                "final_text": transcript.get("final_text", ""),
                "transcript_error": transcript.get("error"),
            }
        )

        for event in _read_jsonl(run_dir / "events.jsonl"):
            events.append({"run_id": run_id, **event})

        for index, call in enumerate(transcript.get("tool_calls") or []):
            calls.append({"run_id": run_id, "index": index, **call})

        for index, event in enumerate(transcript.get("raw_events") or []):
            raw_events.append({"run_id": run_id, "index": index, "event": event})

        workspace = Path(result.get("run_dir") or run_dir / "workspace")
        relatives = result.get("agent_files") or _workspace_files(workspace)
        for relative in relatives:
            if (workspace / relative).is_file():
                notes.append(_file_record(run_id, workspace, relative))
        if (run_dir / "compose.log").is_file():
            notes.append(_file_record(run_id, run_dir, "compose.log"))

    counts = {
        "runs": _write_jsonl(out_dir / "runs.jsonl", runs),
        "events": _write_jsonl(out_dir / "events.jsonl", events),
        "calls": _write_jsonl(out_dir / "calls.jsonl", calls),
        "raw_events": _write_jsonl(out_dir / "raw_events.jsonl", raw_events),
        "notes": _write_jsonl(out_dir / "notes.jsonl", notes),
    }
    _write_csv(out_dir / "runs.csv", runs)
    _write_csv(out_dir / "events.csv", events)

    manifest = {
        "schema": EXPORT_SCHEMA,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "runs_dir": str(runs_dir),
        "prompt": prompt,
        "counts": counts,
        "files": sorted(path.name for path in out_dir.iterdir() if path.is_file()),
    }
    (out_dir / "manifest.json").write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    return ExportSummary(out_dir=out_dir, counts=counts)
