from __future__ import annotations

import fcntl
import importlib.util
import itertools
import json
import sys
import textwrap
import types
from dataclasses import dataclass
from pathlib import Path

import pytest

from tests.wrap_up_fixtures import terminal_events, wrap_up_transcript

ROOT = Path(__file__).resolve().parents[1]
_SPEC = importlib.util.spec_from_file_location(
    "run_panel_tool", ROOT / "tools" / "run_panel.py"
)
assert _SPEC is not None and _SPEC.loader is not None
run_panel = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = run_panel
_SPEC.loader.exec_module(run_panel)

_RUN_COUNTER = itertools.count(1)


@pytest.fixture(autouse=True)
def private_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in (
        "BALATRO_BENCH_PI_MODEL",
        "BALATRO_BENCH_PI_PROVIDER",
        "BALATRO_BENCH_PI_API_KEY",
        "BALATRO_BENCH_PI_BASE_URL",
        "BALATRO_BENCH_PI_API",
        "BASE_URL",
        "API",
        "CLIENT_CONFIG",
        "HISTORY",
        "THINKING",
        "RESET_VOLUMES",
    ):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("MODEL", "private/model-a")
    monkeypatch.setenv("PROVIDER", "private-provider")
    monkeypatch.setenv("API_KEY", "test-key")
    monkeypatch.setattr(run_panel, "_history_volumes_present", lambda project: True)


def seed_at(number: int) -> str:
    alphabet = run_panel.SEED_ALPHABET
    chars: list[str] = []
    for _ in range(6):
        chars.append(alphabet[number % len(alphabet)])
        number //= len(alphabet)
    return "".join(reversed(chars))


class SeedQueue:
    def __init__(self, values: list[str] | None = None) -> None:
        self.values = list(values or [])
        self.index = 0

    def __call__(self) -> str:
        if self.index < len(self.values):
            value = self.values[self.index]
        else:
            value = seed_at(500_000 + self.index)
        self.index += 1
        return value


def base_panel(models: list[str] | None = None) -> dict:
    return {
        "batch_id": "batch-1",
        "sequences": [
            [seed_at(sequence * 20 + index) for index in range(20)]
            for sequence in range(5)
        ],
        "models": models or list(run_panel.DEFAULT_MODELS),
        "pi_version": run_panel.PI_VERSION,
        "thinking": run_panel.THINKING,
        "max_steps": None,
    }


def write_panel(tmp_path: Path, data: dict) -> Path:
    path = tmp_path / "runs" / str(data.get("batch_id", "batch-1")) / "panel.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def make_panel(
    tmp_path: Path,
    *,
    batch_id: str = "batch-1",
    models: list[str] | None = None,
    seeds: list[str] | None = None,
) -> Path:
    runs = tmp_path / "runs"
    published = tmp_path / "published"
    runs.mkdir(parents=True, exist_ok=True)
    published.mkdir(parents=True, exist_ok=True)
    return run_panel.init_panel(
        batch_id,
        runs_dir=runs,
        results_dir=published,
        models=models,
        seed_factory=SeedQueue(seeds or [seed_at(index) for index in range(100)]),
    )


def event(
    *,
    replay: bool = True,
    name: str = "balatro_select_blind",
    steps: int = 1,
    state_hash: str = "abc123",
) -> dict:
    payload = {
        "seq": 1,
        "ts": "2026-12-12T00:00:00+00:00",
        "kind": "tool",
        "name": name,
        "arguments": {},
        "ok": True,
        "error": None,
        "duration_ms": 1.0,
        "state": {"steps": steps, "state_hash": state_hash},
    }
    if replay:
        payload["replay"] = {"phase": "selecting_hand", "ante": 1}
    return payload


def transcript(*, usage: dict | None = None, error: str | None = None) -> dict:
    return {
        "client": "pi",
        "final_text": "done",
        "tool_calls": [],
        "error": error,
        "usage": usage
        or {
            "input": 100,
            "output": 50,
            "cacheRead": 20,
            "cacheWrite": 5,
            "reasoning": 10,
            "requests": 2,
        },
        "raw_events": [],
    }


def lifecycle_events(payload: dict, tools: list[dict] | None = None) -> list[dict]:
    stamp = "2026-12-12T00:00:00+00:00"
    run = {
        "seed": payload["seed"],
        "deck": payload["deck"],
        "stake": payload["stake"],
    }
    events = [
        {
            "seq": 1,
            "ts": stamp,
            "kind": "lifecycle",
            "name": "start",
            "ok": True,
            "state": {"steps": 0, "state_hash": payload["state_hash"]},
            "replay": {"phase": "blind_select", "ante": 1},
            "run": run,
        }
    ]
    tools = list(tools or [])
    for index, item in enumerate(tools):
        tagged = dict(item)
        tagged["seq"] = len(events) + 1
        state = dict(tagged.get("state") or {})
        state.setdefault("steps", payload["steps"] if index == len(tools) - 1 else 0)
        state.setdefault("state_hash", payload["state_hash"])
        tagged["state"] = state
        events.append(tagged)
    events.append(
        {
            "seq": len(events) + 1,
            "ts": stamp,
            "kind": "lifecycle",
            "name": "result",
            "ok": True,
            "state": {
                "steps": payload["steps"],
                "state_hash": payload["state_hash"],
                "phase": payload["phase"],
            },
            "replay": {"phase": payload["phase"], "ante": payload["max_ante"]},
            "result": dict(payload),
            "run": run,
        }
    )
    return events


def install_agent_exit(monkeypatch: pytest.MonkeyPatch, value) -> None:
    module = types.ModuleType("balatro_bench.agent_exit")

    def verify_run(directory: Path, require_live: bool = True):
        assert require_live is True
        if isinstance(value, Exception):
            raise value
        return value

    module.verify_run = verify_run
    monkeypatch.setitem(sys.modules, "balatro_bench.agent_exit", module)


