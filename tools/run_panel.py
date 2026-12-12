#!/usr/bin/env python3
"""Run the official v2 four-model panel campaign.

The campaign is four models, each playing five independent 20-game sequences.
``init`` locks a batch's seeds once; ``run`` drives one model through its
sequences in order by calling the repository's ``run-bench.sh``. A sequence is
one memory unit: it gets a fresh Compose project and keeps that project for all
twenty seeds, while every game gets its own run directory.

Only a run whose authoritative result matches the scheduled seed, carries a
live-verified event stream, and reports non-zero token usage is accepted. An
anomaly stops the process before any retry; recovery is an explicit,
per-sequence operation that rotates the project without deleting raw archives.
"""

from __future__ import annotations

import argparse
import contextlib
import fcntl
import hashlib
import json
import os
import re
import secrets
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from balatro_bench.capture import GAME_TOOLS_SKIP  # noqa: E402
from balatro_bench.events import verified_events  # noqa: E402

RUNS_DIR = ROOT / "runs"
RESULTS_DIR = ROOT / "results" / "v1"
RUN_BENCH = ROOT / "run-bench.sh"

MODELS = ("deepseek-flash", "hy-flash", "muse-ember", "step-5")
SEQUENCE_COUNT = 5
SEQUENCE_LENGTH = 20
PI_VERSION = "1.10.0"
THINKING = "max"
MAX_STEPS = None
DECK = "b_red"
STAKE = 1

# The 32-character seed alphabet used by the published panels: digits 2-9 and
# every uppercase letter except I and M.
SEED_ALPHABET = "23456789ABCDEFGHJKLNOPQRSTUVWXYZ"
SEED_RE = re.compile(r"^[2-9A-HJKLN-Z]{6}$")
BATCH_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
PROJECT_RE = re.compile(r"^[a-z0-9][a-z0-9_-]*$")

PANEL_FIELDS = frozenset(
    {"batch_id", "sequences", "models", "pi_version", "thinking", "max_steps"}
)
RESULT_SCHEMA = "balatro-bench/result/1"
REQUIRED_RESULT_FIELDS = (
    "schema",
    "seed",
    "deck",
    "stake",
    "ended",
    "won",
    "max_ante",
    "rounds_played",
    "best_hand",
    "best_hand_name",
    "hands_played",
    "steps",
    "tool_calls",
    "invalid_tool_calls",
    "state_hash",
)
ACCEPTED_ENDINGS = frozenset({"won", "game_over", "agent_exit", "step_budget"})


class PanelError(RuntimeError):
    """A panel, its state, or one verified run is not safe to continue."""


@dataclass(frozen=True)
class Slot:
    """One scheduled game."""

    position: int
    sequence: int
    index: int
    seed: str


@dataclass(frozen=True)
class Panel:
    """A locked batch panel."""

    path: Path
    batch_id: str
    sequences: tuple[tuple[str, ...], ...]
    models: tuple[str, ...]
    pi_version: str
    thinking: str
    max_steps: int | None

    @property
    def slots(self) -> tuple[Slot, ...]:
        return tuple(
            Slot(
                position=sequence_index * SEQUENCE_LENGTH + index,
                sequence=sequence_index + 1,
                index=index,
                seed=seed,
            )
            for sequence_index, sequence in enumerate(self.sequences)
            for index, seed in enumerate(sequence)
        )


# --------------------------------------------------------------------- seeding


def _validate_batch_id(batch_id: Any) -> str:
    if (
        not isinstance(batch_id, str)
        or len(batch_id) > 64
        or not BATCH_RE.fullmatch(batch_id)
    ):
        raise PanelError(
            "batch id must be 1-64 characters of letters, digits, dot, dash, "
            "or underscore, and start with a letter or digit"
        )
    return batch_id


def _validate_seed(seed: Any) -> str:
    if not isinstance(seed, str) or not SEED_RE.fullmatch(seed):
        raise PanelError(
            f"seed {seed!r} is not six characters from {SEED_ALPHABET}"
        )
    return seed


def _random_seed() -> str:
    return "".join(secrets.choice(SEED_ALPHABET) for _ in range(6))


def generate_seeds(
    count: int,
    excluded: set[str],
    factory: Callable[[], str] | None = None,
) -> list[str]:
    """Draw ``count`` distinct seeds not present in ``excluded``."""
    make = factory or _random_seed
    used = set(excluded)
    seeds: list[str] = []
    attempts = 0
    limit = max(count * 1000, 10_000)
    while len(seeds) < count:
        attempts += 1
        if attempts > limit:
            raise PanelError(
                f"seed generator produced only {len(seeds)} fresh seeds in "
                f"{limit} attempts"
            )
        candidate = make()
        if not isinstance(candidate, str) or not SEED_RE.fullmatch(candidate):
            raise PanelError(f"seed generator produced invalid seed {candidate!r}")
        if candidate in used:
            continue
        used.add(candidate)
        seeds.append(candidate)
    return seeds


