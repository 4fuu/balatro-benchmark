"""Publish recorded runs as the public ``results/v1`` bundle.

The bundle is a sanitized projection of local runs: leaderboard, full model
records, and compact per-run records. Raw client events, agent notes, compose
logs, workspace files, and session databases never cross into it. Token usage
is reported next to the score, never folded into it.

Batches can be merged so later runs append or update individual models without
discarding the rest of a published bundle.
"""

from __future__ import annotations

import fnmatch
import json
import re
import shutil
import sqlite3
import subprocess
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import ROUND_HALF_UP, Decimal
from math import fsum
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

from .events import read_event_stream, verified_events
from .metrics import radar_metrics
from .pi_client import is_verified_wrap_up
from .pi_segments import RecoveryError, verify_recovered_archive
from .scoring import (
    RADAR_KEYS,
    STANDARD,
    STANDARD_NAME,
    axis_definitions,
    evaluate_run,
    group_definitions,
    radar_scores,
    read_result,
    score_model,
)
from .scoring_v2 import (
    STANDARD as STANDARD_V2,
    STANDARD_NAME as STANDARD_NAME_V2,
    run_score as run_score_v2,
    summarize as summarize_v2,
)

RESULTS_SCHEMA = "balatro-bench/results/v1"
LEADERBOARD_SCHEMA = "balatro-bench/leaderboard/v1"
MODEL_SCHEMA = "balatro-bench/model/v1"
RUN_SCHEMA = "balatro-bench/run/v1"

MAX_RUN_BYTES = 512 * 1024

PANEL_SEQUENCES = 5
PANEL_SEQUENCE_LENGTH = 20
PANEL_RUNS_PER_MODEL = PANEL_SEQUENCES * PANEL_SEQUENCE_LENGTH
PANEL_ENDINGS = frozenset({"won", "game_over", "step_budget", "agent_exit"})
_SAFE_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
_SEED = re.compile(r"^[A-Z0-9]{6}$")
_TIMESTAMP = re.compile(r"^\d{8}-\d{6}$")

FORBIDDEN_KEYS = frozenset({"raw_events", "notes", "compose_log"})
FORBIDDEN_STRINGS = (
    "PRIVATE KEY",
    "sk-",
    "API_KEY",
    "agent-sessions.sqlite",
)

MODEL_CATALOG: dict[str, dict[str, str]] = {
    "deepseek-flash": {
        "name": "DeepSeek V4.1 Flash 1017",
        "provider": "DeepSeek",
        "model_id": "deepseek/deepseek-v4.1-flash-1017",
    },
    "deepseek-flash-1214": {
        "name": "DeepSeek V4.1 Flash 1214",
        "provider": "DeepSeek",
        "model_id": "deepseek/deepseek-v4.1-flash-1214",
    },
    "minimax-pro": {
        "name": "MiniMax-M4",
        "provider": "MiniMax",
        "model_id": "minimax/minimax-m4",
    },
    "qwen4-max": {
        "name": "Qwen4 Max",
        "provider": "Alibaba",
        "model_id": "qwen/qwen4-max",
    },
    "step-5": {
        "name": "Step 5",
        "provider": "StepFun",
        "model_id": "stepfun/step-5",
    },
    "hy-flash": {
        "name": "Hy4 Flash",
        "provider": "Tencent",
        "model_id": "tencent/hy4-flash",
    },
    "muse-ember": {
        "name": "Muse Ember 1.1",
        "provider": "Meta",
        "model_id": "meta/muse-ember-1.1",
    },
}

ROOT = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class RunRef:
    """One recorded run selected for publication."""

    run_id: str
    run_dir: Path
    label: str
    seed: str


@dataclass(frozen=True)
class Panel:
    """A validated ``panel.json`` for one complete v2 batch."""

    path: Path
    batch_id: str
    sequences: tuple[tuple[str, ...], ...]
    models: tuple[str, ...]
    pi_version: str
    thinking: str
    max_steps: None

    @property
    def seeds(self) -> list[str]:
        return [seed for sequence in self.sequences for seed in sequence]


def _panel_error(path: Path, message: str) -> ValueError:
    return ValueError(f"invalid panel {path}: {message}")


def _panel_name(value: Any, what: str, path: Path) -> str:
    if (
        not isinstance(value, str)
        or not _SAFE_NAME.fullmatch(value)
        or value in (".", "..")
    ):
        raise _panel_error(path, f"{what} must be a safe name")
    return value