def result(run_seed: str, **overrides: object) -> dict:
    actual_seed = str(overrides.pop("seed", run_seed))
    ended = str(overrides.pop("ended", "game_over"))
    data: dict = {
        "schema": "balatro-bench/result/1",
        "seed": actual_seed,
        "deck": "b_red",
        "stake": 1,
        "ended": ended,
        "won": ended == "won",
        "phase": "game_over",
        "max_ante": 9 if ended == "won" else 4,
        "rounds_played": 8,
        "best_hand": 1234,
        "best_hand_name": "Flush",
        "hands_played": 20,
        "dollars": 10,
        "blinds_seen": 8,
        "steps": 1,
        "tool_calls": 1,
        "invalid_tool_calls": 0,
        "state_hash": "abc123",
    }
    data.update(overrides)
    return data


class RunFactory:
    def __init__(self, runs_root: Path, panel: run_panel.Panel, key: str) -> None:
        self.runs_root = runs_root
        self.label = f"{panel.batch_id}-{key}"

    def make(
        self,
        seed: str,
        *,
        result_overrides: dict | None = None,
        events: list[dict] | None = None,
        write_result: bool = True,
        write_events: bool = True,
        transcript_data: dict | None = None,
        write_transcript: bool = True,
        enriched: bool = False,
    ) -> Path:
        stamp = f"20261212-{next(_RUN_COUNTER):06d}Z"
        run_dir = self.runs_root / f"{stamp}-{self.label}-{seed}"
        run_dir.mkdir(parents=True)
        payload = result(seed, **(result_overrides or {}))
        if write_result:
            (run_dir / "server-result.json").write_text(
                json.dumps(payload) + "\n", encoding="utf-8"
            )
        if write_events:
            tools = events
            if tools is None:
                tools = (
                    [
                        event(
                            steps=payload["steps"],
                            state_hash=payload["state_hash"],
                        )
                    ]
                    if payload["tool_calls"] > 0
                    else []
                )
            stream = lifecycle_events(payload, tools)
            (run_dir / "events.jsonl").write_text(
                "".join(json.dumps(item) + "\n" for item in stream),
                encoding="utf-8",
            )
        if enriched:
            (run_dir / "events.enriched.jsonl").write_text("{}\n", encoding="utf-8")
        if write_transcript:
            payload = transcript_data if transcript_data is not None else transcript()
            (run_dir / "transcript.json").write_text(
                json.dumps(payload) + "\n", encoding="utf-8"
            )
        return run_dir


@dataclass
class Call:
    slot: run_panel.Slot
    project: str
    run_dir: Path


class FakeLauncher:
    def __init__(
        self,
        runs_root: Path,
        panel: run_panel.Panel,
        key: str,
        *,
        failures: dict[int, dict] | None = None,
        interrupt_at: int | None = None,
    ) -> None:
        self.factory = RunFactory(runs_root, panel, key)
        self.failures = failures or {}
        self.interrupt_at = interrupt_at
        self.calls: list[Call] = []

    def __call__(self, slot: run_panel.Slot, project: str) -> Path:
        number = len(self.calls) + 1
        run_dir = self.factory.make(slot.seed, **self.failures.get(number, {}))
        self.calls.append(Call(slot, project, run_dir))
        if self.interrupt_at == number:
            raise KeyboardInterrupt
        return run_dir


def no_launch(slot: run_panel.Slot, project: str) -> Path:
    raise AssertionError(f"unexpected launch: sequence {slot.sequence} seed {slot.seed}")


def test_init_writes_the_default_panel_once(tmp_path: Path) -> None:
    path = make_panel(tmp_path)
    data = json.loads(path.read_text(encoding="utf-8"))

    assert set(data) == {
        "batch_id",
        "sequences",
        "models",
        "pi_version",
        "thinking",
        "max_steps",
    }
    assert data["models"] == list(run_panel.DEFAULT_MODELS)
    assert data["pi_version"] == "1.10.0"
    assert data["thinking"] == "max"
    assert data["max_steps"] is None
    seeds = [seed for sequence in data["sequences"] for seed in sequence]
    assert len(data["sequences"]) == 5
    assert all(len(sequence) == 20 for sequence in data["sequences"])
    assert len(seeds) == len(set(seeds)) == 100
    assert all(run_panel.SEED_RE.fullmatch(seed) for seed in seeds)

    original = path.read_bytes()
    with pytest.raises(run_panel.PanelError, match="already exists"):
        make_panel(tmp_path)
    assert path.read_bytes() == original


def test_init_accepts_a_public_alias_and_keeps_private_ids_out(tmp_path: Path) -> None:
    path = make_panel(tmp_path, models=["my-alias"])
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["models"] == ["my-alias"]
    assert "private/model-a" not in path.read_text(encoding="utf-8")

    panel = run_panel.load_panel(path)
    runs_root = path.parent.parent
    launcher = FakeLauncher(runs_root, panel, "my-alias")
    assert run_panel.run_panel(path, "my-alias", limit=1, launcher=launcher) == 0

    binding = (path.parent / "my-alias.state.json").read_text(encoding="utf-8")
    assert "private/model-a" not in binding
    assert "private-provider" not in binding
    assert json.loads(binding)["key"] == "my-alias"


