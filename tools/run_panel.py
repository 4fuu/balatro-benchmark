#!/usr/bin/env python3
"""Create and run the official v2 panel campaign.

The panel is public: it locks five sequences of twenty seeds and a list of
public model keys. The actual model behind a key is private. Each batch and key
records a hash of the operator's MODEL and PROVIDER in an ignored state file, so
resuming cannot switch models silently. ``run`` drives one key through
``run-bench.sh`` and accepts only fully verified runs. Independent sequences may
run concurrently inside that one process while the key lock still excludes a
second writer.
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
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Mapping, Sequence

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from balatro_bench.capture import GAME_TOOLS_SKIP  # noqa: E402
from balatro_bench.events import verified_events  # noqa: E402
from balatro_bench.pi_client import is_verified_wrap_up  # noqa: E402
from balatro_bench.publish import extract_usage  # noqa: E402
from balatro_bench.runner import ResultError, validate_server_result  # noqa: E402

RUNS_DIR = ROOT / "runs"
RESULTS_DIR = ROOT / "results" / "v1"
RUN_BENCH = ROOT / "run-bench.sh"

DEFAULT_MODELS = ("deepseek-flash", "hy-flash", "muse-ember", "step-5")
SEQUENCE_COUNT = 5
SEQUENCE_LENGTH = 20
PI_VERSION = "1.10.0"
THINKING = "max"
DECK = "b_red"
STAKE = 1
SEED_ALPHABET = "23456789ABCDEFGHJKLNOPQRSTUVWXYZ"
SEED_RE = re.compile(r"^[2-9A-HJKLN-Z]{6}$")
BATCH_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
KEY_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,39}$")
PROJECT_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,62}$")
PANEL_FIELDS = frozenset(
    {"batch_id", "sequences", "models", "pi_version", "thinking", "max_steps"}
)
ACCEPTED_ENDINGS = frozenset({"won", "game_over", "agent_exit", "step_budget"})
RESERVED_BATCH_IDS = frozenset({"v1"})
KEY_FILE_SUFFIXES = (".json", ".state.json", ".lock", ".runner.log")

class PanelError(RuntimeError):
    """A panel, its private state, or one run is not safe to continue."""

@dataclass(frozen=True)
class Slot:
    position: int
    sequence: int
    index: int
    seed: str

@dataclass(frozen=True)
class Panel:
    path: Path
    batch_id: str
    models: tuple[str, ...]
    sequences: tuple[tuple[str, ...], ...]
    slots: tuple[Slot, ...]

def _model_keys(raw: object) -> tuple[str, ...]:
    if not isinstance(raw, list):
        raise PanelError("models must be a list")
    keys = tuple(_match(key, KEY_RE, "invalid public model key") for key in raw)
    if not keys or len(set(keys)) != len(keys):
        raise PanelError("model keys must be a non-empty unique list")
    files: set[str] = set()
    for key in keys:
        for suffix in KEY_FILE_SUFFIXES:
            name = f"{key}{suffix}"
            if name == "panel.json" or name in files:
                raise PanelError(
                    f"public model key {key!r} collides with batch file {name}"
                )
            files.add(name)
    return keys

def _batch_id(value: object) -> str:
    batch_id = _match(value, BATCH_RE, "invalid batch id")
    if batch_id in RESERVED_BATCH_IDS:
        raise PanelError(f"batch id {batch_id!r} is reserved")
    return batch_id

def _read_json(path: Path) -> object:
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise PanelError(f"missing file: {path}") from None
    except OSError as exc:
        raise PanelError(f"could not read {path}: {exc}") from exc
    except ValueError as exc:
        raise PanelError(f"{path} is not valid JSON: {exc}") from exc

def _atomic_json(path: Path, data: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)

def _match(value: object, pattern: re.Pattern[str], message: str) -> str:
    if not isinstance(value, str) or not pattern.fullmatch(value):
        raise PanelError(message)
    return value

def _strings(value: object) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, list):
        return [item for entry in value for item in _strings(entry)]
    return []

def excluded_seeds(results_dir: Path, runs_dir: Path) -> set[str]:
    """Seeds from published manifests and other local panels only."""
    seeds: set[str] = set()
    paths = []
    if Path(results_dir).is_dir():
        paths.extend(Path(results_dir).rglob("manifest.json"))
    if Path(runs_dir).is_dir():
        paths.extend(Path(runs_dir).glob("*/panel.json"))
    for path in sorted(paths):
        data = _read_json(path)
        if not isinstance(data, dict):
            raise PanelError(f"{path} is not a JSON object")
        seeds |= set(_strings(data.get("seeds"))) | set(_strings(data.get("sequences")))
    return seeds

def _random_seed() -> str:
    return "".join(secrets.choice(SEED_ALPHABET) for _ in range(6))

def generate_seeds(
    count: int, excluded: set[str], factory: Callable[[], str] | None = None
) -> list[str]:
    make = factory or _random_seed
    used = set(excluded)
    seeds: list[str] = []
    attempts = 0
    while len(seeds) < count:
        attempts += 1
        if attempts > max(count * 1000, 10_000):
            raise PanelError(f"could not draw {count} fresh seeds")
        candidate = make()
        if not isinstance(candidate, str) or not SEED_RE.fullmatch(candidate):
            raise PanelError(f"seed generator produced invalid seed {candidate!r}")
        if candidate not in used:
            used.add(candidate)
            seeds.append(candidate)
    return seeds

def init_panel(
    batch_id: str,
    *,
    runs_dir: Path = RUNS_DIR,
    results_dir: Path = RESULTS_DIR,
    models: Sequence[str] | None = None,
    seed_factory: Callable[[], str] | None = None,
) -> Path:
    """Write ``runs/<batch-id>/panel.json`` exactly once."""
    _batch_id(batch_id)
    keys = _model_keys(list(DEFAULT_MODELS if models is None else models))
    batch_dir = Path(runs_dir) / batch_id
    panel_path = batch_dir / "panel.json"
    if panel_path.exists():
        raise PanelError(f"{panel_path} already exists")
    seeds = generate_seeds(
        SEQUENCE_COUNT * SEQUENCE_LENGTH,
        excluded_seeds(Path(results_dir), Path(runs_dir)),
        seed_factory,
    )
    panel = {
        "batch_id": batch_id,
        "sequences": [
            seeds[index * SEQUENCE_LENGTH : (index + 1) * SEQUENCE_LENGTH]
            for index in range(SEQUENCE_COUNT)
        ],
        "models": keys,
        "pi_version": PI_VERSION,
        "thinking": THINKING,
        "max_steps": None,
    }
    batch_dir.mkdir(parents=True, exist_ok=True)
    try:
        with panel_path.open("x", encoding="utf-8") as handle:
            handle.write(json.dumps(panel, indent=2) + "\n")
    except FileExistsError:
        raise PanelError(f"{panel_path} already exists") from None
    return panel_path

def load_panel(path: Path) -> Panel:
    panel_path = Path(path)
    data = _read_json(panel_path)
    if not isinstance(data, dict) or set(data) != PANEL_FIELDS:
        raise PanelError(f"{panel_path} must contain exactly {sorted(PANEL_FIELDS)}")
    batch_id = _batch_id(data["batch_id"])
    if panel_path.parent.name != batch_id:
        raise PanelError("panel directory does not match batch_id")
    if data["pi_version"] != PI_VERSION or data["thinking"] != THINKING:
        raise PanelError("panel must use the official pi version and thinking level")
    if data["max_steps"] is not None:
        raise PanelError("official panel max_steps must be null")
    models = _model_keys(data["models"])
    raw_sequences = data["sequences"]
    if not isinstance(raw_sequences, list) or len(raw_sequences) != SEQUENCE_COUNT:
        raise PanelError(f"sequences must hold {SEQUENCE_COUNT} arrays")
    sequences: list[tuple[str, ...]] = []
    seen: set[str] = set()
    slots: list[Slot] = []
    for sequence_index, sequence in enumerate(raw_sequences):
        if not isinstance(sequence, list) or len(sequence) != SEQUENCE_LENGTH:
            raise PanelError(f"each sequence must hold {SEQUENCE_LENGTH} seeds")
        checked = tuple(
            _match(seed, SEED_RE, f"invalid seed {seed!r}") for seed in sequence
        )
        unique = set(checked)
        if len(unique) != len(checked) or seen & unique:
            raise PanelError("panel seeds must all be distinct")
        seen.update(unique)
        sequences.append(checked)
        slots.extend(
            Slot(
                position=sequence_index * SEQUENCE_LENGTH + index,
                sequence=sequence_index + 1,
                index=index,
                seed=seed,
            )
            for index, seed in enumerate(checked)
        )
    return Panel(
        path=panel_path.resolve(),
        batch_id=batch_id,
        models=models,
        sequences=tuple(sequences),
        slots=tuple(slots),
    )

def _label(panel: Panel, key: str) -> str:
    return f"{panel.batch_id}-{key}"

def _run_pattern(label: str, seed: str) -> re.Pattern[str]:
    return re.compile(rf"^\d{{8}}-\d{{6}}Z-{re.escape(label)}-{re.escape(seed)}$")

def _run_seed_pattern(label: str) -> re.Pattern[str]:
    return re.compile(
        rf"^\d{{8}}-\d{{6}}Z-{re.escape(label)}-([2-9A-HJKLN-Z]{{6}})$"
    )

def _matching_attempts(runs_root: Path, label: str, seed: str) -> list[str]:
    pattern = _run_pattern(label, seed)
    if not runs_root.is_dir():
        return []
    return sorted(
        entry.name
        for entry in runs_root.iterdir()
        if entry.is_dir() and pattern.fullmatch(entry.name)
    )

def _has_runs(runs_root: Path, label: str) -> bool:
    pattern = _run_seed_pattern(label)
    return runs_root.is_dir() and any(
        entry.is_dir() and pattern.fullmatch(entry.name)
        for entry in runs_root.iterdir()
    )

def _read_state(
    path: Path,
    *,
    panel: Panel,
    key: str,
    runs_root: Path,
    skip_sequence: int | None = None,
) -> tuple[list[str], dict[str, int]]:
    if not path.exists():
        return [], {}
    data = _read_json(path)
    if (
        not isinstance(data, list)
        or not all(isinstance(run_id, str) and run_id for run_id in data)
        or len(set(data)) != len(data)
    ):
        raise PanelError(f"{path} must be a unique JSON array of run ids")
    slots = {slot.seed: slot for slot in panel.slots}
    pattern = _run_seed_pattern(_label(panel, key))
    positions: dict[str, int] = {}
    seen: set[str] = set()
    for run_id in data:
        match = pattern.fullmatch(run_id)
        if match is None:
            raise PanelError(f"accepted run {run_id} has the wrong label or seed")
        slot = slots.get(match.group(1))
        if slot is None:
            raise PanelError(f"accepted run {run_id} has an unknown seed")
        if slot.sequence != skip_sequence:
            run_dir = runs_root / run_id
            if not run_dir.is_dir():
                raise PanelError(f"accepted run directory is missing: {run_dir}")
            if slot.seed in seen:
                raise PanelError(f"accepted run {run_id} has a duplicate seed")
            if not (run_dir / "events.jsonl").is_file() or not (
                run_dir / "transcript.json"
            ).is_file():
                raise PanelError(f"accepted run {run_id} is missing artifacts")
            _verify_run(run_dir, slot, label=_label(panel, key), runs_root=runs_root)
            seen.add(slot.seed)
        positions[run_id] = slot.position
    kept = [
        positions[run_id]
        for run_id in data
        if panel.slots[positions[run_id]].sequence != skip_sequence
    ]
    if kept != sorted(kept):
        raise PanelError(f"{path} is not in panel seed order")
    for sequence in range(1, SEQUENCE_COUNT + 1):
        if sequence == skip_sequence:
            continue
        indexes = sorted(
            panel.slots[position].index
            for position in positions.values()
            if panel.slots[position].sequence == sequence
        )
        if indexes != list(range(len(indexes))):
            raise PanelError(f"accepted state for sequence {sequence} is not a prefix")
    return list(data), positions

def _write_state(path: Path, accepted: Sequence[str], positions: Mapping[str, int]) -> None:
    _atomic_json(path, sorted(accepted, key=lambda run_id: positions[run_id]))

def _new_project(panel: Panel, key: str, sequence: int) -> str:
    slug = re.sub(r"[^a-z0-9_-]+", "-", panel.batch_id.lower()).strip("-_") or "batch"
    batch_hash = hashlib.sha256(panel.batch_id.encode("utf-8")).hexdigest()[:6]
    key_part = re.sub(r"[^a-z0-9]+", "-", key).strip("-")[:8] or "key"
    key_hash = hashlib.sha256(key.encode("utf-8")).hexdigest()[:4]
    return f"v2-{slug[:12]}-{batch_hash}-{key_part}{key_hash}-s{sequence}-{secrets.token_hex(4)}"

def _load_private(
    path: Path,
    *,
    panel: Panel,
    key: str,
    positions: Mapping[str, int],
    model: str,
    provider: str,
    has_runs: bool,
) -> tuple[dict, bool]:
    """Load or create the ignored per-key binding, projects, and ignores."""
    digest = hashlib.sha256(f"{provider}\n{model}".encode("utf-8")).hexdigest()
    data = _read_json(path) if path.exists() else None
    if data is None:
        if has_runs:
            raise PanelError("existing runs have no recorded private model binding")
        data = {"key": key, "binding": digest, "projects": {}, "ignored": {}}
        changed = True
    else:
        if not isinstance(data, dict) or set(data) - {"key", "binding", "projects", "ignored"}:
            raise PanelError(f"{path} is not a valid private state file")
        if data.get("key") != key or data.get("binding") != digest:
            raise PanelError(
                "the private MODEL/PROVIDER binding differs; use a new batch or key"
            )
        changed = False
    counts = {sequence: 0 for sequence in range(1, SEQUENCE_COUNT + 1)}
    for position in positions.values():
        counts[panel.slots[position].sequence] += 1
    allowed = {str(sequence) for sequence in range(1, SEQUENCE_COUNT + 1)}
    raw_projects = data.get("projects") or {}
    if not isinstance(raw_projects, dict) or set(raw_projects) - allowed:
        raise PanelError(f"{path} has invalid projects")
    projects: dict[str, str] = {}
    for sequence in range(1, SEQUENCE_COUNT + 1):
        name = raw_projects.get(str(sequence))
        if name is None:
            if counts[sequence]:
                raise PanelError(f"sequence {sequence} has runs but no recorded project")
            name = _new_project(panel, key, sequence)
            while name in projects.values():
                name = _new_project(panel, key, sequence)
            changed = True
        elif not isinstance(name, str) or not PROJECT_RE.fullmatch(name):
            raise PanelError(f"{path} has an invalid project name")
        projects[str(sequence)] = name
    if len(set(projects.values())) != SEQUENCE_COUNT:
        raise PanelError(f"{path} reuses a project across sequences")
    raw_ignored = data.get("ignored") or {}
    if not isinstance(raw_ignored, dict) or set(raw_ignored) - allowed:
        raise PanelError(f"{path} has invalid ignored state")
    ignored = {sequence: set() for sequence in range(1, SEQUENCE_COUNT + 1)}
    for sequence, run_ids in raw_ignored.items():
        if not isinstance(run_ids, list) or not all(
            isinstance(run_id, str) and run_id for run_id in run_ids
        ):
            raise PanelError(f"{path} has invalid ignored state")
        ignored[int(sequence)].update(run_ids)
    data.update(
        {
            "key": key,
            "binding": digest,
            "projects": projects,
            "ignored": {
                str(sequence): sorted(ignored[sequence])
                for sequence in range(1, SEQUENCE_COUNT + 1)
            },
        }
    )
    return data, changed

@contextlib.contextmanager
def _locked(path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    handle = path.open("a+", encoding="utf-8")
    try:
        try:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise PanelError(f"another process is already running this key") from None
        yield
    finally:
        try:
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
        finally:
            handle.close()

def _resolve_private() -> tuple[str, str]:
    model = os.environ.get("MODEL", "").strip()
    explicit_model = os.environ.get("BALATRO_BENCH_PI_MODEL", "").strip()
    if model and explicit_model and model != explicit_model:
        raise PanelError("MODEL and BALATRO_BENCH_PI_MODEL disagree")
    model = model or explicit_model
    if not model:
        raise PanelError("MODEL must be set in the private environment for this key")
    provider = os.environ.get("PROVIDER", "").strip()
    explicit_provider = os.environ.get("BALATRO_BENCH_PI_PROVIDER", "").strip()
    if provider and explicit_provider and provider != explicit_provider:
        raise PanelError("PROVIDER and BALATRO_BENCH_PI_PROVIDER disagree")
    return model, provider or explicit_provider or "bench"

def _preflight(repo_root: Path) -> None:
    config = os.environ.get("CLIENT_CONFIG", "").strip()
    if config:
        path = Path(config).expanduser()
        if not path.is_absolute():
            path = Path(repo_root) / path
        if not path.is_dir():
            raise PanelError("CLIENT_CONFIG is not a directory")
        return
    if not (
        os.environ.get("API_KEY", "").strip()
        or os.environ.get("BALATRO_BENCH_PI_API_KEY", "").strip()
    ):
        raise PanelError("API_KEY must be set in the private environment")

def _history_volumes_present(project: str) -> bool:
    try:
        completed = subprocess.run(
            [
                "docker",
                "volume",
                "inspect",
                f"{project}_agent-workspace",
                f"{project}_pi-agent",
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )
    except OSError as exc:
        raise PanelError("could not check persistent history volumes") from exc
    return completed.returncode == 0

def _launch(
    panel: Panel,
    key: str,
    slot: Slot,
    project: str,
    *,
    runner: Path,
    repo_root: Path,
    runs_root: Path,
    log_path: Path,
    model: str,
    provider: str,
) -> Path:
    before = (
        {entry.name for entry in runs_root.iterdir() if entry.is_dir()}
        if runs_root.is_dir()
        else set()
    )
    env = os.environ.copy()
    env.update(
        {
            "CLIENT": "pi",
            "HISTORY": "1",
            "THINKING": THINKING,
            "MODEL": model,
            "PROVIDER": provider,
            "DECK": DECK,
            "STAKE": str(STAKE),
            "WIKI": "1",
            "GUIDANCE": "0",
            "LABEL": _label(panel, key),
            "COMPOSE_PROJECT_NAME": project,
            "RESET_VOLUMES": "0",
            "MAX_STEPS": "",
            "PANEL_RUNS_DIR": str(runs_root),
            "BALATRO_BENCH_PI_MODEL": model,
            "BALATRO_BENCH_PI_PROVIDER": provider,
            "BALATRO_BENCH_PI_THINKING": THINKING,
        }
    )
    for source, target in (
        ("API_KEY", "BALATRO_BENCH_PI_API_KEY"),
        ("BASE_URL", "BALATRO_BENCH_PI_BASE_URL"),
        ("API", "BALATRO_BENCH_PI_API"),
    ):
        value = env.get(source, "").strip()
        if value and not env.get(target, "").strip():
            env[target] = value
        elif not value and env.get(target, "").strip():
            env[source] = env[target]
    print(
        f"run_panel: sequence {slot.sequence} game {slot.index + 1}/"
        f"{SEQUENCE_LENGTH} seed {slot.seed}",
        flush=True,
    )
    try:
        with log_path.open("a", encoding="utf-8") as log:
            completed = subprocess.run(
                [
                    str(runner),
                    "--seed",
                    slot.seed,
                    "--deck",
                    DECK,
                    "--stake",
                    str(STAKE),
                    "--max-steps",
                    "",
                ],
                cwd=str(repo_root),
                env=env,
                stdout=log,
                stderr=subprocess.STDOUT,
                check=False,
            )
    except OSError as exc:
        raise PanelError("could not start run-bench.sh") from exc
    if not runs_root.is_dir():
        raise PanelError("run-bench.sh wrote no run directory")
    pattern = _run_pattern(_label(panel, key), slot.seed)
    new = [
        entry
        for entry in runs_root.iterdir()
        if entry.is_dir()
        and entry.name not in before
        and pattern.fullmatch(entry.name)
    ]
    if len(new) != 1:
        raise PanelError(
            f"run-bench.sh exited {completed.returncode} and left {len(new)} "
            "matching run directories; inspect the raw archive"
        )
    if completed.returncode != 0:
        raise PanelError(
            f"run-bench.sh exited {completed.returncode} for {new[0].name}; "
            "inspect the freshness check and raw archive, then use "
            f"--adopt-orphan {new[0].name} if it verifies"
        )
    return new[0]

def _agent_exit_result(directory: Path) -> dict:
    """The runtime's verified result for a live-captured v2 run."""
    try:
        from balatro_bench.agent_exit import verify_run
    except ImportError as exc:
        raise PanelError("the agent-exit verifier is unavailable") from exc
    try:
        result = verify_run(directory, require_live=True)
    except (RuntimeError, TypeError) as exc:
        raise PanelError("the run failed agent-exit verification") from exc
    if not isinstance(result, dict):
        raise PanelError("agent-exit verification returned no result")
    return result