def _collect_strings(value: Any, out: set[str]) -> None:
    if isinstance(value, str):
        if value:
            out.add(value)
    elif isinstance(value, list):
        for item in value:
            _collect_strings(item, out)
    elif isinstance(value, dict):
        for item in value.values():
            _collect_strings(item, out)


def _collect_seed_values(value: Any, out: set[str]) -> None:
    if isinstance(value, dict):
        for key, item in value.items():
            if key == "seed" and isinstance(item, str) and item:
                out.add(item)
            elif key in {"seeds", "sequences"}:
                _collect_strings(item, out)
            else:
                _collect_seed_values(item, out)
    elif isinstance(value, list):
        for item in value:
            _collect_seed_values(item, out)


def published_seeds(results_dir: Path) -> set[str]:
    """Every seed in the published bundle, including future v2 sequence lists."""
    seeds: set[str] = set()
    directory = Path(results_dir)
    if not directory.is_dir():
        return seeds
    for path in sorted(directory.rglob("*.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            if path.name == "manifest.json":
                raise PanelError(f"could not read published manifest {path}: {exc}") from exc
            continue
        _collect_seed_values(data, seeds)
    return seeds


def local_seeds(runs_dir: Path) -> set[str]:
    """Seeds from every local panel and every local run result."""
    seeds: set[str] = set()
    directory = Path(runs_dir)
    if not directory.is_dir():
        return seeds
    for path in sorted(directory.glob("*/panel.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise PanelError(f"could not read local panel {path}: {exc}") from exc
        if not isinstance(data, dict):
            raise PanelError(f"local panel {path} is not a JSON object")
        _collect_seed_values(data, seeds)
    for entry in sorted(directory.iterdir()):
        if not entry.is_dir():
            continue
        for name in ("server-result.json", "result.json"):
            result_path = entry / name
            if not result_path.is_file():
                continue
            try:
                data = json.loads(result_path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                break
            if isinstance(data, dict) and isinstance(data.get("seed"), str):
                seeds.add(data["seed"])
            break
    return seeds


def init_panel(
    batch_id: str,
    *,
    runs_dir: Path = RUNS_DIR,
    results_dir: Path = RESULTS_DIR,
    seed_factory: Callable[[], str] | None = None,
) -> Path:
    """Write ``runs/<batch-id>/panel.json`` exactly once."""
    _validate_batch_id(batch_id)
    batch_dir = Path(runs_dir) / batch_id
    panel_path = batch_dir / "panel.json"
    if panel_path.exists():
        raise PanelError(
            f"{panel_path} already exists; a panel is written once and its seeds are locked"
        )

    excluded = published_seeds(Path(results_dir)) | local_seeds(Path(runs_dir))
    seeds = generate_seeds(
        SEQUENCE_COUNT * SEQUENCE_LENGTH,
        excluded,
        factory=seed_factory,
    )
    sequences = [
        seeds[index * SEQUENCE_LENGTH : (index + 1) * SEQUENCE_LENGTH]
        for index in range(SEQUENCE_COUNT)
    ]
    panel = {
        "batch_id": batch_id,
        "sequences": sequences,
        "models": list(MODELS),
        "pi_version": PI_VERSION,
        "thinking": THINKING,
        "max_steps": MAX_STEPS,
    }

    batch_dir.mkdir(parents=True, exist_ok=True)
    try:
        with panel_path.open("x", encoding="utf-8") as handle:
            handle.write(json.dumps(panel, indent=2) + "\n")
    except FileExistsError:
        raise PanelError(
            f"{panel_path} already exists; a panel is written once and its seeds are locked"
        ) from None
    return panel_path


# ---------------------------------------------------------------------- panels


def load_panel(path: Path) -> Panel:
    panel_path = Path(path)
    data = _read_json(panel_path)
    if not isinstance(data, dict) or set(data) != PANEL_FIELDS:
        raise PanelError(
            f"{panel_path} must contain exactly {sorted(PANEL_FIELDS)}"
        )
    batch_id = _validate_batch_id(data["batch_id"])
    if panel_path.parent.name != batch_id:
        raise PanelError(
            f"panel directory {panel_path.parent.name!r} does not match batch_id {batch_id!r}"
        )
    if data["models"] != list(MODELS):
        raise PanelError(f"models must be exactly {list(MODELS)}")
    if data["pi_version"] != PI_VERSION:
        raise PanelError(f"pi_version must be {PI_VERSION!r}")
    if data["thinking"] != THINKING:
        raise PanelError(f"thinking must be {THINKING!r}")
    if data["max_steps"] is not None:
        raise PanelError("max_steps must be null for the official panel")

    raw_sequences = data["sequences"]
    if not isinstance(raw_sequences, list) or len(raw_sequences) != SEQUENCE_COUNT:
        raise PanelError(f"sequences must hold {SEQUENCE_COUNT} arrays")
    sequences: list[tuple[str, ...]] = []
    seen: set[str] = set()
    for sequence_index, raw_sequence in enumerate(raw_sequences, start=1):
        if not isinstance(raw_sequence, list) or len(raw_sequence) != SEQUENCE_LENGTH:
            raise PanelError(
                f"sequence {sequence_index} must hold {SEQUENCE_LENGTH} seeds"
            )
        sequence: list[str] = []
        for seed in raw_sequence:
            _validate_seed(seed)
            if seed in seen:
                raise PanelError(f"seed {seed} appears more than once in the panel")
            seen.add(seed)
            sequence.append(seed)
        sequences.append(tuple(sequence))

    return Panel(
        path=panel_path.resolve(),
        batch_id=batch_id,
        sequences=tuple(sequences),
        models=MODELS,
        pi_version=PI_VERSION,
        thinking=THINKING,
        max_steps=MAX_STEPS,
    )


# ----------------------------------------------------------------------- files


def _read_json(path: Path) -> Any:
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise PanelError(f"missing file: {path}") from None
    except OSError as exc:
        raise PanelError(f"could not read {path}: {exc}") from exc
    except ValueError as exc:
        raise PanelError(f"{path} is not valid JSON: {exc}") from exc


def _atomic_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


def _state_path(batch_dir: Path, key: str) -> Path:
    return batch_dir / f"{key}.json"


def _projects_path(batch_dir: Path, key: str) -> Path:
    return batch_dir / f"{key}.projects.json"


def _recovery_path(batch_dir: Path, key: str) -> Path:
    return batch_dir / f"{key}.recovery.json"


def _label(panel: Panel, key: str) -> str:
    return f"{panel.batch_id}-{key}"


def _run_pattern(label: str, seed: str) -> re.Pattern[str]:
    return re.compile(rf"^\d{{8}}-\d{{6}}Z-{re.escape(label)}-{re.escape(seed)}$")


# ----------------------------------------------------------------------- state


def _read_result(run_dir: Path) -> dict[str, Any]:
    data = _read_json(run_dir / "server-result.json")
    if not isinstance(data, dict):
        raise PanelError(f"{run_dir}/server-result.json is not a JSON object")
    return data


def _check_sequence_prefixes(panel: Panel, positions: Mapping[str, int]) -> None:
    by_position = {slot.position: slot for slot in panel.slots}
    for sequence in range(1, SEQUENCE_COUNT + 1):
        indexes = sorted(
            by_position[position].index
            for position in positions.values()
            if by_position[position].sequence == sequence
        )
        if indexes != list(range(len(indexes))):
            raise PanelError(
                f"accepted state for sequence {sequence} is not a prefix of its seed order"
            )


def _read_state(
    path: Path,
    *,
    panel: Panel,
    key: str,
    runs_root: Path,
) -> tuple[list[str], dict[str, int]]:
    if not path.exists():
        return [], {}
    data = _read_json(path)
    if not isinstance(data, list) or not all(
        isinstance(run_id, str) and run_id for run_id in data
    ):
        raise PanelError(f"{path} must be a JSON array of run directory names")
    if len(set(data)) != len(data):
        raise PanelError(f"{path} contains a duplicate run id")

    slots_by_seed = {slot.seed: slot for slot in panel.slots}
    suffix_label = _label(panel, key)
    positions: dict[str, int] = {}
    seen_seeds: set[str] = set()
    for run_id in data:
        if Path(run_id).name != run_id or run_id in {".", ".."}:
            raise PanelError(f"{path} entry {run_id!r} is not a run directory name")
        run_dir = runs_root / run_id
        if not run_dir.is_dir():
            raise PanelError(f"accepted run directory is missing: {run_dir}")
        result = _read_result(run_dir)
        seed = result.get("seed")
        if not isinstance(seed, str) or seed not in slots_by_seed:
            raise PanelError(
                f"accepted run {run_id} has seed {seed!r}, which is not in this panel"
            )
        if seed in seen_seeds:
            raise PanelError(f"{path} accepts seed {seed} more than once")
        ended = result.get("ended")
        if not isinstance(ended, str) or ended not in ACCEPTED_ENDINGS:
            raise PanelError(
                f"accepted run {run_id} ended with {ended!r}, "
                f"expected one of {sorted(ACCEPTED_ENDINGS)}"
            )
        if not _run_pattern(suffix_label, seed).fullmatch(run_id):
            raise PanelError(
                f"accepted run {run_id} does not carry label {suffix_label} and seed {seed}"
            )
        if not (run_dir / "events.jsonl").is_file():
            raise PanelError(f"accepted run {run_id} has no events.jsonl")
        if (run_dir / "events.enriched.jsonl").exists():
            raise PanelError(f"accepted run {run_id} carries a legacy enriched stream")
        if not (run_dir / "transcript.json").is_file():
            raise PanelError(f"accepted run {run_id} has no transcript.json")
        positions[run_id] = slots_by_seed[seed].position
        seen_seeds.add(seed)

    ordered = [positions[run_id] for run_id in data]
    if ordered != sorted(ordered):
        raise PanelError(f"{path} is not in panel seed order")
    _check_sequence_prefixes(panel, positions)
    return list(data), positions


def _write_state(path: Path, run_ids: Sequence[str], positions: Mapping[str, int]) -> None:
    ordered = sorted(run_ids, key=lambda run_id: positions[run_id])
    _atomic_json(path, ordered)


def _accepted_counts(panel: Panel, positions: Mapping[str, int]) -> dict[int, int]:
    counts = {sequence: 0 for sequence in range(1, SEQUENCE_COUNT + 1)}
    by_position = {slot.position: slot for slot in panel.slots}
    for position in positions.values():
        counts[by_position[position].sequence] += 1
    return counts


def _base_project(batch_id: str, key: str, sequence: int) -> str:
    slug = re.sub(r"[^a-z0-9_-]+", "-", batch_id.lower()).strip("-_") or "batch"
    digest = hashlib.sha256(batch_id.encode("utf-8")).hexdigest()[:8]
    return f"v2-{slug[:24]}-{digest}-{key}-s{sequence}"


def _load_projects(
    path: Path,
    *,
    panel: Panel,
    key: str,
    accepted_counts: Mapping[int, int],
) -> tuple[dict[str, str], bool]:
    raw: dict[str, Any] = {}
    if path.exists():
        data = _read_json(path)
        if not isinstance(data, dict):
            raise PanelError(f"{path} must be a JSON object")
        allowed = {str(sequence) for sequence in range(1, SEQUENCE_COUNT + 1)}
        if set(data) - allowed:
            raise PanelError(f"{path} contains an unknown sequence")
        for name in data.values():
            if not isinstance(name, str) or not PROJECT_RE.fullmatch(name):
                raise PanelError(f"{path} contains an invalid Compose project name")
        raw = data

    projects: dict[str, str] = {}
    changed = False
    for sequence in range(1, SEQUENCE_COUNT + 1):
        name = raw.get(str(sequence))
        if name is None:
            if accepted_counts.get(sequence, 0):
                raise PanelError(
                    f"{path} is missing the project for sequence {sequence}, "
                    "which already has accepted runs"
                )
            name = _base_project(panel.batch_id, key, sequence)
            changed = True
        projects[str(sequence)] = name
    if len(set(projects.values())) != SEQUENCE_COUNT:
        raise PanelError(f"{path} reuses a Compose project across sequences")
    return projects, changed


def _recovery_project(panel: Panel, key: str, sequence: int, current: str) -> str:
    while True:
        candidate = f"{_base_project(panel.batch_id, key, sequence)}-r{secrets.token_hex(3)}"
        if candidate != current:
            return candidate


def _load_recovery(path: Path) -> dict[int, set[str]]:
    ignored = {sequence: set() for sequence in range(1, SEQUENCE_COUNT + 1)}
    if not path.exists():
        return ignored
    data = _read_json(path)
    if not isinstance(data, dict):
        raise PanelError(f"{path} must be a JSON object")
    allowed = {str(sequence) for sequence in range(1, SEQUENCE_COUNT + 1)}
    if set(data) - allowed:
        raise PanelError(f"{path} contains an unknown sequence")
    for sequence, run_ids in data.items():
        if not isinstance(run_ids, list) or not all(
            isinstance(run_id, str) and run_id for run_id in run_ids
        ):
            raise PanelError(f"{path} sequence {sequence} must be a list of run ids")
        ignored[int(sequence)].update(run_ids)
    return ignored


def _write_recovery(path: Path, ignored: Mapping[int, set[str]]) -> None:
    _atomic_json(
        path,
        {
            str(sequence): sorted(ignored[sequence])
            for sequence in range(1, SEQUENCE_COUNT + 1)
        },
    )


def _matching_attempts(runs_root: Path, *, label: str, seed: str) -> list[str]:
    pattern = _run_pattern(label, seed)
    attempts: list[str] = []
    if not runs_root.is_dir():
        return attempts
    for entry in runs_root.iterdir():
        if entry.is_dir() and pattern.fullmatch(entry.name):
            attempts.append(entry.name)
    return sorted(attempts)


def _unaccepted_attempts(
    runs_root: Path,
    *,
    label: str,
    seed: str,
    accepted: set[str],
    ignored: set[str],
) -> list[str]:
    return [
        run_id
        for run_id in _matching_attempts(runs_root, label=label, seed=seed)
        if run_id not in accepted and run_id not in ignored
    ]


@contextlib.contextmanager
def _locked(path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    handle = path.open("a+", encoding="utf-8")
    try:
        try:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise PanelError(
                f"another process is already running this panel key ({path.name})"
            ) from None
        yield
    finally:
        try:
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
        finally:
            handle.close()


# ------------------------------------------------------------------ acceptance


def _usage_total(usage: Mapping[str, Any]) -> int:
    def number(*names: str) -> int:
        for name in names:
            value = usage.get(name)
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                return int(value)
        return 0

    return (
        number("input", "input_tokens")
        + number("output", "output_tokens")
        + number("cache_read", "cacheRead")
        + number("cache_write", "cacheWrite")
    )


def _verify_run(
    run_dir: Path,
    slot: Slot,
    *,
    label: str,
    runs_root: Path,
) -> dict[str, Any]:
    """Accept one run only when its authoritative artifacts are trustworthy."""
    directory = Path(run_dir).resolve()
    root = Path(runs_root).resolve()
    if directory.parent != root:
        raise PanelError(f"run directory is not directly under {root}: {directory}")
    if not _run_pattern(label, slot.seed).fullmatch(directory.name):
        raise PanelError(
            f"run directory {directory.name!r} does not carry label {label} and seed {slot.seed}"
        )

    result = _read_result(directory)
    missing = [field for field in REQUIRED_RESULT_FIELDS if field not in result]
    if missing:
        raise PanelError(f"server-result.json is missing fields: {', '.join(missing)}")
    if result["schema"] != RESULT_SCHEMA:
        raise PanelError(f"unexpected result schema {result['schema']!r}")
    if result["seed"] != slot.seed:
        raise PanelError(
            f"result seed {result['seed']!r} does not match scheduled seed {slot.seed!r}"
        )
    if result["deck"] != DECK:
        raise PanelError(f"result deck {result['deck']!r} does not match {DECK!r}")
    if (
        not isinstance(result["stake"], int)
        or isinstance(result["stake"], bool)
        or result["stake"] != STAKE
    ):
        raise PanelError(f"result stake {result['stake']!r} does not match {STAKE}")
    if not isinstance(result["ended"], str) or result["ended"] not in ACCEPTED_ENDINGS:
        raise PanelError(
            f"result ended with {result['ended']!r}, expected one of "
            f"{sorted(ACCEPTED_ENDINGS)}"
        )
    if not isinstance(result["won"], bool):
        raise PanelError("result field 'won' must be a boolean")
    if result["won"] != (result["ended"] == "won"):
        raise PanelError("result field 'won' disagrees with field 'ended'")
    if result["best_hand_name"] is not None and not isinstance(
        result["best_hand_name"], str
    ):
        raise PanelError("result field 'best_hand_name' must be a string or null")
    if not isinstance(result["state_hash"], str) or not result["state_hash"]:
        raise PanelError("result field 'state_hash' must be a non-empty string")

    def integer(field: str) -> int:
        value = result[field]
        if not isinstance(value, int) or isinstance(value, bool) or value < 0:
            raise PanelError(f"result field {field!r} must be a non-negative integer")
        return value

    for field in (
        "max_ante",
        "rounds_played",
        "best_hand",
        "hands_played",
        "steps",
        "tool_calls",
        "invalid_tool_calls",
    ):
        integer(field)
    if result["invalid_tool_calls"] > result["tool_calls"]:
        raise PanelError("result has more invalid tool calls than tool calls")
    if result["ended"] != "agent_exit" and result["tool_calls"] <= 0:
        raise PanelError("a non-agent-exit result must contain at least one tool call")

    if (directory / "events.enriched.jsonl").exists():
        raise PanelError("run carries a legacy enriched event stream, not live capture")
    if not (directory / "events.jsonl").is_file():
        raise PanelError("run has no events.jsonl")
    try:
        events = verified_events(directory)
    except (OSError, ValueError) as exc:
        raise PanelError(f"could not read events.jsonl: {exc}") from exc
    if events is None:
        raise PanelError("events.jsonl is not a verified live capture")
    last_state = events[-1].get("state") if events else None
    if not isinstance(last_state, dict) or last_state.get("state_hash") != result["state_hash"]:
        raise PanelError(
            "the last event's state hash does not match server-result.json"
        )
    table_events = [
        event
        for event in events
        if event.get("kind") == "tool"
        and str(event.get("name") or "").startswith("balatro_")
        and event.get("name") not in GAME_TOOLS_SKIP
    ]
    successful = sum(1 for event in table_events if event.get("ok"))
    expected = result["tool_calls"] - result["invalid_tool_calls"]
    if successful != expected:
        raise PanelError(
            f"events.jsonl has {successful} successful table call(s), but "
            f"server-result.json reports {expected} "
            "(tool_calls minus invalid_tool_calls)"
        )

    transcript_path = directory / "transcript.json"
    if not transcript_path.is_file():
        raise PanelError("run has no transcript.json")
    transcript = _read_json(transcript_path)
    if not isinstance(transcript, dict):
        raise PanelError("transcript.json is not a JSON object")
    if transcript.get("error"):
        raise PanelError(f"transcript reports an error: {transcript['error']}")
    usage = transcript.get("usage")
    if not isinstance(usage, dict):
        raise PanelError("transcript.json has no usage object")
    total_tokens = _usage_total(usage)
    if total_tokens <= 0:
        raise PanelError("transcript.json reports zero token usage")

    return {
        "run_id": directory.name,
        "ended": result["ended"],
        "won": result["won"],
        "max_ante": result["max_ante"],
        "tool_calls": result["tool_calls"],
        "tokens": total_tokens,
    }


# --------------------------------------------------------------------- runner


def _preflight_env(repo_root: Path) -> None:
    config = os.environ.get("CLIENT_CONFIG", "").strip()
    if config:
        path = Path(config).expanduser()
        if not path.is_absolute():
            path = Path(repo_root) / path
        if not path.is_dir():
            raise PanelError(f"CLIENT_CONFIG is not a directory: {path}")
        return
    missing = [
        name for name in ("MODEL", "API_KEY") if not os.environ.get(name, "").strip()
    ]
    if missing:
        raise PanelError(
            f"{' and '.join(missing)} must be set in the private environment, "
            "or set CLIENT_CONFIG to a pi config directory"
        )


def _runner_env(
    panel: Panel,
    key: str,
    project: str,
    runs_root: Path,
) -> dict[str, str]:
    env = os.environ.copy()
    env.update(
        {
            "CLIENT": "pi",
            "HISTORY": "1",
            "THINKING": THINKING,
            "DECK": DECK,
            "STAKE": str(STAKE),
            "WIKI": "1",
            "GUIDANCE": "0",
            "LABEL": _label(panel, key),
            "COMPOSE_PROJECT_NAME": project,
            "RESET_VOLUMES": "0",
            "MAX_STEPS": "",
            "PANEL_RUNS_DIR": str(runs_root),
        }
    )
    return env


def _locate_run_dir(
    output: str,
    *,
    before: set[str],
    runs_root: Path,
    label: str,
    seed: str,
    repo_root: Path,
) -> Path:
    root = Path(runs_root).resolve()
    candidates: list[Path] = []
    for line in output.splitlines():
        if not line.startswith("run artifacts: "):
            continue
        raw = line[len("run artifacts: ") :].strip()
        if not raw:
            continue
        path = Path(raw)
        if not path.is_absolute():
            path = Path(repo_root) / path
        path = path.resolve()
        if path.parent != root:
            raise PanelError(f"runner reported a run directory outside {root}: {path}")
        if path.name in before:
            raise PanelError(f"runner reported a pre-existing run directory: {path.name}")
        if not _run_pattern(label, seed).fullmatch(path.name):
            raise PanelError(
                f"runner reported {path.name!r}, expected label {label} and seed {seed}"
            )
        if not path.is_dir():
            raise PanelError(f"runner reported a missing run directory: {path}")
        candidates.append(path)
    if candidates:
        return candidates[-1]

    if not root.is_dir():
        raise PanelError(f"runner wrote no runs directory at {root}")
    pattern = _run_pattern(label, seed)
    new = [
        entry
        for entry in root.iterdir()
        if entry.is_dir()
        and entry.name not in before
        and pattern.fullmatch(entry.name)
    ]
    if len(new) == 1:
        return new[0]
    if len(new) > 1:
        raise PanelError(
            f"runner left several candidate run directories for seed {seed}: "
            f"{sorted(entry.name for entry in new)}"
        )
    raise PanelError(f"runner wrote no run directory for label {label} and seed {seed}")


def _real_launcher(
    panel: Panel,
    key: str,
    *,
    runner: Path,
    repo_root: Path,
    runs_root: Path,
) -> Callable[[Slot, str], Path]:
    label = _label(panel, key)

    def launch(slot: Slot, project: str) -> Path:
        root = Path(runs_root)
        before = (
            {entry.name for entry in root.iterdir() if entry.is_dir()}
            if root.is_dir()
            else set()
        )
        env = _runner_env(panel, key, project, root)
        command = [
            str(runner),
            "--seed",
            slot.seed,
            "--deck",
            DECK,
            "--stake",
            str(STAKE),
            "--max-steps",
            "",
        ]
        print(
            f"run_panel: sequence {slot.sequence} game {slot.index + 1}/"
            f"{SEQUENCE_LENGTH} seed {slot.seed}",
            flush=True,
        )
        try:
            process = subprocess.Popen(
                command,
                cwd=str(repo_root),
                env=env,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                bufsize=1,
            )
        except OSError as exc:
            raise PanelError(f"could not start {runner}: {exc}") from exc

        chunks: list[str] = []
        try:
            assert process.stdout is not None
            for line in process.stdout:
                sys.stdout.write(line)
                sys.stdout.flush()
                chunks.append(line)
            returncode = process.wait()
        except KeyboardInterrupt:
            process.terminate()
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
            raise

        output = "".join(chunks)
        if returncode != 0:
            print(
                f"run_panel: warning: run-bench.sh exited {returncode}; "
                "the raw artifacts decide acceptance",
                file=sys.stderr,
                flush=True,
            )
        try:
            return _locate_run_dir(
                output,
                before=before,
                runs_root=root,
                label=label,
                seed=slot.seed,
                repo_root=repo_root,
            )
        except PanelError as exc:
            tail = "\n".join(output.splitlines()[-20:])
            raise PanelError(f"{exc}\nrunner output tail:\n{tail}") from None

    return launch


# ------------------------------------------------------------------ execution


def run_panel(
    panel_path: Path,
    key: str,
    *,
    limit: int | None = None,
    recover_sequence: int | None = None,
    launcher: Callable[[Slot, str], Path] | None = None,
    runner: Path = RUN_BENCH,
    repo_root: Path = ROOT,
) -> int:
    """Run one model's sequences, or explicitly recover one sequence."""
    path = Path(panel_path).resolve()
    panel = load_panel(path)
    if key not in panel.models:
        raise PanelError(f"key {key!r} is not one of {list(panel.models)}")
    if limit is not None and (not isinstance(limit, int) or limit < 1):
        raise PanelError("--limit must be a positive integer")
    if recover_sequence is not None and (
        not isinstance(recover_sequence, int)
        or recover_sequence < 1
        or recover_sequence > SEQUENCE_COUNT
    ):
        raise PanelError(
            f"--recover-sequence must be between 1 and {SEQUENCE_COUNT}"
        )

    repo_root = Path(repo_root).resolve()
    runs_root = path.parent.parent
    batch_dir = path.parent
    runner_path = Path(runner).expanduser()
    if not runner_path.is_absolute():
        runner_path = repo_root / runner_path
    runner_path = runner_path.resolve()

    if launcher is None:
        _preflight_env(repo_root)
        if not runner_path.is_file():
            raise PanelError(f"runner not found: {runner_path}")
        if not os.access(runner_path, os.X_OK):
            raise PanelError(f"runner is not executable: {runner_path}")
        launcher = _real_launcher(
            panel,
            key,
            runner=runner_path,
            repo_root=repo_root,
            runs_root=runs_root,
        )

    label = _label(panel, key)
    with _locked(batch_dir / f"{key}.lock"):
        accepted, positions = _read_state(
            _state_path(batch_dir, key),
            panel=panel,
            key=key,
            runs_root=runs_root,
        )
        projects, projects_changed = _load_projects(
            _projects_path(batch_dir, key),
            panel=panel,
            key=key,
            accepted_counts=_accepted_counts(panel, positions),
        )
        ignored = _load_recovery(_recovery_path(batch_dir, key))
        recovery_changed = False

        if recover_sequence is not None:
            for seed in panel.sequences[recover_sequence - 1]:
                before = len(ignored[recover_sequence])
                ignored[recover_sequence].update(
                    _matching_attempts(runs_root, label=label, seed=seed)
                )
                recovery_changed = (
                    recovery_changed
                    or len(ignored[recover_sequence]) != before
                )
            by_position = {slot.position: slot for slot in panel.slots}
            removed = [
                run_id
                for run_id in accepted
                if by_position[positions[run_id]].sequence == recover_sequence
            ]
            removed_set = set(removed)
            accepted = [run_id for run_id in accepted if run_id not in removed_set]
            positions = {
                run_id: position
                for run_id, position in positions.items()
                if run_id not in removed_set
            }
            _write_state(_state_path(batch_dir, key), accepted, positions)
            current = projects[str(recover_sequence)]
            projects[str(recover_sequence)] = _recovery_project(
                panel, key, recover_sequence, current
            )
            projects_changed = True
            print(
                f"run_panel: recovering sequence {recover_sequence}; removed "
                f"{len(removed)} accepted run id(s) from state, raw archives preserved",
                flush=True,
            )

        if projects_changed:
            _atomic_json(_projects_path(batch_dir, key), projects)
        if recovery_changed:
            _write_recovery(_recovery_path(batch_dir, key), ignored)

        if recover_sequence is not None:
            scheduled = [
                slot for slot in panel.slots if slot.sequence == recover_sequence
            ]
        else:
            scheduled = list(panel.slots)

        accepted_names = set(accepted)
        accepted_positions = set(positions.values())
        launched = 0
        for slot in scheduled:
            if slot.position in accepted_positions:
                continue
            if limit is not None and launched >= limit:
                break
            if recover_sequence is None:
                attempts = _unaccepted_attempts(
                    runs_root,
                    label=label,
                    seed=slot.seed,
                    accepted=accepted_names,
                    ignored=ignored[slot.sequence],
                )
                if attempts:
                    raise PanelError(
                        f"sequence {slot.sequence} seed {slot.seed} already has an "
                        f"unaccepted attempt ({attempts[0]}); halted before launch. "
                        f"Inspect it, then use --recover-sequence {slot.sequence} "
                        "to restart that sequence on a fresh Compose project."
                    )
            project = projects[str(slot.sequence)]
            try:
                run_dir = Path(launcher(slot, project)).resolve()
                if run_dir.name in accepted_names:
                    raise PanelError(f"launcher returned an already accepted run: {run_dir.name}")
                facts = _verify_run(
                    run_dir,
                    slot,
                    label=label,
                    runs_root=runs_root,
                )
            except (PanelError, OSError) as exc:
                raise PanelError(
                    f"sequence {slot.sequence} game {slot.index + 1}/"
                    f"{SEQUENCE_LENGTH} seed {slot.seed}: {exc}\n"
                    "run_panel: halted with no automatic retry; raw archives and "
                    f"the Compose project were kept. Use --recover-sequence "
                    f"{slot.sequence} after inspecting the archive."
                ) from None

            accepted.append(run_dir.name)
            positions[run_dir.name] = slot.position
            accepted.sort(key=lambda run_id: positions[run_id])
            accepted_names.add(run_dir.name)
            accepted_positions.add(slot.position)
            _write_state(_state_path(batch_dir, key), accepted, positions)
            launched += 1
            print(
                f"run_panel: accepted {facts['run_id']} "
                f"(ended={facts['ended']} max_ante={facts['max_ante']} "
                f"tool_calls={facts['tool_calls']} tokens={facts['tokens']})",
                flush=True,
            )

        remaining = any(
            slot.position not in accepted_positions for slot in scheduled
        )
        if launched == 0:
            print("run_panel: nothing to run; every requested game is already accepted")
        elif not remaining:
            if recover_sequence is not None:
                print(f"run_panel: sequence {recover_sequence} recovered")
            else:
                print("run_panel: campaign complete for this key")
        elif limit is not None and launched >= limit:
            print(
                f"run_panel: stopped after {launched} game(s) (--limit {limit}); "
                "rerun without --limit to resume"
            )
        else:
            print(
                "run_panel: stopped before every requested game was accepted; "
                "rerun without --limit to continue"
            )
    return 0


# ------------------------------------------------------------------------- cli


def _positive_int(value: str) -> int:
    try:
        number = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"expected an integer, got {value!r}") from exc
    if number < 1:
        raise argparse.ArgumentTypeError("value must be at least 1")
    return number


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="tools/run_panel.py",
        description="Create and run the locked v2 panel campaign.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    init = subparsers.add_parser(
        "init",
        help="write a new batch panel once",
    )
    init.add_argument("--batch-id", required=True, help="new batch id, for example v2-2026-12-13")
    init.add_argument("--runs-dir", type=Path, default=RUNS_DIR)
    init.add_argument("--results-dir", type=Path, default=RESULTS_DIR)
    init.set_defaults(handler=_cmd_init)

    run = subparsers.add_parser(
        "run",
        help="run one model's five sequences in order",
    )
    run.add_argument("--panel", type=Path, required=True)
    run.add_argument("--key", required=True, help=f"one of: {', '.join(MODELS)}")
    run.add_argument(
        "--limit",
        type=_positive_int,
        help="stop after this many games in this invocation",
    )
    run.add_argument(
        "--recover-sequence",
        type=int,
        choices=range(1, SEQUENCE_COUNT + 1),
        help="restart only this 1-based sequence on a fresh Compose project",
    )
    run.set_defaults(handler=_cmd_run)
    return parser


def _cmd_init(args: argparse.Namespace) -> int:
    path = init_panel(
        args.batch_id,
        runs_dir=args.runs_dir,
        results_dir=args.results_dir,
    )
    print(f"wrote {path}")
    print(
        "next: .venv/bin/python tools/run_panel.py run --panel "
        f"{path} --key {MODELS[0]} --limit 1"
    )
    return 0


def _cmd_run(args: argparse.Namespace) -> int:
    return run_panel(
        args.panel,
        args.key,
        limit=args.limit,
        recover_sequence=args.recover_sequence,
    )


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.handler(args))
    except PanelError as exc:
        print(f"run_panel: error: {exc}", file=sys.stderr)
        return 1
    except OSError as exc:
        print(f"run_panel: error: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("run_panel: interrupted", file=sys.stderr)
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