def test_init_uses_published_manifests_and_local_panels_only(tmp_path: Path) -> None:
    runs = tmp_path / "runs"
    published = tmp_path / "published"
    runs.mkdir()
    published.mkdir()
    excluded = [seed_at(index) for index in range(4)]
    run_only = seed_at(4000)

    (published / "manifest.json").write_text(
        json.dumps({"seeds": [excluded[0]], "sequences": [[excluded[1]]]}),
        encoding="utf-8",
    )
    nested = published / "batches" / "b" / "manifest.json"
    nested.parent.mkdir(parents=True)
    nested.write_text(json.dumps({"sequences": [[excluded[2]]]}), encoding="utf-8")

    local = runs / "old" / "panel.json"
    local.parent.mkdir(parents=True)
    local.write_text(json.dumps({"sequences": [[excluded[3]]]}), encoding="utf-8")

    old_run = runs / f"20261212-000000Z-old-model-{run_only}"
    old_run.mkdir()
    (old_run / "server-result.json").write_text(
        json.dumps({"seed": run_only}), encoding="utf-8"
    )

    fresh = [seed_at(1000 + index) for index in range(100)]
    queue = SeedQueue(excluded + [excluded[0], run_only] + fresh)
    path = run_panel.init_panel(
        "fresh",
        runs_dir=runs,
        results_dir=published,
        seed_factory=queue,
    )
    data = json.loads(path.read_text(encoding="utf-8"))
    seeds = [seed for sequence in data["sequences"] for seed in sequence]
    assert len(seeds) == 100
    assert run_only in seeds
    assert not (set(seeds) & set(excluded))


@pytest.mark.parametrize(
    "mutation",
    [
        pytest.param(lambda data: data.pop("max_steps"), id="missing-key"),
        pytest.param(lambda data: data.update(sequences=data["sequences"][:4]), id="four-sequences"),
        pytest.param(
            lambda data: data["sequences"][1].__setitem__(0, data["sequences"][0][0]),
            id="duplicate-seed",
        ),
        pytest.param(
            lambda data: data["sequences"][0].__setitem__(1, data["sequences"][0][0]),
            id="same-sequence-duplicate",
        ),
        pytest.param(lambda data: data.update(models=["panel"]), id="panel-file-name"),
        pytest.param(
            lambda data: data.update(models=["a", "a.state"]),
            id="state-file-collision",
        ),
        pytest.param(lambda data: data.update(models=["Bad/Key"]), id="unsafe-key"),
        pytest.param(lambda data: data["sequences"][0].pop(), id="nineteen-seeds"),
    ],
)
def test_load_panel_rejects_invalid_shapes(tmp_path: Path, mutation) -> None:
    data = base_panel()
    mutation(data)
    with pytest.raises(run_panel.PanelError):
        run_panel.load_panel(write_panel(tmp_path, data))


def test_init_rejects_reserved_batch_and_conflicting_public_names(tmp_path: Path) -> None:
    with pytest.raises(run_panel.PanelError, match="reserved"):
        make_panel(tmp_path, batch_id="v1")

    for index, models in enumerate((["panel"], ["a", "a.state"])):
        with pytest.raises(run_panel.PanelError, match="collides"):
            run_panel.init_panel(
                f"batch-{index}",
                runs_dir=tmp_path / "runs",
                results_dir=tmp_path / "published",
                models=models,
                seed_factory=SeedQueue([seed_at(index) for index in range(100)]),
            )


def test_load_rejects_reserved_batch_id(tmp_path: Path) -> None:
    data = base_panel()
    data["batch_id"] = "v1"
    path = write_panel(tmp_path, data)
    with pytest.raises(run_panel.PanelError, match="reserved"):
        run_panel.load_panel(path)


@pytest.mark.parametrize(
    "ending", ["won", "game_over", "step_budget", "agent_exit"]
)
def test_verify_accepts_known_endings(tmp_path: Path, ending: str) -> None:
    path = make_panel(tmp_path)
    panel = run_panel.load_panel(path)
    slot = panel.slots[0]
    runs_root = path.parent.parent
    factory = RunFactory(runs_root, panel, "deepseek-flash")
    overrides: dict = {"ended": ending}
    if ending == "won":
        overrides.update(won=True, max_ante=9)
    run_dir = factory.make(slot.seed, result_overrides=overrides)

    facts = run_panel._verify_run(
        run_dir, slot, label="batch-1-deepseek-flash", runs_root=runs_root
    )
    assert facts["ended"] == ending
    assert facts["tokens"] == 175


def test_verify_accepts_lifecycle_zero_move_agent_exit(tmp_path: Path) -> None:
    path = make_panel(tmp_path)
    panel = run_panel.load_panel(path)
    slot = panel.slots[0]
    runs_root = path.parent.parent
    factory = RunFactory(runs_root, panel, "deepseek-flash")
    run_dir = factory.make(
        slot.seed,
        result_overrides={
            "ended": "agent_exit",
            "tool_calls": 0,
            "steps": 0,
            "max_ante": 1,
            "rounds_played": 0,
            "hands_played": 0,
            "best_hand": 0,
            "best_hand_name": None,
            "phase": "blind_select",
        },
        events=[],
    )

    facts = run_panel._verify_run(
        run_dir, slot, label="batch-1-deepseek-flash", runs_root=runs_root
    )
    assert facts["ended"] == "agent_exit"
    assert facts["tool_calls"] == 0


def test_lifecycle_frames_are_not_counted_as_tools_and_steps_are_independent(
    tmp_path: Path,
) -> None:
    path = make_panel(tmp_path)
    panel = run_panel.load_panel(path)
    slot = panel.slots[0]
    runs_root = path.parent.parent
    factory = RunFactory(runs_root, panel, "deepseek-flash")
    run_dir = factory.make(
        slot.seed,
        result_overrides={"tool_calls": 2, "steps": 5},
        events=[event(steps=2), event(steps=5)],
    )

    facts = run_panel._verify_run(
        run_dir, slot, label="batch-1-deepseek-flash", runs_root=runs_root
    )
    assert facts["tool_calls"] == 2
    assert json.loads((run_dir / "server-result.json").read_text())["steps"] == 5