def _verify_run(
    run_dir: Path, slot: Slot, *, label: str, runs_root: Path
) -> dict[str, object]:
    directory = Path(run_dir).resolve()
    if directory.parent != Path(runs_root).resolve():
        raise PanelError("run directory is not directly under runs/")
    if not _run_pattern(label, slot.seed).fullmatch(directory.name):
        raise PanelError("run directory has the wrong label or seed")
    result = _agent_exit_result(directory)
    try:
        validate_server_result(result, seed=slot.seed, deck=DECK, stake=STAKE)
    except ResultError as exc:
        raise PanelError(f"server result failed validation: {exc}") from None
    if result["ended"] not in ACCEPTED_ENDINGS:
        raise PanelError(f"unsupported ending {result['ended']!r}")
    if result["won"] != (result["ended"] == "won"):
        raise PanelError("result field 'won' disagrees with 'ended'")
    if result["ended"] != "agent_exit" and result["tool_calls"] <= 0:
        raise PanelError("a non-agent-exit result must contain a tool call")

    if (directory / "events.enriched.jsonl").exists():
        raise PanelError("run carries a legacy enriched event stream")
    try:
        events = verified_events(directory)
    except (OSError, ValueError):
        raise PanelError("events.jsonl could not be read") from None
    if events is None:
        raise PanelError("events.jsonl is not a verified live capture")
    successful = sum(
        1
        for event in events
        if event.get("kind") == "tool"
        and str(event.get("name") or "").startswith("balatro_")
        and event.get("name") not in GAME_TOOLS_SKIP
        and event.get("ok")
    )
    if successful != result["tool_calls"] - result["invalid_tool_calls"]:
        raise PanelError("events.jsonl does not match the result tool counts")

    transcript = _read_json(directory / "transcript.json")
    if not isinstance(transcript, dict):
        raise PanelError("transcript.json is not an object")
    client = transcript.get("client")
    if client != "pi":
        raise PanelError("transcript is not from pi")
    if transcript.get("error"):
        if not is_verified_wrap_up(transcript, result, events):
            raise PanelError("transcript reports an error; inspect the raw archive")
    usage = extract_usage(directory)
    if int(usage.get("total") or 0) <= 0:
        raise PanelError("transcript.json reports zero token usage")
    return {
        "run_id": directory.name,
        "ended": result["ended"],
        "max_ante": result["max_ante"],
        "tool_calls": result["tool_calls"],
        "tokens": usage["total"],
    }