def load_panel(path: Path) -> Panel:
    """Read and validate a v2 ``panel.json`` before any run is inspected."""
    panel_path = Path(path)
    try:
        data = json.loads(panel_path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise _panel_error(panel_path, "file does not exist") from exc
    except (OSError, ValueError) as exc:
        raise _panel_error(panel_path, f"cannot read JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise _panel_error(panel_path, "top-level value must be an object")

    batch_id = _panel_name(data.get("batch_id"), "batch_id", panel_path)

    sequences_value = data.get("sequences")
    if (
        not isinstance(sequences_value, list)
        or len(sequences_value) != PANEL_SEQUENCES
    ):
        raise _panel_error(
            panel_path, f"sequences must hold {PANEL_SEQUENCES} arrays"
        )
    sequences: list[tuple[str, ...]] = []
    for sequence_index, sequence in enumerate(sequences_value):
        if (
            not isinstance(sequence, list)
            or len(sequence) != PANEL_SEQUENCE_LENGTH
        ):
            raise _panel_error(
                panel_path,
                f"sequences[{sequence_index}] must hold "
                f"{PANEL_SEQUENCE_LENGTH} seeds",
            )
        seeds: list[str] = []
        for seed in sequence:
            if not isinstance(seed, str) or not _SEED.fullmatch(seed):
                raise _panel_error(
                    panel_path,
                    "seeds must be six uppercase letters or digits",
                )
            seeds.append(seed)
        sequences.append(tuple(seeds))
    flat = [seed for sequence in sequences for seed in sequence]
    if len(set(flat)) != len(flat):
        raise _panel_error(panel_path, "seeds must be distinct across the panel")

    models_value = data.get("models")
    if not isinstance(models_value, list) or not models_value:
        raise _panel_error(panel_path, "models must be a non-empty array")
    models: list[str] = []
    for model in models_value:
        models.append(_panel_name(model, "model key", panel_path))
    if len(set(models)) != len(models):
        raise _panel_error(panel_path, "model keys must be distinct")

    if data.get("pi_version") != "1.10.0":
        raise _panel_error(panel_path, "pi_version must be '1.10.0'")
    if data.get("thinking") != "max":
        raise _panel_error(panel_path, "thinking must be 'max'")
    if "max_steps" not in data or data.get("max_steps") is not None:
        raise _panel_error(panel_path, "max_steps must be null")

    return Panel(
        path=panel_path,
        batch_id=batch_id,
        sequences=tuple(sequences),
        models=tuple(models),
        pi_version="1.10.0",
        thinking="max",
        max_steps=None,
    )


def slug(value: str, limit: int = 60) -> str:
    slugged = re.sub(r"[^A-Za-z0-9._-]+", "-", value).strip("-._")
    return (slugged or "model")[:limit]


def model_key(label: str) -> str:
    return slug(label)


def infer_label(run_id: str, seed: str | None = None) -> str:
    """Infer a model label from a run directory name.

    Names look like ``<stamp>Z-<label>-<seed>`` for container runs and
    ``<stamp>Z-<client>-<seed>-<hex>`` for local runs. The seed is
    removed exactly when known; otherwise the last token is treated as the
    seed.
    """
    rest = re.sub(r"^\d{8}-\d{6}Z-", "", run_id)
    rest = re.sub(r"-[0-9a-f]{6}$", "", rest)
    if seed:
        suffix = "-" + slug(seed)
        if rest.lower().endswith(suffix.lower()):
            rest = rest[: -len(suffix)]
    elif "-" in rest:
        head, tail = rest.rsplit("-", 1)
        if tail:
            rest = head
    return rest or run_id


def _manifest_label_overrides(runs_dir: Path) -> dict[str, str]:
    path = runs_dir / "manifest.json"
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    runs = data.get("runs")
    overrides: dict[str, str] = {}
    if isinstance(runs, dict):
        for run_id, value in runs.items():
            if isinstance(value, dict):
                label = value.get("label") or value.get("model")
            else:
                label = value
            if label:
                overrides[str(run_id)] = str(label)
    elif isinstance(runs, list):
        for value in runs:
            if isinstance(value, dict) and (value.get("run_id") or value.get("id")):
                label = value.get("label") or value.get("model")
                if label:
                    overrides[str(value.get("run_id") or value.get("id"))] = str(label)
    return overrides


def _result_or_none(run_dir: Path) -> dict[str, Any] | None:
    try:
        return read_result(run_dir)
    except (FileNotFoundError, OSError, ValueError):
        return None


def _items(value: Iterable[str] | str | None) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        return [value]
    return list(value)


def discover_runs(
    runs_dir: Path,
    *,
    labels: Iterable[str] | str | None = None,
    since: str | None = None,
    pattern: str | None = None,
    seeds: Iterable[str] | str | None = None,
) -> list[RunRef]:
    """Select recorded runs by label, run-id prefix, glob, and seed."""
    runs_dir = Path(runs_dir)
    if not runs_dir.is_dir():
        raise NotADirectoryError(f"runs directory does not exist: {runs_dir}")
    wanted_labels = {label for label in _items(labels) if label}
    wanted_seeds = {seed for seed in _items(seeds) if seed}
    overrides = _manifest_label_overrides(runs_dir)

    selected: list[RunRef] = []
    for directory in sorted(runs_dir.iterdir()):
        if not directory.is_dir():
            continue
        result = _result_or_none(directory)
        if result is None:
            continue
        run_id = directory.name
        if since and run_id < since:
            continue
        if pattern and not fnmatch.fnmatch(run_id, pattern):
            continue
        seed = str(result.get("seed") or "")
        if wanted_seeds and seed not in wanted_seeds:
            continue
        label = overrides.get(run_id) or infer_label(run_id, seed)
        if wanted_labels and label not in wanted_labels:
            continue
        selected.append(RunRef(run_id=run_id, run_dir=directory, label=label, seed=seed))
    return selected


def resolve_model_meta(
    label: str, overrides: Mapping[str, Mapping[str, str]] | None = None
) -> dict[str, str]:
    override = overrides.get(label) if overrides else None
    key_source = str(override["key"]) if override and override.get("key") else label
    canonical_key = model_key(key_source)
    entry: dict[str, str] = dict(
        MODEL_CATALOG.get(canonical_key) or MODEL_CATALOG.get(label, {})
    )
    if override:
        entry.update(
            {
                key: str(value)
                for key, value in override.items()
                if key in ("name", "provider", "model_id") and value
            }
        )
    return {
        "key": canonical_key,
        "name": entry.get("name") or canonical_key,
        "provider": entry.get("provider") or "",
        "model_id": entry.get("model_id") or canonical_key,
    }


def resolve_public_model_meta(
    key: str, overrides: Mapping[str, Mapping[str, str]] | None = None
) -> dict[str, str]:
    """Public model metadata for a v2 panel key.

    The catalog supplies defaults for its own keys. A key outside the catalog
    must be named explicitly through ``--model-meta``; nothing about the
    public provider or model id is ever inferred from a run.
    """
    catalog = MODEL_CATALOG.get(key) or {}
    override = overrides.get(key) if overrides else None
    if override is not None and not isinstance(override, Mapping):
        raise ValueError(f"model {key!r} metadata must be an object")
    if override is None and not catalog:
        raise ValueError(
            f"model {key!r} has no public metadata; add it to --model-meta "
            "with name, provider, and model_id"
        )
    entry: dict[str, str] = {}
    for field in ("name", "provider", "model_id"):
        value = str(override.get(field) or "") if override else ""
        entry[field] = value or str(catalog.get(field) or "")
    missing = [field for field in ("name", "provider", "model_id") if not entry[field]]
    if missing:
        raise ValueError(
            f"model {key!r} needs explicit public metadata: missing "
            f"{', '.join(missing)}"
        )
    return {
        "key": key,
        "name": entry["name"],
        "provider": entry["provider"],
        "model_id": entry["model_id"],
    }


def load_model_meta(path: Path | None) -> dict[str, dict[str, str]]:
    if path is None:
        return {}
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"model metadata must be a JSON object: {path}")
    out: dict[str, dict[str, str]] = {}
    for label, entry in data.items():
        if not isinstance(entry, dict):
            raise ValueError(f"model metadata for {label!r} must be an object")
        out[str(label)] = {
            key: str(value) for key, value in entry.items()
            if key in ("key", "name", "provider", "model_id") and value is not None
        }
    return out


def _read_json(path: Path) -> dict[str, Any]:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not Path(path).is_file():
        return []
    with Path(path).open(encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def _events_for(run_dir: Path) -> list[dict[str, Any]]:
    """The authoritative event stream, falling back to raw events when unverified."""
    events = verified_events(run_dir)
    if events is not None:
        return events
    return _read_jsonl(run_dir / "events.jsonl")


def _transcript(run_dir: Path) -> dict[str, Any]:
    path = run_dir / "transcript.json"
    if not path.is_file():
        return {}
    try:
        return _read_json(path)
    except (OSError, ValueError):
        return {}


def _int(value: Any) -> int:
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


def _usage_from_transcript(run_dir: Path) -> dict[str, int]:
    usage = _transcript(run_dir).get("usage") or {}
    if not isinstance(usage, dict):
        usage = {}
    input_tokens = _int(usage.get("input") or usage.get("input_tokens"))
    output_tokens = _int(usage.get("output") or usage.get("output_tokens"))
    cache_read = _int(usage.get("cacheRead") or usage.get("cache_read"))
    cache_write = _int(usage.get("cacheWrite") or usage.get("cache_write"))
    total = input_tokens + output_tokens + cache_read + cache_write
    return {
        "input": input_tokens,
        "output": output_tokens,
        "cache_read": cache_read,
        "cache_write": cache_write,
        "total": total,
    }


def _reasoning_from_json(value: Any) -> int:
    total = 0
    if isinstance(value, dict):
        for key, item in value.items():
            name = str(key).lower()
            if isinstance(item, (int, float)) and name in {
                "reasoning",
                "reasoning_tokens",
                "reasoningtokens",
                "thinking_tokens",
                "thinkingtokens",
            }:
                total += int(item)
            elif isinstance(item, (dict, list)):
                total += _reasoning_from_json(item)
    elif isinstance(value, list):
        for item in value:
            total += _reasoning_from_json(item)
    return total


_REASONING_COLUMNS = (
    "reasoning_tokens",
    "reasoningTokens",
    "reasoning",
    "thinking_tokens",
    "thinkingTokens",
)


def _reasoning_from_transcript(run_dir: Path) -> int:
    transcript = _transcript(run_dir)
    usage = transcript.get("usage")
    if isinstance(usage, dict):
        for key in (
            "reasoning",
            "reasoning_tokens",
            "reasoningTokens",
            "thinking_tokens",
            "thinkingTokens",
        ):
            val = _int(usage.get(key))
            if val > 0:
                return val
    raw_events = transcript.get("raw_events")
    if isinstance(raw_events, list):
        total = _reasoning_from_json(raw_events)
        if total > 0:
            return total
    return 0


def _latest_session_id(connection: sqlite3.Connection, tables: Sequence[str]) -> Any:
    if "sessions" not in tables:
        return None
    try:
        cols = [
            str(row[1])
            for row in connection.execute('pragma table_info("sessions")')
        ]
        if "id" not in cols:
            return None
        order_col = '"updated_at" desc, rowid desc' if "updated_at" in cols else "rowid desc"
        row = connection.execute(
            f'select "id" from "sessions" order by {order_col} limit 1'
        ).fetchone()
        return row[0] if row else None
    except sqlite3.Error:
        return None


def reasoning_tokens(run_dir: Path) -> int:
    """Best-effort single-run reasoning-token total.

    Prefers per-run transcript usage, then falls back to reading only the
    latest session from ``agent-sessions.sqlite`` so ``HISTORY=1`` runs never
    double-count earlier seeds.
    """
    from_transcript = _reasoning_from_transcript(run_dir)
    if from_transcript > 0:
        return from_transcript
    path = Path(run_dir) / "agent-sessions.sqlite"
    if not path.is_file():
        return 0
    try:
        connection = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    except sqlite3.Error:
        return 0
    try:
        tables = [
            str(row[0])
            for row in connection.execute(
                "select name from sqlite_master where type = 'table'"
            )
        ]
        latest_sid = _latest_session_id(connection, tables)
        numeric_total = 0
        numeric_found = False
        for table in tables:
            info = [
                (str(row[1]), str(row[2] or ""))
                for row in connection.execute(f'pragma table_info("{table}")')
            ]
            lowered = {column.lower(): (column, kind) for column, kind in info}
            col_names = {column.lower() for column, _ in info}
            where_sql = ""
            params: tuple[Any, ...] = ()
            if latest_sid is not None and "session_id" in col_names:
                where_sql = ' where "session_id" = ?'
                params = (latest_sid,)
            elif latest_sid is not None and table == "sessions":
                where_sql = ' where "id" = ?'
                params = (latest_sid,)
            for candidate in _REASONING_COLUMNS:
                match = lowered.get(candidate.lower())
                if match is None:
                    continue
                column, kind = match
                if kind and not any(
                    marker in kind.upper() for marker in ("INT", "REAL", "NUM", "DEC")
                ):
                    continue
                try:
                    value = connection.execute(
                        f'select coalesce(sum("{column}"), 0) from "{table}"{where_sql}',
                        params,
                    ).fetchone()[0]
                    numeric_total += _int(value)
                    numeric_found = True
                except sqlite3.Error:
                    continue
                break
        if numeric_found:
            return numeric_total
        json_total = 0
        for table in tables:
            columns = [
                str(row[1])
                for row in connection.execute(f'pragma table_info("{table}")')
            ]
            col_names = {c.lower() for c in columns}
            where_parts = []
            params = ()
            if latest_sid is not None and "session_id" in col_names:
                where_parts.append('"session_id" = ?')
                params = (latest_sid,)
            elif latest_sid is not None and table == "sessions":
                where_parts.append('"id" = ?')
                params = (latest_sid,)
            for column in columns:
                if not any(
                    marker in column.lower()
                    for marker in (
                        "usage",
                        "meta",
                        "extra",
                        "payload",
                        "message",
                        "data",
                        "reasoning",
                        "thinking",
                    )
                ):
                    continue
                cond = " and ".join(where_parts + [f'"{column}" is not null'])
                try:
                    rows = connection.execute(
                        f'select "{column}" from "{table}" where {cond} limit 5000',
                        params,
                    )
                    for row in rows:
                        text = row[0]
                        if not isinstance(text, str) or "reasoning" not in text.lower():
                            continue
                        try:
                            json_total += _reasoning_from_json(json.loads(text))
                        except ValueError:
                            continue
                except sqlite3.Error:
                    continue
        return json_total
    except sqlite3.Error:
        return 0
    finally:
        connection.close()
    return 0


def extract_usage(run_dir: Path) -> dict[str, int]:
    usage = _usage_from_transcript(run_dir)
    usage["reasoning"] = reasoning_tokens(run_dir)
    return usage


def _panel_run_path(
    runs_dir: Path, batch_id: str, key: str, seed: str, basename: str
) -> Path:
    """The direct runs-dir child with the exact tagged timestamp basename."""
    suffix = f"Z-{batch_id}-{key}-{seed}"
    if not basename.endswith(suffix):
        raise ValueError(f"run basename must end with {suffix!r}")
    stamp = basename[: -len(suffix)]
    if not _TIMESTAMP.fullmatch(stamp):
        raise ValueError("run basename must start with YYYYMMDD-HHMMSS")
    run_dir = runs_dir / basename
    if not run_dir.is_dir():
        raise ValueError(f"run directory does not exist below {runs_dir}: {basename}")
    return run_dir


def _verify_panel_result(run_dir: Path) -> dict[str, Any]:
    """The lifecycle-verified result for one official v2 run."""
    from .agent_exit import verify_run

    try:
        return verify_run(run_dir, require_live=True)
    except RuntimeError as exc:
        raise ValueError(f"run {run_dir.name}: {exc}") from exc


def _live_events(run_dir: Path) -> list[dict[str, Any]]:
    """The complete live event stream used for public projections."""
    events = read_event_stream(run_dir / "events.jsonl")
    if events is None:
        raise ValueError(f"run {run_dir.name}: the live event stream is incomplete")
    return events


def _settle_verified_verdict(
    run_id: str, result: dict[str, Any], events: list[dict[str, Any]]
) -> dict[str, Any]:
    """Resolve the premature Jackdaw 1.3.0 win flag only after raw verification."""
    if not result["won"]:
        return result
    phase = result.get("phase")
    if phase not in ("game_over", "round_eval", "won"):
        raise ValueError(f"run {run_id}: unconfirmed winning phase {phase!r}")
    for frame in events[-2:]:
        state_phase = frame["state"].get("phase")
        replay = frame.get("replay")
        replay_phase = replay.get("phase") if isinstance(replay, Mapping) else None
        if state_phase != phase or replay_phase not in (None, phase):
            raise ValueError(
                f"run {run_id}: contradictory terminal evidence "
                f"(result {phase!r}, state {state_phase!r}, replay {replay_phase!r})"
            )
    if phase == "game_over":
        return {**result, "won": False, "ended": "game_over"}
    return result


def _validate_panel_run(
    panel: Panel,
    key: str,
    seed: str,
    basename: str,
    runs_dir: Path,
) -> tuple[RunRef, dict[str, Any]]:
    """Validate one accepted run before any output is written."""
    prefix = f"run {basename}"
    run_dir = _panel_run_path(runs_dir, panel.batch_id, key, seed, basename)
    if (run_dir / "events.enriched.jsonl").is_file():
        raise ValueError(f"{prefix}: legacy enriched events are not accepted for v2")
    result = _verify_panel_result(run_dir)

    if str(result.get("seed") or "") != seed:
        raise ValueError(f"{prefix}: seed is {result.get('seed')!r}, expected {seed!r}")
    if str(result.get("deck") or "") != "b_red":
        raise ValueError(f"{prefix}: deck must be 'b_red'")
    stake = result.get("stake")
    if isinstance(stake, bool) or not isinstance(stake, int) or stake != 1:
        raise ValueError(f"{prefix}: stake must be 1")
    if result.get("ended") not in PANEL_ENDINGS:
        raise ValueError(f"{prefix}: unexpected ending {result.get('ended')!r}")
    transcript = _transcript(run_dir)
    if transcript.get("client") != "pi":
        raise ValueError(f"{prefix}: transcript client must be 'pi'")
    if transcript.get("error"):
        if not is_verified_wrap_up(transcript, result, _live_events(run_dir)):
            raise ValueError(f"{prefix}: transcript records an agent error")
    return (
        RunRef(
            run_id=basename,
            run_dir=run_dir,
            label=f"{panel.batch_id}-{key}",
            seed=seed,
        ),
        result,
    )


def _read_panel_key_list(panel: Panel, key: str) -> tuple[Path, list[str]]:
    key_path = panel.path.parent / f"{key}.json"
    if not key_path.is_file():
        raise ValueError(f"missing panel run list: {key_path}")
    try:
        values = json.loads(key_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ValueError(f"cannot read panel run list {key_path}: {exc}") from exc
    if not isinstance(values, list) or not all(
        isinstance(value, str) for value in values
    ):
        raise ValueError(f"{key_path}: must be a JSON array of run directories")
    return key_path, values


def _resolve_panel_key_runs(
    panel: Panel,
    key: str,
    key_path: Path,
    values: Sequence[str],
    runs_dir: Path,
    *,
    expected: int,
) -> list[tuple[RunRef, dict[str, Any]]]:
    if len(values) != expected:
        raise ValueError(f"{key_path}: expected {expected} ordered run directories")
    seeds = panel.seeds
    seen: set[Path] = set()
    panel_runs: list[tuple[RunRef, dict[str, Any]]] = []
    for index, value in enumerate(values):
        if (
            not isinstance(value, str)
            or not _SAFE_NAME.fullmatch(value)
            or value in (".", "..")
        ):
            raise ValueError(f"{key_path}[{index}]: unsafe run directory basename")
        ref, result = _validate_panel_run(panel, key, seeds[index], value, runs_dir)
        resolved = ref.run_dir.resolve()
        if resolved in seen:
            raise ValueError(f"duplicate run directory in panel: {value}")
        seen.add(resolved)
        panel_runs.append((ref, result))
    return panel_runs


def resolve_panel_runs(
    panel: Panel, runs_dir: Path
) -> list[list[tuple[RunRef, dict[str, Any]]]]:
    """Resolve and validate every sibling ``KEY.json`` in panel order."""
    runs_dir = Path(runs_dir)
    if not runs_dir.is_dir():
        raise NotADirectoryError(f"runs directory does not exist: {runs_dir}")
    seen_runs: set[Path] = set()
    grouped: list[list[tuple[RunRef, dict[str, Any]]]] = []
    for key in panel.models:
        key_path, values = _read_panel_key_list(panel, key)
        panel_runs = _resolve_panel_key_runs(
            panel, key, key_path, values, runs_dir, expected=PANEL_RUNS_PER_MODEL
        )
        for ref, _ in panel_runs:
            resolved = ref.run_dir.resolve()
            if resolved in seen_runs:
                raise ValueError(f"duplicate run directory in panel: {ref.run_id}")
            seen_runs.add(resolved)
        grouped.append(panel_runs)
    return grouped


def _wall_time(run_dir: Path, events: Sequence[Mapping[str, Any]]) -> float:
    path = run_dir / "result.json"
    if path.is_file():
        try:
            value = _read_json(path).get("wall_time_seconds")
            if isinstance(value, (int, float)):
                return round(float(value), 3)
        except (OSError, ValueError):
            pass
    stamps: list[datetime] = []
    for event in events:
        stamp = event.get("ts")
        if not isinstance(stamp, str):
            continue
        try:
            stamps.append(datetime.fromisoformat(stamp.replace("Z", "+00:00")))
        except ValueError:
            continue
    if len(stamps) >= 2:
        return round((max(stamps) - min(stamps)).total_seconds(), 3)
    return 0.0


def _depth_from_result(result: Mapping[str, Any]) -> int:
    if result.get("won"):
        return 9
    return max(0, _int(result.get("max_ante")))


def _final_board(
    events: Sequence[Mapping[str, Any]], result: Mapping[str, Any]
) -> dict[str, Any]:
    last_replay: dict[str, Any] | None = None
    for event in events:
        replay = event.get("replay")
        if isinstance(replay, dict):
            last_replay = replay
    if last_replay is None:
        return {"jokers": [], "hand_levels": {}, "vouchers": [], "dollars": _int(result.get("dollars"))}
    jokers = [
        str(joker.get("name") or joker.get("key"))
        for joker in last_replay.get("jokers") or []
        if isinstance(joker, dict) and (joker.get("name") or joker.get("key"))
    ]
    vouchers = [
        voucher
        if isinstance(voucher, str)
        else str(voucher.get("name") or voucher.get("key"))
        for voucher in last_replay.get("vouchers") or []
        if (isinstance(voucher, str) and voucher)
        or (isinstance(voucher, dict) and (voucher.get("name") or voucher.get("key")))
    ]
    levels = {
        str(hand): _int(level)
        for hand, level in (last_replay.get("hand_levels") or {}).items()
    }
    return {
        "jokers": jokers,
        "hand_levels": levels,
        "vouchers": vouchers,
        "dollars": _int(last_replay.get("dollars", result.get("dollars"))),
    }


def _build_changes(events: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    changes: list[dict[str, Any]] = []
    previous_jokers: dict[str, str] = {}
    previous_vouchers: set[str] = set()
    previous_levels: dict[str, int] = {}
    for event in events:
        replay = event.get("replay")
        if not isinstance(replay, dict):
            continue
        jokers = {
            str(joker.get("key") or joker.get("name")): str(joker.get("name") or joker.get("key"))
            for joker in replay.get("jokers") or []
            if isinstance(joker, dict) and (joker.get("key") or joker.get("name"))
        }
        vouchers = {
            str(voucher.get("key") or voucher.get("name")): str(
                voucher.get("name") or voucher.get("key")
            )
            for voucher in replay.get("vouchers") or []
            if isinstance(voucher, dict) and (voucher.get("key") or voucher.get("name"))
        }
        levels = {
            str(hand): _int(level)
            for hand, level in (replay.get("hand_levels") or {}).items()
        }
        added_jokers = [
            name for key, name in jokers.items() if key not in previous_jokers
        ]
        removed_jokers = [
            name for key, name in previous_jokers.items() if key not in jokers
        ]
        added_vouchers = [
            name for key, name in vouchers.items() if key not in previous_vouchers
        ]
        level_changes = {
            hand: level
            for hand, level in levels.items()
            if previous_levels.get(hand) != level
        }
        if added_jokers or removed_jokers or added_vouchers or level_changes:
            state = event.get("state") if isinstance(event.get("state"), dict) else {}
            changes.append(
                {
                    "seq": _int(event.get("seq")),
                    "ante": _int(state.get("ante")),
                    "round": _int(state.get("round")),
                    "added_jokers": added_jokers,
                    "removed_jokers": removed_jokers,
                    "added_vouchers": added_vouchers,
                    "hand_levels": level_changes,
                }
            )
        previous_jokers = jokers
        previous_vouchers = set(vouchers)
        previous_levels = levels
    return changes


_RANK_LABELS = {
    "a": "A",
    "ace": "A",
    "k": "K",
    "king": "K",
    "q": "Q",
    "queen": "Q",
    "j": "J",
    "jack": "J",
    "10": "10",
    "t": "10",
    **{str(rank): str(rank) for rank in range(2, 10)},
}
_SUIT_LABELS = {
    "s": "S",
    "spade": "S",
    "spades": "S",
    "h": "H",
    "heart": "H",
    "hearts": "H",
    "c": "C",
    "club": "C",
    "clubs": "C",
    "d": "D",
    "diamond": "D",
    "diamonds": "D",
}


def _text(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _number(value: Any) -> int | float | None:
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return value
    return None


def _whole(value: Any) -> int | None:
    number = _number(value)
    return int(number) if number is not None else None


def _compact_card(card: Mapping[str, Any]) -> dict[str, Any]:
    """One playing card, stripped of its non-deterministic view id."""
    face_down = bool(card.get("face_down"))
    rank = None if face_down else _RANK_LABELS.get(str(card.get("rank") or "").strip().lower())
    suit = _SUIT_LABELS.get(str(card.get("suit") or "").strip().lower())
    entry: dict[str, Any] = {"r": rank or "?", "s": suit or "?"}
    key = _text(card.get("key"))
    if key and key != "c_base":
        entry["e"] = key
    for source, target in (("edition", "ed"), ("seal", "sl")):
        value = _text(card.get(source))
        if value:
            entry[target] = value
    if card.get("debuff"):
        entry["d"] = True
    if face_down:
        entry["f"] = True
    return entry


def _compact_named(item: Any, *, cost: bool = False) -> dict[str, Any] | None:
    """One joker, consumable, or shop offer as key/name plus optional extras."""
    if isinstance(item, str):
        label = _text(item)
        return {"k": label, "n": label} if label else None
    if not isinstance(item, Mapping):
        return None
    key = _text(item.get("key"))
    name = _text(item.get("name"))
    if not key and not name:
        return None
    entry: dict[str, Any] = {"k": key or name, "n": name or key}
    if cost:
        amount = _whole(item.get("cost"))
        if amount is not None:
            entry["cost"] = amount
    edition = _text(item.get("edition"))
    if edition:
        entry["ed"] = edition
    return entry


def _compact_shop(replay: Mapping[str, Any], phase: Any) -> dict[str, list[dict[str, Any]]] | None:
    shop = replay.get("shop")
    if phase != "shop" or not isinstance(shop, Mapping):
        return None
    cards = shop.get("jokers")
    if not isinstance(cards, list) or not cards:
        cards = shop.get("cards")
    compact: dict[str, list[dict[str, Any]]] = {}
    for key, offers in (
        ("cards", cards),
        ("boosters", shop.get("boosters")),
        ("vouchers", shop.get("vouchers")),
    ):
        if not isinstance(offers, list):
            continue
        items = [
            item
            for item in (_compact_named(offer, cost=True) for offer in offers)
            if item is not None
        ]
        if items:
            compact[key] = items
    return compact or None


def _compact_tags(value: Any) -> list[str] | None:
    if not isinstance(value, list):
        return None
    tags: list[str] = []
    for tag in value:
        if isinstance(tag, Mapping):
            label = _text(tag.get("name")) or _text(tag.get("key"))
        else:
            label = _text(tag)
        if label:
            tags.append(label)
    return tags or None


def _timeline(events: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    timeline: list[dict[str, Any]] = []
    for event in events:
        if event.get("kind") != "tool":
            continue
        state = event.get("state") if isinstance(event.get("state"), dict) else {}
        replay = event.get("replay") if isinstance(event.get("replay"), dict) else {}
        score = state.get("last_score")
        if not isinstance(score, dict):
            score = {}
        replay_score = replay.get("last_score")
        if not isinstance(replay_score, dict):
            replay_score = {}
        blind = replay.get("blind")
        if not isinstance(blind, dict):
            blind = {}
        replay_hand = replay.get("hand")
        hand = [
            _compact_card(card)
            for card in (replay_hand if isinstance(replay_hand, list) else [])
            if isinstance(card, dict)
        ]
        replay_jokers = replay.get("jokers")
        jokers = [
            item
            for item in (
                _compact_named(joker)
                for joker in (replay_jokers if isinstance(replay_jokers, list) else [])
            )
            if item is not None
        ]
        replay_consumables = replay.get("consumables")
        consumables = [
            item
            for item in (
                _compact_named(consumable)
                for consumable in (
                    replay_consumables if isinstance(replay_consumables, list) else []
                )
            )
            if item is not None
        ]
        pre = replay.get("pre")
        played: list[str] = []
        if isinstance(pre, dict) and isinstance(pre.get("played_labels"), list):
            played = [
                label.strip()
                for label in pre["played_labels"]
                if isinstance(label, str) and label.strip()
            ]
        entry: dict[str, Any] = {
            "seq": _int(event.get("seq")),
            "name": str(event.get("name") or ""),
            "ok": bool(event.get("ok")),
            "ante": _int(state.get("ante")),
            "round": _int(state.get("round")),
            "phase": state.get("phase"),
            "dollars": _int(state.get("dollars")),
            "score_total": score.get("total"),
            "hand_type": score.get("hand_type"),
        }
        blind_target = _whole(blind.get("chips"))
        if blind_target is None:
            blind_target = _whole(state.get("blind_target"))
        score_chips = _number(replay_score.get("chips"))
        if score_chips is None:
            score_chips = _number(score.get("chips"))
        score_mult = _number(replay_score.get("mult"))
        if score_mult is None:
            score_mult = _number(score.get("mult"))
        optional = {
            "blind_key": _text(blind.get("key")) or _text(state.get("blind")),
            "blind_name": _text(blind.get("name")),
            "blind_target": blind_target,
            "round_chips": _whole(state.get("chips")),
            "score_chips": score_chips,
            "score_mult": score_mult,
            "played": played,
            "hand": hand,
            "jokers": jokers,
            "consumables": consumables,
            "shop": _compact_shop(replay, state.get("phase")),
            "tags": _compact_tags(replay.get("tags")),
        }
        for key, value in optional.items():
            if value is not None and value != [] and value != {}:
                entry[key] = value
        timeline.append(entry)
    return timeline


def _tool_counts(events: Sequence[Mapping[str, Any]]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for event in events:
        if event.get("kind") != "tool":
            continue
        name = str(event.get("name") or "")
        counts[name] = counts.get(name, 0) + 1
    return counts


def build_run_record(
    ref: RunRef,
    key: str,
    evaluated: Mapping[str, Any] | None,
    scored_run: Mapping[str, Any] | None,
    *,
    standard: str = STANDARD,
    result: Mapping[str, Any] | None = None,
    events: Sequence[Mapping[str, Any]] | None = None,
    verified: bool | None = None,
) -> dict[str, Any]:
    result = dict(result) if result is not None else read_result(ref.run_dir)
    events = list(events) if events is not None else _events_for(ref.run_dir)
    scored = evaluated is not None if verified is None else verified
    depth = (
        int(scored_run["depth"])
        if scored_run is not None
        else _depth_from_result(result)
    )
    record = {
        "schema_version": RUN_SCHEMA,
        "standard": standard,
        "run_id": ref.run_id,
        "model_key": key,
        "seed": str(result.get("seed") or ref.seed),
        "scored": scored,
        "replay_verified": scored,
        "outcome": {
            "won": bool(result.get("won")),
            "ending": result.get("ended") or result.get("phase"),
            "max_ante": _int(result.get("max_ante")),
            "depth": depth,
            "rounds_played": _int(result.get("rounds_played")),
            "best_hand": _int(result.get("best_hand")),
            "best_hand_type": result.get("best_hand_name"),
            "dollars": _int(result.get("dollars")),
            "tool_calls": _int(result.get("tool_calls")),
            "invalid_tool_calls": _int(result.get("invalid_tool_calls")),
            "wall_time_seconds": _wall_time(ref.run_dir, events),
        },
        "usage": extract_usage(ref.run_dir),
        "score": float(scored_run["score"]) if scored_run is not None else None,
        "axes": (
            {axis: round(float(value), 4) for axis, value in scored_run["axes"].items()}
            if scored_run is not None
            else None
        ),
        "final_board": _final_board(events, result),
        "build_changes": _build_changes(events),
        "tool_counts": _tool_counts(events),
        "timeline": _timeline(events),
    }
    return record


def _serialize(record: Mapping[str, Any]) -> str:
    return json.dumps(record, ensure_ascii=False, indent=1) + "\n"


def _drop_timeline_fields(record: dict[str, Any], fields: Sequence[str]) -> bool:
    removed = False
    for event in record["timeline"]:
        if not isinstance(event, dict):
            continue
        for field in fields:
            if field in event:
                del event[field]
                removed = True
    return removed


def _is_ante_eight_select(event: Any) -> bool:
    """True for a select-blind frame scoring needs for final-boss detection."""
    if not isinstance(event, Mapping) or event.get("name") != "balatro_select_blind":
        return False
    try:
        return int(event.get("ante") or 0) == 8
    except (TypeError, ValueError):
        return False


def _event_seq(event: Mapping[str, Any]) -> int:
    try:
        return int(event.get("seq") or 0)
    except (TypeError, ValueError):
        return 0


def _fit_run_record(record: dict[str, Any]) -> str:
    text = _serialize(record)
    for fields in (("shop",), ("hand",), ("jokers", "consumables")):
        if len(text.encode("utf-8")) <= MAX_RUN_BYTES:
            break
        if _drop_timeline_fields(record, fields):
            text = _serialize(record)
    while len(text.encode("utf-8")) > MAX_RUN_BYTES and record["timeline"]:
        timeline = record["timeline"]
        protected = [event for event in timeline if _is_ante_eight_select(event)]
        others = [event for event in timeline if not _is_ante_eight_select(event)]
        if len(others) > 50:
            others = others[-max(50, len(others) // 2):]
        else:
            others = []
        trimmed = sorted(protected + others, key=_event_seq)
        if len(trimmed) == len(timeline):
            # Only protected frames remain. Keep the last final-boss selection
            # when that is enough to stay under the cap.
            keep = protected[-1:]
            if keep and len(keep) < len(timeline):
                record["timeline"] = keep
                text = _serialize(record)
                if len(text.encode("utf-8")) <= MAX_RUN_BYTES:
                    break
            record["timeline"] = []
            text = _serialize(record)
            break
        record["timeline"] = trimmed
        text = _serialize(record)
    while len(text.encode("utf-8")) > MAX_RUN_BYTES and record["build_changes"]:
        changes = record["build_changes"]
        record["build_changes"] = changes[len(changes) // 2:] if len(changes) > 1 else []
        text = _serialize(record)
    if len(text.encode("utf-8")) > MAX_RUN_BYTES:
        raise ValueError(f"run record for {record['run_id']} exceeds {MAX_RUN_BYTES} bytes")
    return text


def _privacy_violations(value: Any, path: str = "$") -> list[str]:
    violations: list[str] = []
    if isinstance(value, dict):
        for key, item in value.items():
            if str(key) in FORBIDDEN_KEYS:
                violations.append(f"{path}.{key}: forbidden key")
            for needle in FORBIDDEN_STRINGS:
                if needle in str(key):
                    violations.append(f"{path}.{key}: forbidden string in key")
            violations.extend(_privacy_violations(item, f"{path}.{key}"))
    elif isinstance(value, list):
        for index, item in enumerate(value):
            violations.extend(_privacy_violations(item, f"{path}[{index}]"))
    elif isinstance(value, str):
        for needle in FORBIDDEN_STRINGS:
            if needle in value:
                violations.append(f"{path}: forbidden string {needle!r}")
    return violations


def assert_public(record: Mapping[str, Any], where: str) -> None:
    violations = _privacy_violations(record)
    if violations:
        raise ValueError(f"refusing to publish {where}: {violations[0]}")


def _write_json(path: Path, data: Mapping[str, Any], where: str) -> None:
    assert_public(data, where)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def learning_diagnostic(runs: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """Cross-run learning signal for one model, ordered by run id.

    Runs are scored chronologically by ``run_id``. The early half and late half
    are averaged separately, so a model that accumulates useful notes across a
    sequential seed panel shows a positive delta and one that degrades shows a
    negative delta.
    """
    scored = sorted(
        (run for run in runs if run.get("score") is not None),
        key=lambda run: str(run.get("run_id") or ""),
    )
    scores = [float(run["score"]) for run in scored]
    if not scores:
        early = late = 0.0
    elif len(scores) == 1:
        early = late = round(scores[0], 1)
    else:
        mid = len(scores) // 2
        early = round(sum(scores[:mid]) / mid, 1)
        late = round(sum(scores[mid:]) / (len(scores) - mid), 1)
    delta = round(late - early, 1)
    if delta == 0:
        delta = 0.0
    return {
        "scored_count": len(scores),
        "early_mean": early,
        "late_mean": late,
        "delta": delta,
        "run_scores": [
            {
                "run_id": str(run["run_id"]),
                "seed": str(run.get("seed") or ""),
                "score": round(float(run["score"]), 1),
                "max_ante": int(run.get("max_ante") or 0),
                "won": bool(run.get("won")),
            }
            for run in scored
        ],
    }


def _half_up(value: float, places: int = 1) -> float:
    quantum = Decimal(1).scaleb(-places)
    return float(Decimal(str(value)).quantize(quantum, rounding=ROUND_HALF_UP))


def _v2_learning_diagnostic(records: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """Panel-order learning signal from unrounded v2 run scores.

    ``run_scores`` keep the published one-decimal scores. The half means and
    their delta come from the unrounded ``run_score`` values so a one-decimal
    display never shifts the learning signal.
    """
    scored = [record for record in records if record.get("score") is not None]
    if not scored:
        return {
            "scored_count": 0,
            "early_mean": 0.0,
            "late_mean": 0.0,
            "delta": 0.0,
            "run_scores": [],
        }
    unrounded = [
        run_score_v2(int(record["outcome"]["max_ante"]), bool(record["outcome"]["won"]))
        for record in scored
    ]
    mid = len(unrounded) // 2
    if mid == 0:
        early_raw = late_raw = unrounded[0]
    else:
        early_raw = fsum(unrounded[:mid]) / mid
        late_raw = fsum(unrounded[mid:]) / (len(unrounded) - mid)
    delta = _half_up(late_raw - early_raw, 1)
    if delta == 0:
        delta = 0.0
    return {
        "scored_count": len(scored),
        "early_mean": _half_up(early_raw, 1),
        "late_mean": _half_up(late_raw, 1),
        "delta": delta,
        "run_scores": [
            {
                "run_id": str(record["run_id"]),
                "seed": str(record.get("seed") or ""),
                "score": _half_up(float(record["score"]), 1),
                "max_ante": int(record["outcome"]["max_ante"]),
                "won": bool(record["outcome"]["won"]),
            }
            for record in scored
        ],
    }


def _build_model(
    refs: Sequence[RunRef],
    meta: Mapping[str, str],
    batch_id: str,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    evaluated: list[tuple[RunRef, dict[str, Any]]] = []
    skipped: list[RunRef] = []
    for ref in refs:
        evaluated_run = evaluate_run(ref.run_dir)
        if evaluated_run is None:
            skipped.append(ref)
        else:
            evaluated.append((ref, evaluated_run))

    if not evaluated:
        names = ", ".join(ref.run_id for ref in skipped[:3])
        raise ValueError(
            f"model {meta['key']!r} has no replay-verified runs ({names}); "
            "enrich them with balatro_bench.replay before publishing"
        )

    aggregate = score_model([run for _, run in evaluated])
    run_records: list[dict[str, Any]] = []
    summaries: list[dict[str, Any]] = []
    learning_runs: list[dict[str, Any]] = []
    usage = {
        "input": 0,
        "output": 0,
        "reasoning": 0,
        "cache_read": 0,
        "cache_write": 0,
        "total": 0,
    }
    wall_time = 0.0

    for (ref, _), scored_run in zip(evaluated, aggregate["runs"]):
        record = build_run_record(ref, meta["key"], True, scored_run)
        run_records.append(record)
        summaries.append(
            {
                "run_id": ref.run_id,
                "seed": record["seed"],
                "score": record["score"],
                "depth": record["outcome"]["depth"],
                "won": record["outcome"]["won"],
                "scored": True,
                "replay_verified": True,
            }
        )
        learning_runs.append(
            {
                "run_id": ref.run_id,
                "seed": record["seed"],
                "score": scored_run["score"],
                "max_ante": scored_run["max_ante"],
                "won": scored_run["won"],
            }
        )
    for ref in skipped:
        record = build_run_record(ref, meta["key"], None, None)
        run_records.append(record)
        summaries.append(
            {
                "run_id": ref.run_id,
                "seed": record["seed"],
                "score": None,
                "depth": record["outcome"]["depth"],
                "won": record["outcome"]["won"],
                "scored": False,
                "replay_verified": False,
            }
        )

    for record in run_records:
        for key, value in record["usage"].items():
            usage[key] = usage.get(key, 0) + int(value)
        wall_time += float(record["outcome"]["wall_time_seconds"])

    summaries.sort(key=lambda item: item["run_id"])
    scored_values = [run for _, run in evaluated]
    wins = sum(1 for run in scored_values if run["won"])
    best_run = max(scored_values, key=lambda run: run["best_hand"])
    tool_calls = sum(run["tool_calls"] for run in scored_values)
    invalid_calls = sum(run["invalid_tool_calls"] for run in scored_values)
    model = {
        "schema_version": MODEL_SCHEMA,
        "standard": STANDARD,
        "key": meta["key"],
        "name": meta["name"],
        "provider": meta["provider"],
        "model_id": meta["model_id"],
        "score": aggregate["score"],
        "group_scores": aggregate["group_scores"],
        "axes_mean": {
            axis: round(value, 4) for axis, value in aggregate["axes_mean"].items()
        },
        "radar": {key: round(value, 4) for key, value in aggregate["radar"].items()},
        "runs_total": len(refs),
        "runs_scored": len(evaluated),
        "wins": wins,
        "win_rate": round(wins / len(evaluated), 4),
        "mean_ante": round(
            sum(run["max_ante"] for run in scored_values) / len(scored_values), 3
        ),
        "max_ante": max(run["max_ante"] for run in scored_values),
        "worst_depth": min(run["depth"] for run in scored_values),
        "best_hand": best_run["best_hand"],
        "best_hand_type": best_run["best_hand_type"],
        "invalid_rate": round(invalid_calls / tool_calls, 4) if tool_calls else 0.0,
        "usage": usage,
        "wall_time_seconds": round(wall_time, 3),
        "skipped": sorted(ref.run_id for ref in skipped),
        "runs": summaries,
        "learning": learning_diagnostic(learning_runs),
        "batch_ids": [batch_id],
    }
    return model, run_records


def _build_v2_model(
    key: str,
    meta: Mapping[str, str],
    batch_id: str,
    items: Sequence[tuple[RunRef, Mapping[str, float], dict[str, Any]]],
) -> dict[str, Any]:
    """One v2 model record from panel-ordered, already-fitted run records."""
    records = [record for _, _, record in items]
    summary = summarize_v2(records, sequence_length=PANEL_SEQUENCE_LENGTH)
    usage = {
        "input": 0,
        "output": 0,
        "reasoning": 0,
        "cache_read": 0,
        "cache_write": 0,
        "total": 0,
    }
    wall_time = 0.0
    for _, _, record in items:
        for name, value in record["usage"].items():
            usage[name] = usage.get(name, 0) + int(value)
        wall_time += float(record["outcome"]["wall_time_seconds"])

    runs: list[dict[str, Any]] = []
    for ref, _, record in items:
        outcome = record["outcome"]
        runs.append(
            {
                "run_id": ref.run_id,
                "seed": record["seed"],
                "score": record["score"],
                "depth": outcome["depth"],
                "won": outcome["won"],
                "scored": True,
                "replay_verified": True,
            }
        )

    wins = sum(1 for record in records if record["outcome"]["won"])
    ante_values = [
        8
        if record["outcome"]["won"]
        else min(8, int(record["outcome"]["max_ante"]))
        for record in records
    ]
    tool_calls = sum(int(record["outcome"]["tool_calls"]) for _, _, record in items)
    invalid_calls = sum(
        int(record["outcome"]["invalid_tool_calls"]) for _, _, record in items
    )
    best_run = max(
        (record for _, _, record in items),
        key=lambda record: int(record["outcome"]["best_hand"]),
    )
    radar = {
        name: round(
            sum(float(values.get(name, 0.0)) for _, values, _ in items)
            / len(items),
            4,
        )
        for name in RADAR_KEYS
    }
    model = {
        "schema_version": MODEL_SCHEMA,
        "standard": STANDARD_V2,
        "key": key,
        "name": meta["name"],
        "provider": meta["provider"],
        "model_id": meta["model_id"],
        "score": summary["score"],
        "diagnostics": summary["diagnostics"],
        "group_scores": {},
        "axes_mean": {},
        "radar": radar,
        "runs_total": len(items),
        "runs_scored": len(items),
        "wins": wins,
        "win_rate": round(wins / len(items), 4),
        "mean_ante": round(sum(ante_values) / len(ante_values), 3),
        "max_ante": max(int(record["outcome"]["max_ante"]) for record in records),
        "worst_depth": min(int(record["outcome"]["depth"]) for record in records),
        "best_hand": int(best_run["outcome"]["best_hand"]),
        "best_hand_type": best_run["outcome"]["best_hand_type"],
        "invalid_rate": (
            round(invalid_calls / tool_calls, 4) if tool_calls else 0.0
        ),
        "usage": usage,
        "wall_time_seconds": round(wall_time, 3),
        "skipped": [],
        "runs": runs,
        "learning": _v2_learning_diagnostic(records),
        "batch_ids": [batch_id],
    }
    if len(items) < PANEL_RUNS_PER_MODEL:
        model["provisional"] = True
    return model


def _check_v2_output(out: Path, batch_id: str) -> None:
    """A v2 bundle may only start empty at results/v1/batches/<batch_id>."""
    out = Path(out)
    if out.parts[-4:] != ("results", "v1", "batches", batch_id):
        raise ValueError(
            f"v2 output must be results/v1/batches/{batch_id}, got {out}"
        )
    if out.exists():
        if not out.is_dir():
            raise ValueError(f"v2 output is not a directory: {out}")
        if any(out.iterdir()):
            raise ValueError(f"v2 output directory must be empty: {out}")


def _prepare_v2_model_items(
    public_key: str,
    entries: Sequence[tuple[RunRef, Mapping[str, Any]]],
) -> tuple[
    list[tuple[RunRef, Mapping[str, float], dict[str, Any]]],
    dict[str, str],
]:
    items: list[tuple[RunRef, Mapping[str, float], dict[str, Any]]] = []
    texts: dict[str, str] = {}
    for ref, raw_result in entries:
        events = _live_events(ref.run_dir)
        verified_result = _settle_verified_verdict(ref.run_id, raw_result, events)
        record = build_run_record(
            ref,
            public_key,
            None,
            None,
            standard=STANDARD_V2,
            result=verified_result,
            events=events,
            verified=True,
        )
        if int(record["usage"].get("total") or 0) <= 0:
            raise ValueError(f"run {ref.run_id}: token usage must be positive")
        won = bool(verified_result["won"])
        record["score"] = _half_up(
            run_score_v2(int(verified_result["max_ante"]), won), 1
        )
        text = _fit_run_record(record)
        assert_public(record, f"run {ref.run_id}")
        if ref.run_id in texts:
            raise ValueError(f"duplicate run id across models: {ref.run_id}")
        texts[ref.run_id] = text
        items.append(
            (ref, radar_scores(radar_metrics(events, verified_result)), record)
        )
    return items, texts


def publish_v2_panel(
    panel_path: Path,
    *,
    runs_dir: Path = Path("runs"),
    out: Path | None = None,
    source_commit: str | None = None,
    model_meta: Mapping[str, Mapping[str, str]] | None = None,
    generated_at: datetime | None = None,
) -> dict[str, Any]:
    """Publish one complete v2 panel as an independent, immutable bundle."""
    panel = load_panel(Path(panel_path))
    if not isinstance(source_commit, str) or not source_commit.strip():
        raise ValueError("a v2 panel needs an explicit tested --source-commit")
    commit = source_commit.strip()
    destination = (
        Path(out)
        if out is not None
        else Path("results/v1/batches") / panel.batch_id
    )
    _check_v2_output(destination, panel.batch_id)
    metas = {
        key: resolve_public_model_meta(key, model_meta) for key in panel.models
    }
    grouped = resolve_panel_runs(panel, Path(runs_dir))

    now = generated_at or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    stamp = now.astimezone(timezone.utc).isoformat(timespec="seconds").replace(
        "+00:00", "Z"
    )

    prepared: dict[str, list[tuple[RunRef, Mapping[str, float], dict[str, Any]]]] = {}
    texts: dict[str, str] = {}
    for key, panel_runs in zip(panel.models, grouped):
        items, model_texts = _prepare_v2_model_items(key, panel_runs)
        for run_id, text in model_texts.items():
            if run_id in texts:
                raise ValueError(f"duplicate run id across models: {run_id}")
            texts[run_id] = text
        prepared[key] = items

    models: dict[str, dict[str, Any]] = {}
    for key in panel.models:
        models[key] = _build_v2_model(
            key, metas[key], panel.batch_id, prepared[key]
        )

    batch_runs = [
        ref.run_id for key in panel.models for ref, _, _ in prepared[key]
    ]
    ordered_models = sorted(
        models.values(), key=lambda item: (-float(item["score"]), str(item["key"]))
    )
    leaderboard = {
        "schema_version": LEADERBOARD_SCHEMA,
        "standard": STANDARD_V2,
        "generated_at": stamp,
        "models": [
            _leaderboard_entry(model, diagnostics=True) for model in ordered_models
        ],
    }
    batch = {
        "id": panel.batch_id,
        "generated_at": stamp,
        "source_commit": commit,
        "models": list(panel.models),
        "runs": batch_runs,
        "runs_total": len(batch_runs),
        "runs_scored": len(batch_runs),
    }
    manifest = {
        "schema_version": RESULTS_SCHEMA,
        "standard": STANDARD_V2,
        "standard_name": STANDARD_NAME_V2,
        "generated_at": stamp,
        "source_commit": commit,
        "seeds": panel.seeds,
        "deck": "b_red",
        "stake": 1,
        "client": "pi",
        "clients": ["pi"],
        "groups": {},
        "axes": {},
        "sequences": [list(sequence) for sequence in panel.sequences],
        "pi_version": panel.pi_version,
        "thinking": panel.thinking,
        "max_steps": panel.max_steps,
        "history": True,
        "batches": [batch],
    }

    for key, model in models.items():
        assert_public(model, f"model {key}")
    assert_public(leaderboard, "leaderboard")
    assert_public(manifest, "manifest")
    _check_v2_output(destination, panel.batch_id)
    destination.mkdir(parents=True, exist_ok=True)
    runs_out = destination / "runs"
    models_out = destination / "models"
    runs_out.mkdir(parents=True, exist_ok=True)
    models_out.mkdir(parents=True, exist_ok=True)
    for run_id in batch_runs:
        (runs_out / f"{run_id}.json").write_text(texts[run_id], encoding="utf-8")
    for key in panel.models:
        _write_json(models_out / f"{key}.json", models[key], f"model {key}")
    _write_json(destination / "leaderboard.json", leaderboard, "leaderboard")
    _write_json(destination / "manifest.json", manifest, "manifest")

    return {
        "out": str(destination),
        "batch_id": panel.batch_id,
        "models": list(panel.models),
        "published_models": list(panel.models),
        "runs_total": len(batch_runs),
        "runs_scored": len(batch_runs),
        "skipped": [],
        "merged": False,
        "generated_at": stamp,
    }


def _load_v2_batch(
    source: Path,
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    source = Path(source)
    if not source.is_dir():
        raise ValueError(f"append target is not a directory: {source}")
    manifest_path = source / "manifest.json"
    leaderboard_path = source / "leaderboard.json"
    if not manifest_path.is_file():
        raise ValueError(f"append target has no manifest.json: {source}")
    if not leaderboard_path.is_file():
        raise ValueError(f"append target has no leaderboard.json: {source}")
    try:
        manifest = _read_json(manifest_path)
    except (OSError, ValueError) as exc:
        raise ValueError(f"cannot read {manifest_path}: {exc}") from exc
    try:
        leaderboard = _read_json(leaderboard_path)
    except (OSError, ValueError) as exc:
        raise ValueError(f"cannot read {leaderboard_path}: {exc}") from exc
    if (
        not isinstance(manifest, dict)
        or manifest.get("schema_version") != RESULTS_SCHEMA
        or manifest.get("standard") != STANDARD_V2
    ):
        raise ValueError(f"append target is not a v2 results manifest: {source}")
    if (
        not isinstance(leaderboard, dict)
        or leaderboard.get("schema_version") != LEADERBOARD_SCHEMA
        or leaderboard.get("standard") != STANDARD_V2
    ):
        raise ValueError(f"append target is not a v2 leaderboard: {source}")
    batches = manifest.get("batches")
    if (
        not isinstance(batches, list)
        or len(batches) != 1
        or not isinstance(batches[0], dict)
    ):
        raise ValueError("a v2 batch manifest must hold exactly one batch")
    batch = batches[0]
    batch_id = batch.get("id")
    if (
        not isinstance(batch_id, str)
        or not batch_id
        or not _SAFE_NAME.fullmatch(batch_id)
        or batch_id in (".", "..")
    ):
        raise ValueError("the published batch has no valid id")
    if source.name != batch_id:
        raise ValueError(
            f"append target directory name must match batch id {batch_id!r}"
        )
    return manifest, leaderboard, batch


def publish_v2_append(
    panel_path: Path,
    *,
    append_to: Path,
    append_key: str,
    out: Path | None = None,
    source_commit: str | None = None,
    runs_dir: Path = Path("runs"),
    model_meta: Mapping[str, Mapping[str, str]] | None = None,
    generated_at: datetime | None = None,
) -> dict[str, Any]:
    """Append one provisional public model to a copy of a published v2 batch."""
    panel = load_panel(Path(panel_path))
    if len(panel.models) != 1:
        raise ValueError("an append panel must name exactly one run key")
    if (
        not isinstance(append_key, str)
        or not _SAFE_NAME.fullmatch(append_key)
        or append_key in (".", "..")
    ):
        raise ValueError("an append needs a safe public model key")
    if not isinstance(source_commit, str) or not source_commit.strip():
        raise ValueError("a v2 panel needs an explicit tested --source-commit")
    commit = source_commit.strip()
    if out is None:
        raise ValueError("an append needs an explicit --out copy path")

    source = Path(append_to)
    manifest, leaderboard, batch = _load_v2_batch(source)
    batch_id = str(batch["id"])

    if [list(sequence) for sequence in panel.sequences] != manifest.get("sequences"):
        raise ValueError("the panel sequences do not match the published batch")
    if manifest.get("seeds") != panel.seeds:
        raise ValueError("the panel seeds do not match the published batch")
    for field, expected in (
        ("deck", "b_red"),
        ("stake", 1),
        ("client", "pi"),
        ("pi_version", panel.pi_version),
        ("thinking", panel.thinking),
        ("max_steps", panel.max_steps),
        ("history", True),
    ):
        if manifest.get(field) != expected:
            raise ValueError(
                f"the published batch uses {field}={manifest.get(field)!r}, "
                f"not {expected!r}"
            )
    if (
        manifest.get("source_commit") != commit
        or batch.get("source_commit") != commit
    ):
        raise ValueError("--source-commit must match the published batch")

    models = batch.get("models")
    runs = batch.get("runs")
    if (
        not isinstance(models, list)
        or not all(isinstance(key, str) and _SAFE_NAME.fullmatch(key) for key in models)
        or len(set(models)) != len(models)
    ):
        raise ValueError("the published batch has an invalid model list")
    if (
        not isinstance(runs, list)
        or not all(isinstance(run_id, str) for run_id in runs)
        or len(set(runs)) != len(runs)
    ):
        raise ValueError("the published batch has an invalid run list")
    if batch.get("runs_total") != len(runs) or batch.get("runs_scored") != len(runs):
        raise ValueError("the published batch run counts are inconsistent")

    entries = leaderboard.get("models")
    if not isinstance(entries, list) or not all(
        isinstance(entry, dict) and isinstance(entry.get("key"), str)
        for entry in entries
    ):
        raise ValueError("the published leaderboard has an invalid model list")
    entry_by_key: dict[str, dict[str, Any]] = {}
    for entry in entries:
        key = str(entry["key"])
        if key in entry_by_key:
            raise ValueError(f"the published leaderboard repeats model {key!r}")
        entry_by_key[key] = entry
    if set(entry_by_key) != set(models):
        raise ValueError("the published leaderboard and batch models disagree")

    models_dir = source / "models"
    runs_dir_out = source / "runs"
    existing_models: dict[str, dict[str, Any]] = {}
    for key in models:
        path = models_dir / f"{key}.json"
        if not path.is_file():
            raise ValueError(f"the published batch is missing model {key!r}")
        existing_models[key] = _read_json(path)
    published_run_ids = (
        {path.stem for path in runs_dir_out.glob("*.json")}
        if runs_dir_out.is_dir()
        else set()
    )
    missing = [run_id for run_id in runs if run_id not in published_run_ids]
    if missing:
        raise ValueError(f"the published batch is missing run record: {missing[0]}")

    source_key = panel.models[0]
    key_path, values = _read_panel_key_list(panel, source_key)
    count = len(values)
    if (
        count < PANEL_SEQUENCE_LENGTH
        or count > PANEL_RUNS_PER_MODEL
        or count % PANEL_SEQUENCE_LENGTH
    ):
        raise ValueError(
            f"{key_path}: accepted runs must cover complete "
            f"{PANEL_SEQUENCE_LENGTH}-game sequences, got {count}"
        )
    runs_dir = Path(runs_dir)
    if not runs_dir.is_dir():
        raise NotADirectoryError(f"runs directory does not exist: {runs_dir}")
    panel_runs = _resolve_panel_key_runs(
        panel, source_key, key_path, values, runs_dir, expected=count
    )

    meta = resolve_public_model_meta(append_key, model_meta)
    existing_model = existing_models.get(append_key)
    existing_entry = entry_by_key.get(append_key)
    published_prefix = 0
    published_prefix_runs: list[Any] = []
    prefix_ids: list[str] = []
    if existing_model is None:
        if append_key in models or existing_entry is not None:
            raise ValueError(
                f"the published batch is inconsistent for model {append_key!r}"
            )
    else:
        if append_key not in models or existing_entry is None:
            raise ValueError(
                f"the published batch is inconsistent for model {append_key!r}"
            )
        total = existing_model.get("runs_total")
        if (
            not isinstance(total, int)
            or isinstance(total, bool)
            or total <= 0
            or total % PANEL_SEQUENCE_LENGTH
        ):
            raise ValueError(
                f"model {append_key!r} has an invalid published run count"
            )
        if total >= PANEL_RUNS_PER_MODEL:
            raise ValueError(
                f"model {append_key!r} is already complete with {total} runs"
            )
        if existing_model.get("provisional") is not True:
            raise ValueError(f"model {append_key!r} is not marked provisional")
        prefix_runs = existing_model.get("runs")
        if not isinstance(prefix_runs, list) or len(prefix_runs) != total:
            raise ValueError(
                f"model {append_key!r} has an invalid published run list"
            )
        if count <= total:
            raise ValueError(
                f"model {append_key!r} already has {total} runs; the accepted "
                f"panel offers {count}"
            )
        published_prefix = total
        published_prefix_runs = prefix_runs
        prefix_ids = [
            str(run.get("run_id") if isinstance(run, dict) else "")
            for run in prefix_runs
        ]
        offered_ids = [ref.run_id for ref, _ in panel_runs[:total]]
        if prefix_ids != offered_ids:
            raise ValueError(
                f"model {append_key!r}: the accepted runs do not extend the "
                "published prefix"
            )
        for field in ("name", "provider", "model_id"):
            if str(existing_model.get(field) or "") != meta[field]:
                raise ValueError(
                    f"model {append_key!r}: published {field} differs from the "
                    "requested metadata"
                )

    published_ids = set(runs) | published_run_ids
    new_refs = panel_runs[published_prefix:]
    new_run_ids = [ref.run_id for ref, _ in new_refs]
    if len(set(new_run_ids)) != len(new_run_ids):
        raise ValueError("duplicate run id in the accepted run list")
    clash = sorted(set(new_run_ids) & published_ids)
    if clash:
        raise ValueError(
            f"duplicate run id already published in the batch: {clash[0]}"
        )
    if published_prefix:
        missing_prefix = [
            run_id for run_id in prefix_ids if run_id not in published_ids
        ]
        if missing_prefix:
            raise ValueError(
                f"the published batch is missing run record: {missing_prefix[0]}"
            )

    items, texts = _prepare_v2_model_items(append_key, panel_runs)
    model = _build_v2_model(append_key, meta, batch_id, items)
    if published_prefix:
        if model["runs"][:published_prefix] != published_prefix_runs:
            raise ValueError(
                f"model {append_key!r}: recomputed prefix differs from the "
                "published run list"
            )
        for ref, _, record in items[:published_prefix]:
            run_path = runs_dir_out / f"{ref.run_id}.json"
            if not run_path.is_file() or _read_json(run_path) != record:
                raise ValueError(
                    f"model {append_key!r}: recomputed run record conflicts "
                    f"with the published prefix {ref.run_id}"
                )

    now = generated_at or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    stamp = now.astimezone(timezone.utc).isoformat(timespec="seconds").replace(
        "+00:00", "Z"
    )

    new_entry = _leaderboard_entry(model, diagnostics=True)
    new_entries = [entry for entry in entries if entry.get("key") != append_key]
    new_entries.append(new_entry)
    new_entries.sort(
        key=lambda entry: (-float(entry.get("score") or 0), str(entry.get("key")))
    )
    new_leaderboard = dict(leaderboard)
    new_leaderboard["generated_at"] = stamp
    new_leaderboard["models"] = new_entries

    new_batch = dict(batch)
    if append_key not in models:
        new_batch["models"] = list(models) + [append_key]
    new_batch["runs"] = list(runs) + new_run_ids
    new_batch["runs_total"] = len(new_batch["runs"])
    new_batch["runs_scored"] = len(new_batch["runs"])
    new_batch["generated_at"] = stamp
    new_manifest = dict(manifest)
    new_manifest["generated_at"] = stamp
    new_manifest["batches"] = [new_batch]

    destination = Path(out)
    _check_v2_output(destination, batch_id)
    if destination.resolve().is_relative_to(source.resolve()):
        raise ValueError("the append output must be a new copy of the batch")
    assert_public(model, f"model {append_key}")
    assert_public(new_leaderboard, "leaderboard")
    assert_public(new_manifest, "manifest")
    runs_out = destination / "runs"
    models_out = destination / "models"
    runs_out.mkdir(parents=True)
    models_out.mkdir()
    for run_id in runs:
        shutil.copyfile(runs_dir_out / f"{run_id}.json", runs_out / f"{run_id}.json")
    for key in models:
        if key != append_key:
            shutil.copyfile(models_dir / f"{key}.json", models_out / f"{key}.json")
    for ref, _ in new_refs:
        (runs_out / f"{ref.run_id}.json").write_text(
            texts[ref.run_id], encoding="utf-8"
        )
    _write_json(models_out / f"{append_key}.json", model, f"model {append_key}")
    _write_json(destination / "leaderboard.json", new_leaderboard, "leaderboard")
    _write_json(destination / "manifest.json", new_manifest, "manifest")

    return {
        "out": str(destination),
        "batch_id": batch_id,
        "models": list(new_batch["models"]),
        "published_models": [append_key],
        "runs_total": len(new_batch["runs"]),
        "runs_scored": len(new_batch["runs"]),
        "skipped": [],
        "merged": False,
        "appended": {
            "key": append_key,
            "runs": len(new_refs),
            "prefix": published_prefix,
            "sequences": count // PANEL_SEQUENCE_LENGTH,
            "provisional": model.get("provisional") is True,
        },
        "generated_at": stamp,
    }


def _leaderboard_entry(
    model: Mapping[str, Any], *, diagnostics: bool = False
) -> dict[str, Any]:
    fields = (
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
    )
    entry = {field: model[field] for field in fields}
    if model.get("provisional") is True:
        entry["provisional"] = True
    if diagnostics:
        entry["diagnostics"] = model["diagnostics"]
    return entry


def _load_bundle(out_dir: Path) -> tuple[dict[str, Any] | None, dict[str, dict[str, Any]], list[dict[str, Any]]]:
    manifest: dict[str, Any] | None = None
    manifest_path = out_dir / "manifest.json"
    if manifest_path.is_file():
        manifest = _read_json(manifest_path)
    models: dict[str, dict[str, Any]] = {}
    models_dir = out_dir / "models"
    if models_dir.is_dir():
        for path in sorted(models_dir.glob("*.json")):
            data = _read_json(path)
            key = str(data.get("key") or path.stem)
            models[key] = data
    batches = manifest.get("batches") if isinstance(manifest, dict) else None
    return manifest, models, list(batches or [])


def _git_commit() -> str:
    try:
        completed = subprocess.run(
            ["git", "-C", str(ROOT), "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            check=True,
        )
    except (OSError, subprocess.CalledProcessError):
        return ""
    return completed.stdout.strip()


def _common_value(refs: Sequence[RunRef], field: str) -> Any:
    values = sorted({str(read_result(ref.run_dir).get(field) or "") for ref in refs})
    if len(values) > 1:
        raise ValueError(f"selected runs mix {field} values: {values}")
    return values[0] if values else ""


def _clients(refs: Sequence[RunRef]) -> list[str]:
    clients: set[str] = set()
    for ref in refs:
        transcript = _transcript(ref.run_dir)
        client = transcript.get("client") or read_result(ref.run_dir).get("client")
        if client:
            clients.add(str(client))
    return sorted(clients)


def publish_results(
    runs_dir: Path,
    *,
    labels: Iterable[str] | str | None = None,
    since: str | None = None,
    pattern: str | None = None,
    seeds: Iterable[str] | str | None = None,
    model_meta: Mapping[str, Mapping[str, str]] | None = None,
    batch_id: str | None = None,
    out: Path | None = None,
    merge: bool = False,
    source_commit: str | None = None,
    client: str | None = None,
    generated_at: datetime | None = None,
    panel: Path | None = None,
    append_to: Path | None = None,
    append_key: str | None = None,
) -> dict[str, Any]:
    """Write a public results/v1 bundle from the selected local runs.

    With ``merge``, models already in the bundle stay untouched unless the new
    selection includes them. A selected model is rebuilt from the runs chosen
    for this batch; that is how a later batch updates one model without
    rewriting the rest of the leaderboard.

    With ``panel``, publish one complete v2 batch from a ``panel.json`` and its
    sibling ``KEY.json`` run lists. The default output is
    ``results/v1/batches/<batch_id>``; legacy selection and merge options are
    rejected.

    With ``append_to`` and ``append_key``, append one independent public model
    to a new copy of a published v2 batch from the accepted runs of a
    single-model panel. The published batch and its prefix records stay
    untouched.
    """
    if append_to is not None or append_key is not None:
        if labels or since or pattern or seeds or batch_id or merge or client:
            raise ValueError(
                "a v2 append cannot be combined with legacy selection, merge, "
                "batch-id, or client options"
            )
        if panel is None:
            raise ValueError("a v2 append needs a --panel file")
        if append_to is None or not append_key:
            raise ValueError("a v2 append needs --append-to and --append-key")
        return publish_v2_append(
            Path(panel),
            append_to=Path(append_to),
            append_key=append_key,
            out=out,
            source_commit=source_commit,
            runs_dir=Path(runs_dir),
            model_meta=model_meta,
            generated_at=generated_at,
        )
    if panel is not None:
        if labels or since or pattern or seeds or batch_id or merge or client:
            raise ValueError(
                "a v2 panel cannot be combined with legacy selection, merge, "
                "batch-id, or client options"
            )
        return publish_v2_panel(
            Path(panel),
            runs_dir=Path(runs_dir),
            out=out,
            source_commit=source_commit,
            model_meta=model_meta,
            generated_at=generated_at,
        )

    runs_dir = Path(runs_dir)
    out = Path(out) if out is not None else Path("results/v1")
    refs = discover_runs(
        runs_dir, labels=labels, since=since, pattern=pattern, seeds=seeds
    )
    if not refs:
        raise ValueError("no recorded runs matched the selection")

    for ref in refs:
        try:
            verify_recovered_archive(ref.run_dir)
        except RecoveryError as exc:
            raise ValueError(f"run {ref.run_id}: {exc}") from exc

    wanted = [label for label in _items(labels) if label]
    present = {ref.label for ref in refs}
    missing = [label for label in wanted if label not in present]
    if missing:
        raise ValueError(f"no runs found for labels: {', '.join(sorted(missing))}")

    metas: dict[str, dict[str, str]] = {}
    keys: set[str] = set()
    for label in sorted(present):
        meta = resolve_model_meta(label, model_meta)
        if meta["key"] in keys:
            raise ValueError(f"labels collide on model key {meta['key']!r}")
        keys.add(meta["key"])
        metas[label] = meta

    grouped: dict[str, list[RunRef]] = {}
    for ref in refs:
        grouped.setdefault(ref.label, []).append(ref)

    now = generated_at or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    stamp = now.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
    resolved_batch = batch_id or now.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%S.%fZ")
    commit = source_commit if source_commit is not None else _git_commit()

    old_manifest, models, old_batches = (
        _load_bundle(out) if merge else (None, {}, [])
    )

    deck = _common_value(refs, "deck")
    stake_value = _common_value(refs, "stake")
    try:
        stake = int(stake_value) if stake_value else 1
    except ValueError as exc:
        raise ValueError(f"selected runs have an invalid stake: {stake_value!r}") from exc
    clients = [client] if client else _clients(refs)

    new_models: dict[str, dict[str, Any]] = {}
    new_runs: dict[str, dict[str, Any]] = {}
    new_keys: set[str] = set()
    for label in sorted(grouped):
        meta = metas[label]
        model, run_records = _build_model(grouped[label], meta, resolved_batch)
        new_models[meta["key"]] = model
        new_keys.add(meta["key"])
        for record in run_records:
            if record["run_id"] in new_runs:
                raise ValueError(f"duplicate run id across models: {record['run_id']}")
            new_runs[record["run_id"]] = record

    if old_manifest is not None:
        old_deck = old_manifest.get("deck")
        old_stake = old_manifest.get("stake")
        if old_deck and deck and str(old_deck) != deck:
            raise ValueError(
                f"cannot merge runs on deck {deck!r} into a bundle on deck {old_deck!r}"
            )
        if old_stake is not None and stake != int(old_stake):
            raise ValueError(
                f"cannot merge runs on stake {stake} into a bundle on stake {old_stake}"
            )
        deck = deck or str(old_deck or "")
        stake = int(old_stake) if old_stake is not None else stake

    out.mkdir(parents=True, exist_ok=True)
    models_dir = out / "models"
    runs_dir_out = out / "runs"
    if merge:
        new_run_ids = set(new_runs)
        for key, old_model in models.items():
            if key in new_keys:
                continue
            overlap = {
                str(run.get("run_id"))
                for run in old_model.get("runs") or []
                if isinstance(run, dict) and run.get("run_id") in new_run_ids
            }
            if overlap:
                raise ValueError(
                    f"run ids already published under model {key!r}: {sorted(overlap)[0]}"
                )
        models = {
            key: value for key, value in models.items() if key not in new_keys
        }
        for path in sorted(runs_dir_out.glob("*.json")) if runs_dir_out.is_dir() else []:
            try:
                data = _read_json(path)
            except (OSError, ValueError):
                continue
            if str(data.get("model_key")) in new_keys:
                path.unlink()
    else:
        models = {}
        for directory in (models_dir, runs_dir_out):
            if directory.is_dir():
                shutil.rmtree(directory)
        old_batches = []
    models.update(new_models)

    for run_id, record in sorted(new_runs.items()):
        text = _fit_run_record(record)
        assert_public(record, f"run {run_id}")
        path = runs_dir_out / f"{run_id}.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    for key, model in sorted(new_models.items()):
        _write_json(models_dir / f"{key}.json", model, f"model {key}")

    referenced: set[str] = set()
    for model in models.values():
        for run in model.get("runs") or []:
            if isinstance(run, dict) and run.get("run_id"):
                referenced.add(str(run["run_id"]))
    if runs_dir_out.is_dir():
        for path in sorted(runs_dir_out.glob("*.json")):
            if path.stem not in referenced:
                path.unlink()
    for run_id in referenced:
        if not (runs_dir_out / f"{run_id}.json").is_file():
            raise ValueError(f"model references a missing run record: {run_id}")

    ordered_models = sorted(
        models.values(), key=lambda item: (-float(item.get("score") or 0), str(item["key"]))
    )
    leaderboard = {
        "schema_version": LEADERBOARD_SCHEMA,
        "standard": STANDARD,
        "generated_at": stamp,
        "models": [_leaderboard_entry(model) for model in ordered_models],
    }
    batch = {
        "id": resolved_batch,
        "generated_at": stamp,
        "source_commit": commit,
        "models": sorted(new_keys),
        "runs": sorted(new_runs),
        "runs_total": len(new_runs),
        "runs_scored": sum(1 for record in new_runs.values() if record["scored"]),
    }
    batches = [
        old for old in old_batches
        if isinstance(old, dict) and old.get("id") != resolved_batch
    ]
    batches.append(batch)

    old_seeds = old_manifest.get("seeds") if isinstance(old_manifest, dict) else []
    old_clients = old_manifest.get("clients") if isinstance(old_manifest, dict) else []
    if not isinstance(old_seeds, list):
        old_seeds = []
    if not isinstance(old_clients, list):
        old_clients = []
    seeds = sorted(
        {str(seed) for seed in old_seeds}
        | {ref.seed for ref in refs if ref.seed}
    )
    all_clients = sorted({str(value) for value in old_clients} | set(clients))
    client = all_clients[0] if len(all_clients) == 1 else ("mixed" if all_clients else "unknown")
    manifest = {
        "schema_version": RESULTS_SCHEMA,
        "standard": STANDARD,
        "standard_name": STANDARD_NAME,
        "generated_at": stamp,
        "source_commit": commit,
        "seeds": seeds,
        "deck": deck,
        "stake": stake,
        "client": client,
        "clients": all_clients or [client],
        "groups": group_definitions(),
        "axes": axis_definitions(),
        "batches": batches,
    }
    _write_json(out / "leaderboard.json", leaderboard, "leaderboard")
    _write_json(out / "manifest.json", manifest, "manifest")

    return {
        "out": str(out),
        "batch_id": resolved_batch,
        "models": sorted(models),
        "published_models": sorted(new_keys),
        "runs_total": len(new_runs),
        "runs_scored": sum(1 for record in new_runs.values() if record["scored"]),
        "skipped": sorted(
            run_id for run_id, record in new_runs.items() if not record["scored"]
        ),
        "merged": merge,
        "generated_at": stamp,
    }