@pytest.mark.parametrize(
    "changes",
    [
        pytest.param({"result_overrides": {"seed": seed_at(999)}}, id="wrong-seed"),
        pytest.param({"result_overrides": {"deck": "b_blue"}}, id="wrong-deck"),
        pytest.param({"events": [event(replay=False)]}, id="not-live"),
        pytest.param(
            {"transcript_data": transcript(usage={"input": 0, "output": 0, "cacheRead": 0, "cacheWrite": 0})},
            id="zero-usage",
        ),
        pytest.param(
            {"events": [event(state_hash="different")]},
            id="state-hash-mismatch",
        ),
        pytest.param({"result_overrides": {"tool_calls": 2}}, id="tool-count-mismatch"),
        pytest.param({"write_events": False}, id="missing-events"),
        pytest.param(
            {"transcript_data": {**transcript(), "client": "other"}},
            id="wrong-client",
        ),
        pytest.param(
            {"transcript_data": {k: v for k, v in transcript().items() if k != "client"}},
            id="missing-client",
        ),
    ],
)
def test_verify_rejects_untrustworthy_runs(tmp_path: Path, changes: dict) -> None:
    path = make_panel(tmp_path)
    panel = run_panel.load_panel(path)
    slot = panel.slots[0]
    runs_root = path.parent.parent
    factory = RunFactory(runs_root, panel, "deepseek-flash")
    run_dir = factory.make(slot.seed, **changes)
    with pytest.raises(run_panel.PanelError):
        run_panel._verify_run(
            run_dir, slot, label="batch-1-deepseek-flash", runs_root=runs_root
        )


def test_verify_does_not_print_transcript_error(tmp_path: Path) -> None:
    path = make_panel(tmp_path)
    panel = run_panel.load_panel(path)
    slot = panel.slots[0]
    runs_root = path.parent.parent
    factory = RunFactory(runs_root, panel, "deepseek-flash")
    sentinel = "PRIVATE_PROVIDER_TEXT"
    run_dir = factory.make(
        slot.seed, transcript_data=transcript(error=sentinel)
    )
    with pytest.raises(run_panel.PanelError) as info:
        run_panel._verify_run(
            run_dir, slot, label="batch-1-deepseek-flash", runs_root=runs_root
        )
    assert sentinel not in str(info.value)


def wrap_up_run(
    factory: RunFactory,
    slot: run_panel.Slot,
    *,
    rendering: str = "full",
    **overrides: object,
) -> Path:
    payload = result(slot.seed, **overrides)
    return factory.make(
        slot.seed,
        result_overrides=overrides,
        events=[terminal_events(payload)[1]],
        transcript_data=wrap_up_transcript(payload, rendering=rendering),
    )


@pytest.mark.parametrize("rendering", ["full", "compact"])
def test_adopt_and_resume_keep_a_verified_wrap_up(
    tmp_path: Path, rendering: str
) -> None:
    path = make_panel(tmp_path)
    panel = run_panel.load_panel(path)
    runs_root = path.parent.parent
    first = FakeLauncher(runs_root, panel, "deepseek-flash")
    assert run_panel.run_panel(path, "deepseek-flash", limit=1, launcher=first) == 0

    slot = panel.slots[1]
    orphan = wrap_up_run(
        RunFactory(runs_root, panel, "deepseek-flash"),
        slot,
        rendering=rendering,
        ended="game_over",
        won=False,
        phase="game_over",
        max_ante=8,
    )

    facts = run_panel._verify_run(
        orphan, slot, label="batch-1-deepseek-flash", runs_root=runs_root
    )
    assert facts["ended"] == "game_over"
    assert facts["max_ante"] == 8
    assert facts["tokens"] > 0

    assert (
        run_panel.run_panel(
            path,
            "deepseek-flash",
            adopt_orphan=orphan.name,
            launcher=no_launch,
        )
        == 0
    )
    state = json.loads(
        (path.parent / "deepseek-flash.json").read_text(encoding="utf-8")
    )
    assert state == [first.calls[0].run_dir.name, orphan.name]

    resume = FakeLauncher(runs_root, panel, "deepseek-flash")
    assert run_panel.run_panel(path, "deepseek-flash", limit=1, launcher=resume) == 0
    assert resume.calls[0].slot.position == 2


def test_adoption_rejects_an_unverified_wrap_up(tmp_path: Path) -> None:
    path = make_panel(tmp_path)
    panel = run_panel.load_panel(path)
    runs_root = path.parent.parent
    first = FakeLauncher(runs_root, panel, "deepseek-flash")
    assert run_panel.run_panel(path, "deepseek-flash", limit=1, launcher=first) == 0

    slot = panel.slots[1]
    payload = result(
        slot.seed, ended="game_over", won=False, phase="game_over", max_ante=8
    )
    orphan = RunFactory(runs_root, panel, "deepseek-flash").make(
        slot.seed,
        result_overrides={
            "ended": "game_over",
            "won": False,
            "phase": "game_over",
            "max_ante": 8,
        },
        events=[terminal_events(payload)[1]],
        transcript_data=wrap_up_transcript(
            payload, legal=["balatro_play_hand(card_ids)"]
        ),
    )

    with pytest.raises(run_panel.PanelError, match="transcript reports an error"):
        run_panel.run_panel(
            path,
            "deepseek-flash",
            adopt_orphan=orphan.name,
            launcher=no_launch,
        )
    state = json.loads(
        (path.parent / "deepseek-flash.json").read_text(encoding="utf-8")
    )
    assert state == [first.calls[0].run_dir.name]