def _adopt(
    run_id: str,
    *,
    panel: Panel,
    key: str,
    runs_root: Path,
    accepted: list[str],
    positions: dict[str, int],
    ignored: Mapping[int, set[str]],
    projects: Mapping[str, str],
) -> None:
    if Path(run_id).name != run_id:
        raise PanelError("orphan run id must be a run directory name")
    if run_id in accepted:
        raise PanelError("that run is already accepted")
    if any(run_id in ids for ids in ignored.values()):
        raise PanelError("that run belongs to an older recovered attempt; use recovery")
    run_dir = runs_root / run_id
    if not run_dir.is_dir():
        raise PanelError(f"orphan run directory is missing: {run_dir}")
    result = _read_json(run_dir / "server-result.json")
    seed = result.get("seed") if isinstance(result, dict) else None
    slot = next((item for item in panel.slots if item.seed == seed), None)
    if slot is None:
        raise PanelError("orphan result has an unknown seed")
    next_index = sum(
        panel.slots[position].sequence == slot.sequence for position in positions.values()
    )
    if slot.index != next_index:
        raise PanelError(
            f"orphan is not the next unaccepted game in sequence {slot.sequence}"
        )
    project = projects[str(slot.sequence)]
    if not _history_volumes_present(project):
        raise PanelError(
            f"sequence {slot.sequence} lost its persistent history volumes; "
            f"use --recover-sequence {slot.sequence}"
        )
    facts = _verify_run(run_dir, slot, label=_label(panel, key), runs_root=runs_root)
    accepted.append(run_dir.name)
    positions[run_dir.name] = slot.position
    accepted.sort(key=lambda item: positions[item])
    print(
        f"run_panel: adopted {facts['run_id']} (ended={facts['ended']} "
        f"max_ante={facts['max_ante']} tool_calls={facts['tool_calls']} "
        f"tokens={facts['tokens']})"
    )