def test_resume_rejects_a_tampered_wrap_up(tmp_path: Path) -> None:
    path = make_panel(tmp_path)
    panel = run_panel.load_panel(path)
    runs_root = path.parent.parent
    first = FakeLauncher(runs_root, panel, "deepseek-flash")
    assert run_panel.run_panel(path, "deepseek-flash", limit=1, launcher=first) == 0

    slot = panel.slots[1]
    orphan = wrap_up_run(
        RunFactory(runs_root, panel, "deepseek-flash"),
        slot,
        ended="game_over",
        won=False,
        phase="game_over",
        max_ante=8,
    )
    assert (
        run_panel.run_panel(
            path,
            "deepseek-flash",
            adopt_orphan=orphan.name,
            launcher=no_launch,
        )
        == 0
    )

    transcript_path = orphan / "transcript.json"
    transcript = json.loads(transcript_path.read_text(encoding="utf-8"))
    transcript["error"] = "a different provider failure"
    transcript_path.write_text(json.dumps(transcript), encoding="utf-8")

    with pytest.raises(run_panel.PanelError, match="transcript reports an error"):
        run_panel.run_panel(path, "deepseek-flash", launcher=no_launch)


def test_live_run_with_an_unverified_wrap_up_halts(tmp_path: Path) -> None:
    path = make_panel(tmp_path)
    panel = run_panel.load_panel(path)
    runs_root = path.parent.parent
    slot = panel.slots[0]
    payload = result(
        slot.seed, ended="game_over", won=False, phase="game_over", max_ante=8
    )
    launcher = FakeLauncher(
        runs_root,
        panel,
        "deepseek-flash",
        failures={
            1: {
                "result_overrides": {
                    "ended": "game_over",
                    "won": False,
                    "phase": "game_over",
                    "max_ante": 8,
                },
                "events": [terminal_events(payload)[1]],
                "transcript_data": wrap_up_transcript(
                    payload, legal=["balatro_play_hand(card_ids)"]
                ),
            }
        },
    )

    with pytest.raises(run_panel.PanelError, match="transcript reports an error"):
        run_panel.run_panel(path, "deepseek-flash", launcher=launcher)
    assert not (path.parent / "deepseek-flash.json").exists()