def run_panel(
    panel_path: Path,
    key: str,
    *,
    limit: int | None = None,
    parallel_sequences: int = 1,
    recover_sequence: int | None = None,
    adopt_orphan: str | None = None,
    launcher: Callable[[Slot, str], Path] | None = None,
    runner: Path = RUN_BENCH,
    repo_root: Path = ROOT,
) -> int:
    path = Path(panel_path).resolve()
    panel = load_panel(path)
    if key not in panel.models:
        raise PanelError(f"key {key!r} is not in this panel")
    if limit is not None and (not isinstance(limit, int) or limit < 1):
        raise PanelError("--limit must be a positive integer")
    if not isinstance(parallel_sequences, int) or not (
        1 <= parallel_sequences <= SEQUENCE_COUNT
    ):
        raise PanelError(
            f"--parallel-sequences must be between 1 and {SEQUENCE_COUNT}"
        )
    if recover_sequence is not None and recover_sequence not in range(1, SEQUENCE_COUNT + 1):
        raise PanelError(f"--recover-sequence must be between 1 and {SEQUENCE_COUNT}")
    if adopt_orphan is not None and (limit is not None or recover_sequence is not None):
        raise PanelError("--adopt-orphan cannot be combined with --limit or recovery")

    repo_root = Path(repo_root).resolve()
    runs_root = path.parent.parent
    batch_dir = path.parent
    runner_path = Path(runner).expanduser()
    if not runner_path.is_absolute():
        runner_path = repo_root / runner_path
    runner_path = runner_path.resolve()
    if launcher is None:
        expected = (repo_root / "runs").resolve()
        if runs_root.resolve() != expected:
            raise PanelError(
                f"panel must live under {expected}/<batch-id>; "
                "run-bench.sh writes only that runs directory"
            )
        if not runner_path.is_file() or not os.access(runner_path, os.X_OK):
            raise PanelError(f"runner not found or not executable: {runner_path}")
        _preflight(repo_root)

    model, provider = _resolve_private()
    label = _label(panel, key)
    with _locked(batch_dir / f"{key}.lock"):
        accepted, positions = _read_state(
            batch_dir / f"{key}.json",
            panel=panel,
            key=key,
            runs_root=runs_root,
            skip_sequence=recover_sequence,
        )
        private, changed = _load_private(
            batch_dir / f"{key}.state.json",
            panel=panel,
            key=key,
            positions=positions,
            model=model,
            provider=provider,
            has_runs=_has_runs(runs_root, label),
        )
        projects = private["projects"]
        ignored = {
            sequence: set(run_ids)
            for sequence, run_ids in (
                (int(sequence), ids) for sequence, ids in private["ignored"].items()
            )
        }

        if recover_sequence is not None:
            sequence = recover_sequence
            for seed in panel.sequences[sequence - 1]:
                before = len(ignored[sequence])
                ignored[sequence].update(_matching_attempts(runs_root, label, seed))
                changed = changed or len(ignored[sequence]) != before
            by_position = {slot.position: slot for slot in panel.slots}
            removed = {
                run_id
                for run_id in accepted
                if by_position[positions[run_id]].sequence == sequence
            }
            accepted = [run_id for run_id in accepted if run_id not in removed]
            positions = {
                run_id: position
                for run_id, position in positions.items()
                if run_id not in removed
            }
            _write_state(batch_dir / f"{key}.json", accepted, positions)
            new_project = _new_project(panel, key, sequence)
            while new_project in projects.values():
                new_project = _new_project(panel, key, sequence)
            projects[str(sequence)] = new_project
            changed = True
            print(
                f"run_panel: recovering sequence {sequence}; removed "
                f"{len(removed)} accepted run id(s), raw archives preserved"
            )

        private["projects"] = projects
        private["ignored"] = {
            str(sequence): sorted(ignored[sequence])
            for sequence in range(1, SEQUENCE_COUNT + 1)
        }
        if changed:
            _atomic_json(batch_dir / f"{key}.state.json", private)

        accepted_names = set(accepted)
        accepted_positions = set(positions.values())
        accepted_sequences = {
            panel.slots[position].sequence for position in accepted_positions
        }
        if adopt_orphan is not None:
            _adopt(
                adopt_orphan,
                panel=panel,
                key=key,
                runs_root=runs_root,
                accepted=accepted,
                positions=positions,
                ignored=ignored,
                projects=projects,
            )
            _write_state(batch_dir / f"{key}.json", accepted, positions)
            print("run_panel: orphan accepted; rerun to continue")
            return 0

        scheduled = (
            [slot for slot in panel.slots if slot.sequence == recover_sequence]
            if recover_sequence is not None
            else list(panel.slots)
        )
        pending = [slot for slot in scheduled if slot.position not in accepted_positions]
        by_sequence: dict[int, list[Slot]] = {}
        for slot in pending:
            by_sequence.setdefault(slot.sequence, []).append(slot)
        cursors = {sequence: 0 for sequence in by_sequence}
        launched = 0
        stop_error: BaseException | None = None
        in_flight: dict[Future, Slot] = {}
        in_flight_sequences: set[int] = set()

        def launch(slot: Slot, project: str) -> Path:
            if launcher is not None:
                return Path(launcher(slot, project)).resolve()
            return _launch(
                panel,
                key,
                slot,
                project,
                runner=runner_path,
                repo_root=repo_root,
                runs_root=runs_root,
                log_path=batch_dir / f"{key}.runner.log",
                model=model,
                provider=provider,
            )

        def check_attempts(slot: Slot) -> None:
            if recover_sequence is not None:
                return
            attempts = [
                run_id
                for run_id in _matching_attempts(runs_root, label, slot.seed)
                if run_id not in accepted_names and run_id not in ignored[slot.sequence]
            ]
            if attempts:
                raise PanelError(
                    f"sequence {slot.sequence} seed {slot.seed} has an unaccepted "
                    f"attempt ({attempts[0]}); inspect it, then use "
                    f"--adopt-orphan {attempts[0]} or "
                    f"--recover-sequence {slot.sequence}"
                )

        for sequence, slots in sorted(by_sequence.items()):
            if sequence in accepted_sequences and not _history_volumes_present(
                projects[str(sequence)]
            ):
                raise PanelError(
                    f"sequence {sequence} lost its persistent history volumes; "
                    f"use --recover-sequence {sequence}"
                )
            check_attempts(slots[0])

        def launch_and_verify(
            slot: Slot, project: str
        ) -> tuple[Path, dict[str, object]]:
            run_dir = launch(slot, project)
            facts = _verify_run(run_dir, slot, label=label, runs_root=runs_root)
            return run_dir, facts

        def record(future: Future) -> None:
            nonlocal stop_error
            slot = in_flight.pop(future)
            in_flight_sequences.discard(slot.sequence)
            try:
                run_dir, facts = future.result()
                if run_dir.name in accepted_names:
                    raise PanelError("launcher returned an already accepted run")
                accepted.append(run_dir.name)
                positions[run_dir.name] = slot.position
                accepted_names.add(run_dir.name)
                accepted_positions.add(slot.position)
                _write_state(batch_dir / f"{key}.json", accepted, positions)
                cursors[slot.sequence] += 1
            except BaseException as exc:
                if stop_error is None:
                    stop_error = exc
                return
            print(
                f"run_panel: accepted {facts['run_id']} "
                f"(ended={facts['ended']} max_ante={facts['max_ante']} "
                f"tool_calls={facts['tool_calls']} tokens={facts['tokens']})"
            )

        executor = ThreadPoolExecutor(
            max_workers=parallel_sequences, thread_name_prefix="run-panel"
        )

        def dispatch() -> None:
            nonlocal launched
            capacity = parallel_sequences - len(in_flight)
            if limit is not None:
                capacity = min(capacity, limit - launched)
            if capacity < 1:
                return
            chosen: list[Slot] = []
            for sequence in sorted(by_sequence):
                if len(chosen) >= capacity:
                    break
                if sequence in in_flight_sequences:
                    continue
                cursor = cursors[sequence]
                if cursor < len(by_sequence[sequence]):
                    chosen.append(by_sequence[sequence][cursor])
            for slot in chosen:
                check_attempts(slot)
            for slot in chosen:
                if any(task.done() and task.exception() is not None for task in in_flight):
                    return
                future = executor.submit(
                    launch_and_verify, slot, projects[str(slot.sequence)]
                )
                in_flight[future] = slot
                in_flight_sequences.add(slot.sequence)
                launched += 1

        try:
            while True:
                if stop_error is None:
                    dispatch()
                if not in_flight:
                    break
                done, _ = wait(tuple(in_flight), return_when=FIRST_COMPLETED)
                for future in sorted(
                    done, key=lambda item: in_flight[item].position
                ):
                    record(future)
        except BaseException as exc:
            if stop_error is None:
                stop_error = exc
            while in_flight:
                done, _ = wait(tuple(in_flight), return_when=FIRST_COMPLETED)
                for future in sorted(
                    done, key=lambda item: in_flight[item].position
                ):
                    record(future)
        finally:
            executor.shutdown(wait=True)
        if stop_error is not None:
            raise stop_error

        remaining = any(slot.position not in accepted_positions for slot in scheduled)
        if launched == 0:
            print("run_panel: nothing to run")
        elif not remaining:
            print(
                f"run_panel: sequence {recover_sequence} recovered"
                if recover_sequence is not None
                else "run_panel: campaign complete for this key"
            )
        elif limit is not None and launched >= limit:
            print(f"run_panel: stopped after {launched} game(s); rerun to resume")
        else:
            print("run_panel: stopped before every game was accepted; rerun to continue")
    return 0