def test_agent_exit_verifier_failure_is_generic(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = make_panel(tmp_path)
    panel = run_panel.load_panel(path)
    slot = panel.slots[0]
    runs_root = path.parent.parent
    factory = RunFactory(runs_root, panel, "deepseek-flash")
    run_dir = factory.make(slot.seed)
    sentinel = "PRIVATE_RUNTIME_TEXT"
    install_agent_exit(monkeypatch, RuntimeError(sentinel))

    with pytest.raises(run_panel.PanelError) as info:
        run_panel._verify_run(
            run_dir, slot, label="batch-1-deepseek-flash", runs_root=runs_root
        )
    assert sentinel not in str(info.value)


def test_full_campaign_uses_five_sequences_of_twenty(tmp_path: Path) -> None:
    path = make_panel(tmp_path)
    panel = run_panel.load_panel(path)
    runs_root = path.parent.parent
    launcher = FakeLauncher(runs_root, panel, "deepseek-flash")

    assert run_panel.run_panel(path, "deepseek-flash", launcher=launcher) == 0

    state = json.loads(
        (path.parent / "deepseek-flash.json").read_text(encoding="utf-8")
    )
    assert len(state) == 100
    assert state == [call.run_dir.name for call in launcher.calls]
    assert [call.slot.seed for call in launcher.calls] == [
        slot.seed for slot in panel.slots
    ]
    projects = [call.project for call in launcher.calls]
    assert len(set(projects)) == 5
    for sequence in range(5):
        assert len(set(projects[sequence * 20 : (sequence + 1) * 20])) == 1
    project_map = json.loads(
        (path.parent / "deepseek-flash.state.json").read_text(encoding="utf-8")
    )["projects"]
    assert sorted(project_map.values()) == sorted(set(projects))


def test_limit_one_then_adopt_orphan_without_replaying(tmp_path: Path) -> None:
    path = make_panel(tmp_path)
    panel = run_panel.load_panel(path)
    runs_root = path.parent.parent
    state_path = path.parent / "deepseek-flash.json"

    first = FakeLauncher(runs_root, panel, "deepseek-flash")
    assert run_panel.run_panel(path, "deepseek-flash", limit=1, launcher=first) == 0
    assert len(first.calls) == 1

    orphan = RunFactory(runs_root, panel, "deepseek-flash").make(
        panel.slots[1].seed
    )
    with pytest.raises(run_panel.PanelError, match="--adopt-orphan"):
        run_panel.run_panel(path, "deepseek-flash", launcher=no_launch)

    assert (
        run_panel.run_panel(
            path,
            "deepseek-flash",
            adopt_orphan=orphan.name,
            launcher=no_launch,
        )
        == 0
    )
    state = json.loads(state_path.read_text(encoding="utf-8"))
    assert state == [first.calls[0].run_dir.name, orphan.name]

    resume = FakeLauncher(runs_root, panel, "deepseek-flash")
    assert run_panel.run_panel(path, "deepseek-flash", limit=1, launcher=resume) == 0
    assert resume.calls[0].slot.seed == panel.slots[2].seed
    assert resume.calls[0].project == first.calls[0].project


def test_interruption_after_capture_allows_orphan_adoption(tmp_path: Path) -> None:
    path = make_panel(tmp_path)
    panel = run_panel.load_panel(path)
    runs_root = path.parent.parent
    state_path = path.parent / "deepseek-flash.json"

    interrupted = FakeLauncher(
        runs_root, panel, "deepseek-flash", interrupt_at=2
    )
    with pytest.raises(KeyboardInterrupt):
        run_panel.run_panel(path, "deepseek-flash", launcher=interrupted)
    state = json.loads(state_path.read_text(encoding="utf-8"))
    assert state == [interrupted.calls[0].run_dir.name]
    orphan = interrupted.calls[1].run_dir

    assert (
        run_panel.run_panel(
            path,
            "deepseek-flash",
            adopt_orphan=orphan.name,
            launcher=no_launch,
        )
        == 0
    )
    state = json.loads(state_path.read_text(encoding="utf-8"))
    assert state == [interrupted.calls[0].run_dir.name, orphan.name]

    resume = FakeLauncher(runs_root, panel, "deepseek-flash")
    run_panel.run_panel(path, "deepseek-flash", limit=1, launcher=resume)
    assert resume.calls[0].slot.seed == panel.slots[2].seed


def test_anomaly_halts_and_recovery_restarts_only_that_sequence(tmp_path: Path) -> None:
    path = make_panel(tmp_path)
    panel = run_panel.load_panel(path)
    runs_root = path.parent.parent
    state_path = path.parent / "deepseek-flash.json"

    broken = FakeLauncher(
        runs_root,
        panel,
        "deepseek-flash",
        failures={3: {"result_overrides": {"deck": "b_blue"}}},
    )
    with pytest.raises(run_panel.PanelError):
        run_panel.run_panel(path, "deepseek-flash", launcher=broken)
    assert len(broken.calls) == 3
    state = json.loads(state_path.read_text(encoding="utf-8"))
    assert state == [call.run_dir.name for call in broken.calls[:2]]
    old_dirs = [call.run_dir for call in broken.calls]

    with pytest.raises(run_panel.PanelError, match="--adopt-orphan"):
        run_panel.run_panel(path, "deepseek-flash", launcher=no_launch)

    recovery = FakeLauncher(runs_root, panel, "deepseek-flash")
    assert (
        run_panel.run_panel(
            path,
            "deepseek-flash",
            limit=1,
            recover_sequence=1,
            launcher=recovery,
        )
        == 0
    )
    assert recovery.calls[0].project != broken.calls[0].project
    state = json.loads(state_path.read_text(encoding="utf-8"))
    assert state == [recovery.calls[0].run_dir.name]
    assert all(run_dir.is_dir() for run_dir in old_dirs)

    resume = FakeLauncher(runs_root, panel, "deepseek-flash")
    run_panel.run_panel(path, "deepseek-flash", limit=2, launcher=resume)
    assert [call.slot.seed for call in resume.calls] == [
        panel.slots[1].seed,
        panel.slots[2].seed,
    ]
    assert all(call.project == recovery.calls[0].project for call in resume.calls)


def test_recovery_skips_damaged_sequence_but_verifies_others(tmp_path: Path) -> None:
    path = make_panel(tmp_path)
    panel = run_panel.load_panel(path)
    runs_root = path.parent.parent
    state_path = path.parent / "deepseek-flash.json"

    first = FakeLauncher(runs_root, panel, "deepseek-flash")
    run_panel.run_panel(path, "deepseek-flash", limit=21, launcher=first)
    state = json.loads(state_path.read_text(encoding="utf-8"))
    assert len(state) == 21
    old_dirs = [runs_root / run_id for run_id in state]

    events_path = runs_root / state[0] / "events.jsonl"
    events = [json.loads(line) for line in events_path.read_text().splitlines()]
    events[-1]["state"]["state_hash"] = "tampered"
    events_path.write_text(
        "".join(json.dumps(item) + "\n" for item in events), encoding="utf-8"
    )

    with pytest.raises(run_panel.PanelError, match="agent-exit verification"):
        run_panel.run_panel(path, "deepseek-flash", launcher=no_launch)

    recovery = FakeLauncher(runs_root, panel, "deepseek-flash")
    assert (
        run_panel.run_panel(
            path,
            "deepseek-flash",
            limit=1,
            recover_sequence=1,
            launcher=recovery,
        )
        == 0
    )
    after = json.loads(state_path.read_text(encoding="utf-8"))
    assert after == [recovery.calls[0].run_dir.name, state[20]]
    assert recovery.calls[0].project != first.calls[0].project
    assert all(run_dir.is_dir() for run_dir in old_dirs)

    events_path = runs_root / after[1] / "events.jsonl"
    events = [json.loads(line) for line in events_path.read_text().splitlines()]
    events[-1]["state"]["state_hash"] = "tampered"
    events_path.write_text(
        "".join(json.dumps(item) + "\n" for item in events), encoding="utf-8"
    )
    with pytest.raises(run_panel.PanelError, match="agent-exit verification"):
        run_panel.run_panel(
            path, "deepseek-flash", recover_sequence=1, launcher=no_launch
        )


def test_missing_history_volumes_block_resume_and_adoption(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = make_panel(tmp_path)
    panel = run_panel.load_panel(path)
    runs_root = path.parent.parent
    first = FakeLauncher(runs_root, panel, "deepseek-flash")
    run_panel.run_panel(path, "deepseek-flash", limit=2, launcher=first)

    monkeypatch.setattr(run_panel, "_history_volumes_present", lambda project: False)
    with pytest.raises(run_panel.PanelError, match="history volumes"):
        run_panel.run_panel(path, "deepseek-flash", launcher=no_launch)

    orphan = RunFactory(runs_root, panel, "deepseek-flash").make(panel.slots[2].seed)
    with pytest.raises(run_panel.PanelError, match="history volumes"):
        run_panel.run_panel(
            path,
            "deepseek-flash",
            adopt_orphan=orphan.name,
            launcher=no_launch,
        )

    recovery = FakeLauncher(runs_root, panel, "deepseek-flash")
    run_panel.run_panel(
        path,
        "deepseek-flash",
        limit=1,
        recover_sequence=1,
        launcher=recovery,
    )
    assert recovery.calls[0].project != first.calls[0].project


def test_private_binding_blocks_model_change_and_new_batch_allows_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = make_panel(tmp_path, models=["my-alias"])
    panel = run_panel.load_panel(path)
    runs_root = path.parent.parent
    first = FakeLauncher(runs_root, panel, "my-alias")
    run_panel.run_panel(path, "my-alias", limit=1, launcher=first)
    binding = (path.parent / "my-alias.state.json").read_text(encoding="utf-8")
    assert "private/model-a" not in binding
    assert "private-provider" not in binding

    monkeypatch.setenv("MODEL", "private/model-b")
    with pytest.raises(run_panel.PanelError, match="binding differs") as info:
        run_panel.run_panel(path, "my-alias", launcher=no_launch)
    assert "private/model-a" not in str(info.value)
    assert "private/model-b" not in str(info.value)

    runs2 = tmp_path / "runs2"
    published2 = tmp_path / "published2"
    runs2.mkdir()
    published2.mkdir()
    path2 = run_panel.init_panel(
        "batch-2",
        runs_dir=runs2,
        results_dir=published2,
        models=["my-alias"],
        seed_factory=SeedQueue([seed_at(index) for index in range(100)]),
    )
    panel2 = run_panel.load_panel(path2)
    second = FakeLauncher(runs2, panel2, "my-alias")
    assert run_panel.run_panel(path2, "my-alias", limit=1, launcher=second) == 0


def test_mismatched_run_root_fails_before_launch(tmp_path: Path) -> None:
    path = make_panel(tmp_path)
    with pytest.raises(run_panel.PanelError, match="runs directory"):
        run_panel.run_panel(
            path,
            "deepseek-flash",
            runner=ROOT / "run-bench.sh",
            repo_root=ROOT,
        )
    assert not (path.parent / "deepseek-flash.state.json").exists()


def test_same_key_cannot_run_twice(tmp_path: Path) -> None:
    path = make_panel(tmp_path)
    lock_path = path.parent / "deepseek-flash.lock"
    handle = lock_path.open("a+", encoding="utf-8")
    try:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        with pytest.raises(run_panel.PanelError, match="already running"):
            run_panel.run_panel(path, "deepseek-flash", launcher=no_launch)
    finally:
        fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
        handle.close()


def test_resume_reverifies_accepted_runs(tmp_path: Path) -> None:
    path = make_panel(tmp_path)
    panel = run_panel.load_panel(path)
    runs_root = path.parent.parent
    launcher = FakeLauncher(runs_root, panel, "deepseek-flash")
    run_panel.run_panel(path, "deepseek-flash", limit=1, launcher=launcher)

    events_path = launcher.calls[0].run_dir / "events.jsonl"
    events = [json.loads(line) for line in events_path.read_text().splitlines()]
    events[-1]["state"]["state_hash"] = "tampered"
    events_path.write_text(
        "".join(json.dumps(item) + "\n" for item in events), encoding="utf-8"
    )

    with pytest.raises(run_panel.PanelError, match="agent-exit verification"):
        run_panel.run_panel(path, "deepseek-flash", launcher=no_launch)


def test_state_rejects_duplicates_and_out_of_order(tmp_path: Path) -> None:
    path = make_panel(tmp_path)
    panel = run_panel.load_panel(path)
    runs_root = path.parent.parent
    launcher = FakeLauncher(runs_root, panel, "deepseek-flash")
    run_panel.run_panel(path, "deepseek-flash", limit=3, launcher=launcher)
    state_path = path.parent / "deepseek-flash.json"
    state = json.loads(state_path.read_text(encoding="utf-8"))

    with pytest.raises(run_panel.PanelError, match="duplicate"):
        run_panel._read_state(
            _write_state_file(state_path, [state[0], state[0], state[1]]),
            panel=panel,
            key="deepseek-flash",
            runs_root=runs_root,
        )
    with pytest.raises(run_panel.PanelError, match="seed order"):
        run_panel._read_state(
            _write_state_file(state_path, [state[1], state[0]]),
            panel=panel,
            key="deepseek-flash",
            runs_root=runs_root,
        )


def _write_state_file(path: Path, data: list[str]) -> Path:
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def test_run_bench_environment_forwards_private_model_and_thinking(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = make_panel(tmp_path)
    panel = run_panel.load_panel(path)
    log_path = tmp_path / "runner-log.json"
    config = tmp_path / "pi-config"
    config.mkdir()
    runner = tmp_path / "fake-run-bench.py"
    runner.write_text(
        textwrap.dedent(
            """\
            #!/usr/bin/env python3
            import json
            import os
            import sys
            from pathlib import Path

            args = sys.argv
            seed = args[args.index("--seed") + 1]
            runs = Path(os.environ["PANEL_RUNS_DIR"])
            label = os.environ["LABEL"]
            run_dir = runs / f"20261212-000000Z-{label}-{seed}"
            run_dir.mkdir(parents=True)
            (run_dir / "server-result.json").write_text(json.dumps({
                "schema": "balatro-bench/result/1",
                "seed": seed,
                "deck": "b_red",
                "stake": 1,
                "ended": "game_over",
                "won": False,
                "phase": "game_over",
                "max_ante": 4,
                "rounds_played": 8,
                "best_hand": 1234,
                "best_hand_name": "Flush",
                "hands_played": 20,
                "dollars": 10,
                "blinds_seen": 8,
                "steps": 1,
                "tool_calls": 1,
                "invalid_tool_calls": 0,
                "state_hash": "abc123",
            }) + "\\n")
            (run_dir / "events.jsonl").write_text(json.dumps({
                "seq": 1,
                "ts": "2026-12-12T00:00:00+00:00",
                "kind": "tool",
                "name": "balatro_select_blind",
                "arguments": {},
                "ok": True,
                "error": None,
                "duration_ms": 1.0,
                "state": {"state_hash": "abc123"},
                "replay": {"phase": "selecting_hand"},
            }) + "\\n")
            payload = json.loads((run_dir / "server-result.json").read_text())
            tool = json.loads((run_dir / "events.jsonl").read_text())
            tool.update(seq=2, state={"steps": 1, "state_hash": payload["state_hash"]})
            run = {"seed": seed, "deck": "b_red", "stake": 1}
            events = [
                {
                    "seq": 1,
                    "kind": "lifecycle",
                    "name": "start",
                    "ok": True,
                    "state": {"steps": 0, "state_hash": payload["state_hash"]},
                    "replay": {"phase": "blind_select", "ante": 1},
                    "run": run,
                },
                tool,
                {
                    "seq": 3,
                    "kind": "lifecycle",
                    "name": "result",
                    "ok": True,
                    "state": {"steps": 1, "state_hash": payload["state_hash"]},
                    "replay": {"phase": "game_over", "ante": 4},
                    "result": payload,
                    "run": run,
                },
            ]
            (run_dir / "events.jsonl").write_text(
                "".join(json.dumps(item) + chr(10) for item in events)
            )
            (run_dir / "transcript.json").write_text(json.dumps({
                "client": "pi",
                "final_text": "done",
                "tool_calls": [],
                "error": None,
                "usage": {
                    "input": 100,
                    "output": 50,
                    "cacheRead": 20,
                    "cacheWrite": 5,
                    "reasoning": 10,
                    "requests": 2,
                },
                "raw_events": [],
            }) + "\\n")
            keys = [
                "CLIENT", "HISTORY", "THINKING", "DECK", "STAKE", "WIKI",
                "GUIDANCE", "LABEL", "COMPOSE_PROJECT_NAME", "RESET_VOLUMES",
                "MAX_STEPS", "MODEL", "PROVIDER", "CLIENT_CONFIG",
                "BALATRO_BENCH_PI_MODEL", "BALATRO_BENCH_PI_PROVIDER",
                "BALATRO_BENCH_PI_THINKING", "BALATRO_BENCH_PI_API_KEY",
                "BALATRO_BENCH_PI_BASE_URL",
            ]
            Path(os.environ["PANEL_FAKE_LOG"]).write_text(json.dumps({
                "argv": args,
                "env": {key: os.environ.get(key) for key in keys},
            }) + "\\n")
            sys.exit(int(os.environ.get("PANEL_FAKE_EXIT", "0")))
            """
        ),
        encoding="utf-8",
    )
    runner.chmod(0o755)

    monkeypatch.setenv("PANEL_FAKE_LOG", str(log_path))
    monkeypatch.setenv("MODEL", "private/other-model")
    monkeypatch.setenv("PROVIDER", "private-provider")
    monkeypatch.setenv("CLIENT_CONFIG", str(config))
    monkeypatch.setenv("THINKING", "low")
    monkeypatch.setenv("HISTORY", "0")
    monkeypatch.setenv("RESET_VOLUMES", "1")
    monkeypatch.setenv("API_KEY", "fake-key")
    monkeypatch.setenv("BASE_URL", "https://private.invalid/v1")

    assert (
        run_panel.run_panel(
            path,
            "deepseek-flash",
            limit=1,
            runner=runner,
            repo_root=tmp_path,
        )
        == 0
    )

    logged = json.loads(log_path.read_text(encoding="utf-8"))
    env = logged["env"]
    argv = logged["argv"]
    assert env["CLIENT"] == "pi"
    assert env["HISTORY"] == "1"
    assert env["THINKING"] == "max"
    assert env["DECK"] == "b_red"
    assert env["STAKE"] == "1"
    assert env["WIKI"] == "1"
    assert env["GUIDANCE"] == "0"
    assert env["LABEL"] == "batch-1-deepseek-flash"
    assert env["RESET_VOLUMES"] == "0"
    assert env["MAX_STEPS"] == ""
    assert env["MODEL"] == "private/other-model"
    assert env["PROVIDER"] == "private-provider"
    assert env["CLIENT_CONFIG"] == str(config)
    assert env["BALATRO_BENCH_PI_MODEL"] == "private/other-model"
    assert env["BALATRO_BENCH_PI_PROVIDER"] == "private-provider"
    assert env["BALATRO_BENCH_PI_THINKING"] == "max"
    assert env["BALATRO_BENCH_PI_API_KEY"] == "fake-key"
    assert env["BALATRO_BENCH_PI_BASE_URL"] == "https://private.invalid/v1"
    assert argv[argv.index("--seed") + 1] == panel.slots[0].seed
    assert argv[argv.index("--deck") + 1] == "b_red"
    assert argv[argv.index("--stake") + 1] == "1"
    assert argv[argv.index("--max-steps") + 1] == ""

    binding = (path.parent / "deepseek-flash.state.json").read_text(encoding="utf-8")
    assert "private/other-model" not in binding
    assert "private-provider" not in binding
    state = json.loads(
        (path.parent / "deepseek-flash.json").read_text(encoding="utf-8")
    )
    assert len(state) == 1

    monkeypatch.setenv("PANEL_FAKE_EXIT", "1")
    with pytest.raises(run_panel.PanelError, match="--adopt-orphan"):
        run_panel.run_panel(
            path,
            "hy-flash",
            limit=1,
            runner=runner,
            repo_root=tmp_path,
        )
    attempts = run_panel._matching_attempts(
        path.parent.parent, "batch-1-hy-flash", panel.slots[0].seed
    )
    assert len(attempts) == 1
    assert (path.parent.parent / attempts[0]).is_dir()
    assert not (path.parent / "hy-flash.json").exists()

    assert (
        run_panel.run_panel(
            path,
            "hy-flash",
            adopt_orphan=attempts[0],
            launcher=no_launch,
        )
        == 0
    )
    assert json.loads(
        (path.parent / "hy-flash.json").read_text(encoding="utf-8")
    ) == [attempts[0]]


def test_cli_init_accepts_public_keys(tmp_path: Path) -> None:
    code = run_panel.main(
        [
            "init",
            "--batch-id",
            "cli-batch",
            "--models",
            "my-alias,other",
            "--runs-dir",
            str(tmp_path / "runs"),
            "--results-dir",
            str(tmp_path / "published"),
        ]
    )
    assert code == 0
    path = tmp_path / "runs" / "cli-batch" / "panel.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["models"] == ["my-alias", "other"]