def _key_list(value: str) -> list[str]:
    keys = [part.strip() for part in value.split(",") if part.strip()]
    if not keys:
        raise argparse.ArgumentTypeError("expected at least one model key")
    return keys

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="tools/run_panel.py",
        description="Create and run the locked v2 panel campaign.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)
    init = subparsers.add_parser("init", help="write a new batch panel once")
    init.add_argument("--batch-id", required=True)
    init.add_argument("--models", type=_key_list, help="comma-separated public keys")
    init.add_argument("--runs-dir", type=Path, default=RUNS_DIR)
    init.add_argument("--results-dir", type=Path, default=RESULTS_DIR)
    init.set_defaults(handler=_cmd_init)
    run = subparsers.add_parser("run", help="run one key's five sequences")
    run.add_argument("--panel", type=Path, required=True)
    run.add_argument("--key", required=True)
    run.add_argument(
        "--limit",
        type=int,
        help="stop after this many newly started games, including in-flight games",
    )
    run.add_argument(
        "--parallel-sequences",
        type=int,
        choices=range(1, SEQUENCE_COUNT + 1),
        default=1,
        help="run up to this many independent sequences concurrently",
    )
    run.add_argument(
        "--recover-sequence",
        type=int,
        choices=range(1, SEQUENCE_COUNT + 1),
        help="restart only this sequence on a fresh project",
    )
    run.add_argument(
        "--adopt-orphan",
        metavar="RUN_ID",
        help="record an already verified run directory for the next game",
    )
    run.set_defaults(handler=_cmd_run)
    return parser

def _cmd_init(args: argparse.Namespace) -> int:
    path = init_panel(
        args.batch_id,
        runs_dir=args.runs_dir,
        results_dir=args.results_dir,
        models=args.models,
    )
    first = (args.models or list(DEFAULT_MODELS))[0]
    print(f"wrote {path}")
    print(
        "next: .venv/bin/python tools/run_panel.py run --panel "
        f"{path} --key {first} --limit 1"
    )
    return 0

def _cmd_run(args: argparse.Namespace) -> int:
    return run_panel(
        args.panel,
        args.key,
        limit=args.limit,
        parallel_sequences=args.parallel_sequences,
        recover_sequence=args.recover_sequence,
        adopt_orphan=args.adopt_orphan,
    )

def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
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
