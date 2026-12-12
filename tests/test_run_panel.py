from __future__ import annotations

import fcntl
import importlib.util
import itertools
import json
import textwrap
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
_SPEC = importlib.util.spec_from_file_location(
    "run_panel_tool", ROOT / "tools" / "run_panel.py"
)
assert _SPEC is not None and _SPEC.loader is not None
run_panel = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = run_panel
_SPEC.loader.exec_module(run_panel)

_RUN_COUNTER = itertools.count(1)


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


def base_panel(batch_id: str = "batch-1") -> dict:
    return {
        "batch_id": batch_id,
        "sequences": [
            [seed_at(sequence * 20 + index) for index in range(20)]
            for sequence in range(5)
        ],
        "models": list(run_panel.MODELS),
        "pi_version": run_panel.PI_VERSION,
        "thinking": run_panel.THINKING,
        "max_steps": None,
    }


def write_panel(tmp_path: Path, data: dict, directory: str = "batch-1") -> Path:
    path = tmp_path / "runs" / directory / "panel.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def make_panel(
    tmp_path: Path,
    batch_id: str = "batch-1",
    seeds: list[str] | None = None,
) -> Path:
    runs = tmp_path / "runs"
    published = tmp_path / "published"
    runs.mkdir(parents=True, exist_ok=True)
    published.mkdir(parents=True, exist_ok=True)
    if seeds is None:
        seeds = [seed_at(index) for index in range(100)]
    return run_panel.init_panel(
        batch_id,
        runs_dir=runs,
        results_dir=published,
        seed_factory=SeedQueue(seeds),
    )


def event(*, replay: bool = True) -> dict:
    payload = {
        "seq": 1,
        "ts": "2026-12-12T00:00:00+00:00",
        "kind": "tool",
        "name": "balatro_select_blind",
        "arguments": {},
        "ok": True,
        "error": None,
        "duration_ms": 1.0,
        "state": {"state_hash": "abc123"},
    }
    if replay:
        payload["replay"] = {"phase": "selecting_hand", "ante": 1}
    return payload


def transcript(*, usage: dict | None = None, error: str | None = None) -> dict:
    return {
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
            "totalTokens": 999,
            "requests": 2,
        },
        "raw_events": [],
    }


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
        write_transcript: bool = True,
        transcript_data: dict | None = None,
        enriched: bool = False,
    ) -> Path:
        stamp = f"20261212-{next(_RUN_COUNTER):06d}Z"
        run_dir = self.runs_root / f"{stamp}-{self.label}-{seed}"
        run_dir.mkdir(parents=True)
        if write_result:
            (run_dir / "server-result.json").write_text(
                json.dumps(result(seed, **(result_overrides or {}))) + "\n",
                encoding="utf-8",
            )
        if write_events:
            payload = events if events is not None else [event()]
            (run_dir / "events.jsonl").write_text(
                "".join(json.dumps(item) + "\n" for item in payload),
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


class Launched:
    def __init__(
        self,
        slot: run_panel.Slot,
        project: str,
        run_dir: Path,
    ) -> None:
        self.sequence = slot.sequence
        self.index = slot.index
        self.seed = slot.seed
        self.project = project
        self.run_dir = run_dir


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
        self.calls: list[Launched] = []

    def __call__(self, slot: run_panel.Slot, project: str) -> Path:
        number = len(self.calls) + 1
        if self.interrupt_at == number:
            run_dir = self.factory.make(slot.seed)
            self.calls.append(Launched(slot, project, run_dir))
            raise KeyboardInterrupt
        run_dir = self.factory.make(slot.seed, **self.failures.get(number, {}))
        self.calls.append(Launched(slot, project, run_dir))
        return run_dir


def no_launch(slot: run_panel.Slot, project: str) -> Path:
    raise AssertionError(f"unexpected launch: sequence {slot.sequence} seed {slot.seed}")


def test_init_writes_exact_panel_and_refuses_a_second_write(tmp_path: Path) -> None:
    path = make_panel(tmp_path, "v2-test")

    data = json.loads(path.read_text(encoding="utf-8"))
    assert set(data) == {
        "batch_id",
        "sequences",
        "models",
        "pi_version",
        "thinking",
        "max_steps",
    }
    assert data["batch_id"] == "v2-test"
    assert data["models"] == ["deepseek-flash", "hy-flash", "muse-ember", "step-5"]
    assert data["pi_version"] == "1.10.0"
    assert data["thinking"] == "max"
    assert data["max_steps"] is None
    assert len(data["sequences"]) == 5
    assert all(len(sequence) == 20 for sequence in data["sequences"])

    seeds = [seed for sequence in data["sequences"] for seed in sequence]
    assert len(seeds) == 100
    assert len(set(seeds)) == 100
    assert all(run_panel.SEED_RE.fullmatch(seed) for seed in seeds)

    original = path.read_bytes()
    with pytest.raises(run_panel.PanelError, match="already exists"):
        make_panel(tmp_path, "v2-test")
    assert path.read_bytes() == original


def test_init_excludes_published_panels_local_panels_and_local_runs(
    tmp_path: Path,
) -> None:
    runs = tmp_path / "runs"
    published = tmp_path / "published"
    runs.mkdir()
    published.mkdir()
    excluded = [seed_at(index) for index in range(6)]

    (published / "manifest.json").write_text(
        json.dumps({"seeds": excluded[:2]}), encoding="utf-8"
    )
    nested = published / "batches" / "b" / "manifest.json"
    nested.parent.mkdir(parents=True)
    nested.write_text(json.dumps({"sequences": [[excluded[2]]]}), encoding="utf-8")

    old_panel = runs / "old" / "panel.json"
    old_panel.parent.mkdir(parents=True)
    old_panel.write_text(json.dumps({"sequences": [[excluded[3]]]}), encoding="utf-8")

    old_run = runs / f"20261212-000000Z-old-model-{excluded[4]}"
    old_run.mkdir()
    (old_run / "server-result.json").write_text(
        json.dumps({"seed": excluded[4]}), encoding="utf-8"
    )

    other_run = runs / f"20261212-000001Z-old-model-{excluded[5]}"
    other_run.mkdir()
    (other_run / "result.json").write_text(
        json.dumps({"seed": excluded[5]}), encoding="utf-8"
    )

    fresh = [seed_at(1000 + index) for index in range(100)]
    queue = SeedQueue(excluded + [excluded[0]] + fresh)
    path = run_panel.init_panel(
        "fresh",
        runs_dir=runs,
        results_dir=published,
        seed_factory=queue,
    )

    data = json.loads(path.read_text(encoding="utf-8"))
    seeds = [seed for sequence in data["sequences"] for seed in sequence]
    assert len(seeds) == 100
    assert set(seeds) == set(fresh)
    assert not (set(seeds) & set(excluded))
    assert queue.index == len(excluded) + 1 + len(fresh)


def test_cli_init_writes_the_panel(tmp_path: Path, capsys) -> None:
    code = run_panel.main(
        [
            "init",
            "--batch-id",
            "cli-batch",
            "--runs-dir",
            str(tmp_path / "runs"),
            "--results-dir",
            str(tmp_path / "published"),
        ]
    )
    output = capsys.readouterr().out

    assert code == 0
    panel_path = tmp_path / "runs" / "cli-batch" / "panel.json"
    assert panel_path.is_file()
    assert "wrote" in output
    data = json.loads(panel_path.read_text(encoding="utf-8"))
    assert data["batch_id"] == "cli-batch"
    assert len(data["sequences"]) == 5


@pytest.mark.parametrize(
    "batch_id",
    ["", "../x", "a/b", ".hidden", "-dash", "name with space", "x" * 65, 123],
)
def test_init_rejects_unsafe_batch_ids(tmp_path: Path, batch_id) -> None:
    with pytest.raises(run_panel.PanelError):
        run_panel.init_panel(
            batch_id,
            runs_dir=tmp_path / "runs",
            results_dir=tmp_path / "published",
            seed_factory=SeedQueue(),
        )


@pytest.mark.parametrize(
    "mutation",
    [
        pytest.param(lambda data: data.pop("max_steps"), id="missing-key"),
        pytest.param(lambda data: data.update(unexpected=True), id="extra-key"),
        pytest.param(lambda data: data.update(sequences=data["sequences"][:4]), id="four-sequences"),
        pytest.param(
            lambda data: data["sequences"][0].pop(),
            id="nineteen-seeds",
        ),
        pytest.param(
            lambda data: data["sequences"][1].__setitem__(0, data["sequences"][0][0]),
            id="duplicate-seed",
        ),
        pytest.param(
            lambda data: data["sequences"][0].__setitem__(0, "ABCDEI"),
            id="invalid-seed-letter",
        ),
        pytest.param(
            lambda data: data["sequences"][0].__setitem__(0, "abc123"),
            id="lowercase-seed",
        ),
        pytest.param(
            lambda data: data["sequences"][0].__setitem__(0, 123),
            id="non-string-seed",
        ),
        pytest.param(
            lambda data: data.update(models=list(reversed(data["models"]))),
            id="wrong-model-order",
        ),
        pytest.param(
            lambda data: data.update(models=data["models"][:3]),
            id="three-models",
        ),
        pytest.param(lambda data: data.update(pi_version="1.8.0"), id="wrong-pi"),
        pytest.param(lambda data: data.update(thinking="high"), id="wrong-thinking"),
        pytest.param(lambda data: data.update(max_steps=5000), id="step-limit"),
        pytest.param(lambda data: data.update(batch_id="batch-2"), id="batch-directory"),
    ],
)
def test_load_panel_rejects_non_official_shape(tmp_path: Path, mutation) -> None:
    data = base_panel()
    mutation(data)
    path = write_panel(tmp_path, data, directory="batch-1")
    with pytest.raises(run_panel.PanelError):
        run_panel.load_panel(path)


@pytest.mark.parametrize("ending", ["won", "game_over", "agent_exit", "step_budget"])
def test_verify_accepts_the_four_known_endings(tmp_path: Path, ending: str) -> None:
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
        run_dir,
        slot,
        label=f"{panel.batch_id}-deepseek-flash",
        runs_root=runs_root,
    )

    assert facts["ended"] == ending
    assert facts["run_id"] == run_dir.name
    assert facts["tokens"] == 175


def test_verify_allows_a_zero_move_agent_exit(tmp_path: Path) -> None:
    path = make_panel(tmp_path)
    panel = run_panel.load_panel(path)
    slot = panel.slots[0]
    runs_root = path.parent.parent
    factory = RunFactory(runs_root, panel, "deepseek-flash")
    initial = event()
    initial["name"] = "server_initial_state"
    run_dir = factory.make(
        slot.seed,
        result_overrides={"ended": "agent_exit", "tool_calls": 0},
        events=[initial],
    )

    facts = run_panel._verify_run(
        run_dir,
        slot,
        label=f"{panel.batch_id}-deepseek-flash",
        runs_root=runs_root,
    )

    assert facts["ended"] == "agent_exit"
    assert facts["tool_calls"] == 0


def test_verify_event_count_ignores_failed_post_game_calls(tmp_path: Path) -> None:
    path = make_panel(tmp_path)
    panel = run_panel.load_panel(path)
    slot = panel.slots[0]
    runs_root = path.parent.parent
    factory = RunFactory(runs_root, panel, "deepseek-flash")
    failed = event()
    failed.update(
        ok=False,
        error="The run is over (game_over); no further actions are accepted.",
    )
    failed.pop("replay", None)
    run_dir = factory.make(slot.seed, events=[event(), failed])

    facts = run_panel._verify_run(
        run_dir,
        slot,
        label=f"{panel.batch_id}-deepseek-flash",
        runs_root=runs_root,
    )

    assert facts["tool_calls"] == 1


@pytest.mark.parametrize(
    "changes",
    [
        pytest.param({"result_overrides": {"seed": seed_at(999)}}, id="wrong-seed"),
        pytest.param({"result_overrides": {"deck": "b_blue"}}, id="wrong-deck"),
        pytest.param({"result_overrides": {"stake": 2}}, id="wrong-stake"),
        pytest.param({"result_overrides": {"stake": True}}, id="boolean-stake"),
        pytest.param({"result_overrides": {"ended": "provider_error"}}, id="unknown-ending"),
        pytest.param(
            {"result_overrides": {"ended": "game_over", "won": True}},
            id="won-mismatch",
        ),
        pytest.param(
            {"result_overrides": {"ended": "game_over", "tool_calls": 0}},
            id="zero-move-terminal-run",
        ),
        pytest.param(
            {"result_overrides": {"tool_calls": 2}},
            id="event-count-mismatch",
        ),
        pytest.param({"write_result": False}, id="missing-result"),
        pytest.param({"write_events": False}, id="missing-events"),
        pytest.param({"events": [event(replay=False)]}, id="event-without-replay"),
        pytest.param({"enriched": True}, id="legacy-enriched"),
        pytest.param({"write_transcript": False}, id="missing-transcript"),
        pytest.param(
            {
                "transcript_data": transcript(
                    usage={
                        "input": 0,
                        "output": 0,
                        "cacheRead": 0,
                        "cacheWrite": 0,
                    }
                )
            },
            id="zero-usage",
        ),
        pytest.param(
            {"transcript_data": transcript(error="pi exited 1")},
            id="transcript-error",
        ),
        pytest.param({"result_overrides": {"state_hash": ""}}, id="empty-state-hash"),
        pytest.param(
            {"result_overrides": {"state_hash": "different"}},
            id="event-state-hash-mismatch",
        ),
        pytest.param(
            {"result_overrides": {"tool_calls": 5, "invalid_tool_calls": 6}},
            id="invalid-over-total",
        ),
    ],
)
def test_verify_rejects_untrustworthy_artifacts(
    tmp_path: Path, changes: dict
) -> None:
    path = make_panel(tmp_path)
    panel = run_panel.load_panel(path)
    slot = panel.slots[0]
    runs_root = path.parent.parent
    factory = RunFactory(runs_root, panel, "deepseek-flash")
    run_dir = factory.make(slot.seed, **changes)

    with pytest.raises(run_panel.PanelError):
        run_panel._verify_run(
            run_dir,
            slot,
            label=f"{panel.batch_id}-deepseek-flash",
            runs_root=runs_root,
        )


def test_run_plays_five_sequences_of_twenty(tmp_path: Path) -> None:
    path = make_panel(tmp_path)
    panel = run_panel.load_panel(path)
    runs_root = path.parent.parent
    launcher = FakeLauncher(runs_root, panel, "deepseek-flash")

    assert run_panel.run_panel(path, "deepseek-flash", launcher=launcher) == 0

    state_path = path.parent / "deepseek-flash.json"
    state = json.loads(state_path.read_text(encoding="utf-8"))
    assert len(state) == 100
    assert state == [call.run_dir.name for call in launcher.calls]
    assert [call.seed for call in launcher.calls] == [slot.seed for slot in panel.slots]
    assert [call.sequence for call in launcher.calls] == [
        sequence for sequence in range(1, 6) for _ in range(20)
    ]
    assert [call.index for call in launcher.calls] == [
        index for _ in range(5) for index in range(20)
    ]

    projects = [call.project for call in launcher.calls]
    assert len(set(projects)) == 5
    for sequence in range(5):
        assert len(set(projects[sequence * 20 : (sequence + 1) * 20])) == 1
    projects_data = json.loads(
        (path.parent / "deepseek-flash.projects.json").read_text(encoding="utf-8")
    )
    assert set(projects_data) == {"1", "2", "3", "4", "5"}
    assert sorted(projects_data.values()) == sorted(set(projects))
    for run_id in state:
        assert (runs_root / run_id).is_dir()


def test_limit_one_then_plain_resume_skips_the_accepted_game(tmp_path: Path) -> None:
    path = make_panel(tmp_path)
    panel = run_panel.load_panel(path)
    runs_root = path.parent.parent
    state_path = path.parent / "deepseek-flash.json"

    first = FakeLauncher(runs_root, panel, "deepseek-flash")
    assert run_panel.run_panel(path, "deepseek-flash", limit=1, launcher=first) == 0
    assert len(first.calls) == 1
    first_state = json.loads(state_path.read_text(encoding="utf-8"))
    assert first_state == [first.calls[0].run_dir.name]

    second = FakeLauncher(runs_root, panel, "deepseek-flash")
    assert run_panel.run_panel(path, "deepseek-flash", limit=2, launcher=second) == 0
    assert [call.seed for call in second.calls] == [
        panel.slots[1].seed,
        panel.slots[2].seed,
    ]
    assert second.calls[0].project == first.calls[0].project
    assert second.calls[0].run_dir.name != first.calls[0].run_dir.name
    state = json.loads(state_path.read_text(encoding="utf-8"))
    assert state == [first.calls[0].run_dir.name] + [
        call.run_dir.name for call in second.calls
    ]


def test_anomaly_halts_without_retry_and_recovery_resumes_without_extra_calls(
    tmp_path: Path,
) -> None:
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
    with pytest.raises(run_panel.PanelError, match="recover-sequence 1"):
        run_panel.run_panel(path, "deepseek-flash", launcher=broken)

    assert len(broken.calls) == 3
    state = json.loads(state_path.read_text(encoding="utf-8"))
    assert state == [call.run_dir.name for call in broken.calls[:2]]
    old_accepted = [call.run_dir for call in broken.calls[:2]]
    bad_run = broken.calls[2].run_dir
    assert bad_run.is_dir()

    with pytest.raises(run_panel.PanelError, match="unaccepted attempt"):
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
    assert len(recovery.calls) == 1
    assert recovery.calls[0].seed == panel.sequences[0][0]
    assert recovery.calls[0].project != broken.calls[0].project
    state = json.loads(state_path.read_text(encoding="utf-8"))
    assert state == [recovery.calls[0].run_dir.name]
    assert set(state).isdisjoint(call.run_dir.name for call in broken.calls[:2])

    ignored = json.loads(
        (path.parent / "deepseek-flash.recovery.json").read_text(encoding="utf-8")
    )
    assert set(ignored["1"]) == {
        call.run_dir.name for call in broken.calls
    }
    assert all(run_dir.is_dir() for run_dir in old_accepted + [bad_run])

    resume = FakeLauncher(runs_root, panel, "deepseek-flash")
    assert (
        run_panel.run_panel(path, "deepseek-flash", limit=2, launcher=resume) == 0
    )
    assert [call.seed for call in resume.calls] == [
        panel.slots[1].seed,
        panel.slots[2].seed,
    ]
    assert all(call.project == recovery.calls[0].project for call in resume.calls)
    assert resume.calls[1].run_dir != bad_run
    state = json.loads(state_path.read_text(encoding="utf-8"))
    assert state == [recovery.calls[0].run_dir.name] + [
        call.run_dir.name for call in resume.calls
    ]


def test_interruption_preserves_accepted_state_and_raw_attempt(tmp_path: Path) -> None:
    path = make_panel(tmp_path)
    panel = run_panel.load_panel(path)
    runs_root = path.parent.parent
    state_path = path.parent / "deepseek-flash.json"

    interrupted = FakeLauncher(
        runs_root, panel, "deepseek-flash", interrupt_at=3
    )
    with pytest.raises(KeyboardInterrupt):
        run_panel.run_panel(path, "deepseek-flash", launcher=interrupted)

    assert len(interrupted.calls) == 3
    state = json.loads(state_path.read_text(encoding="utf-8"))
    assert state == [call.run_dir.name for call in interrupted.calls[:2]]
    raw_attempt = interrupted.calls[2].run_dir
    assert raw_attempt.is_dir()

    with pytest.raises(run_panel.PanelError, match="unaccepted attempt"):
        run_panel.run_panel(path, "deepseek-flash", launcher=no_launch)

    recovery = FakeLauncher(runs_root, panel, "deepseek-flash")
    run_panel.run_panel(
        path,
        "deepseek-flash",
        limit=1,
        recover_sequence=1,
        launcher=recovery,
    )
    assert recovery.calls[0].project != interrupted.calls[0].project

    resume = FakeLauncher(runs_root, panel, "deepseek-flash")
    run_panel.run_panel(path, "deepseek-flash", limit=1, launcher=resume)
    assert resume.calls[0].seed == panel.slots[1].seed
    assert resume.calls[0].project == recovery.calls[0].project
    assert raw_attempt.is_dir()


def test_recovery_of_a_middle_sequence_keeps_later_sequences(tmp_path: Path) -> None:
    path = make_panel(tmp_path)
    panel = run_panel.load_panel(path)
    runs_root = path.parent.parent
    state_path = path.parent / "deepseek-flash.json"

    original = FakeLauncher(runs_root, panel, "deepseek-flash")
    run_panel.run_panel(path, "deepseek-flash", launcher=original)
    before = json.loads(state_path.read_text(encoding="utf-8"))
    before_projects = json.loads(
        (path.parent / "deepseek-flash.projects.json").read_text(encoding="utf-8")
    )
    old_sequence = [call.run_dir for call in original.calls[20:40]]

    recovery = FakeLauncher(runs_root, panel, "deepseek-flash")
    run_panel.run_panel(
        path,
        "deepseek-flash",
        recover_sequence=2,
        launcher=recovery,
    )

    assert [call.sequence for call in recovery.calls] == [2] * 20
    assert [call.seed for call in recovery.calls] == list(panel.sequences[1])
    after = json.loads(state_path.read_text(encoding="utf-8"))
    assert len(after) == 100
    assert after[:20] == before[:20]
    assert after[40:] == before[40:]
    assert set(after[20:40]).isdisjoint(before[20:40])
    assert after[20:40] == [call.run_dir.name for call in recovery.calls]
    assert all(run_dir.is_dir() for run_dir in old_sequence)

    after_projects = json.loads(
        (path.parent / "deepseek-flash.projects.json").read_text(encoding="utf-8")
    )
    assert after_projects["2"] != before_projects["2"]
    for sequence in ("1", "3", "4", "5"):
        assert after_projects[sequence] == before_projects[sequence]

    seeds = [
        json.loads((runs_root / run_id / "server-result.json").read_text(encoding="utf-8"))[
            "seed"
        ]
        for run_id in after
    ]
    assert seeds == [slot.seed for slot in panel.slots]
    ignored = json.loads(
        (path.parent / "deepseek-flash.recovery.json").read_text(encoding="utf-8")
    )
    assert set(ignored["2"]) == {call.run_dir.name for call in original.calls[20:40]}


def test_accepted_state_must_be_ordered_and_complete_per_sequence(tmp_path: Path) -> None:
    path = make_panel(tmp_path)
    panel = run_panel.load_panel(path)
    runs_root = path.parent.parent
    state_path = path.parent / "deepseek-flash.json"
    launcher = FakeLauncher(runs_root, panel, "deepseek-flash")
    run_panel.run_panel(path, "deepseek-flash", limit=3, launcher=launcher)
    state = json.loads(state_path.read_text(encoding="utf-8"))

    def read(ids: list[str]):
        state_path.write_text(json.dumps(ids), encoding="utf-8")
        return run_panel._read_state(
            state_path,
            panel=panel,
            key="deepseek-flash",
            runs_root=runs_root,
        )

    assert read(state)[0] == state
    with pytest.raises(run_panel.PanelError, match="duplicate"):
        read([state[0], state[0], state[1]])
    with pytest.raises(run_panel.PanelError, match="panel seed order"):
        read([state[1], state[0]])
    with pytest.raises(run_panel.PanelError, match="not a prefix"):
        read([state[0], state[2]])
    with pytest.raises(run_panel.PanelError, match="missing"):
        read([f"20261212-000000Z-batch-1-deepseek-flash-{panel.slots[0].seed}"])
    wrong_key = RunFactory(runs_root, panel, "hy-flash").make(panel.slots[0].seed)
    with pytest.raises(run_panel.PanelError, match="does not carry label"):
        read([wrong_key.name])


def test_the_same_key_cannot_run_twice(tmp_path: Path) -> None:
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


def test_run_panel_invokes_run_bench_with_the_official_environment(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = make_panel(tmp_path)
    panel = run_panel.load_panel(path)
    log_path = tmp_path / "runner-log.json"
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
            (run_dir / "transcript.json").write_text(json.dumps({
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
                "MAX_STEPS", "MODEL", "API_KEY", "BASE_URL",
            ]
            Path(os.environ["PANEL_FAKE_LOG"]).write_text(json.dumps({
                "argv": args,
                "env": {key: os.environ.get(key) for key in keys},
            }) + "\\n")
            print(f"run artifacts: {run_dir}")
            """
        ),
        encoding="utf-8",
    )
    runner.chmod(0o755)

    monkeypatch.setenv("PANEL_FAKE_LOG", str(log_path))
    monkeypatch.setenv("MODEL", "private-model")
    monkeypatch.setenv("API_KEY", "private-key")
    monkeypatch.setenv("BASE_URL", "https://private.invalid/v1")
    monkeypatch.setenv("THINKING", "low")
    monkeypatch.setenv("HISTORY", "0")
    monkeypatch.setenv("RESET_VOLUMES", "1")
    monkeypatch.delenv("CLIENT_CONFIG", raising=False)

    assert (
        run_panel.run_panel(
            path,
            "deepseek-flash",
            limit=1,
            runner=runner,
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
    assert env["MODEL"] == "private-model"
    assert env["API_KEY"] == "private-key"
    assert env["BASE_URL"] == "https://private.invalid/v1"
    assert argv[argv.index("--seed") + 1] == panel.slots[0].seed
    assert argv[argv.index("--deck") + 1] == "b_red"
    assert argv[argv.index("--stake") + 1] == "1"
    assert argv[argv.index("--max-steps") + 1] == ""

    projects = json.loads(
        (path.parent / "deepseek-flash.projects.json").read_text(encoding="utf-8")
    )
    assert env["COMPOSE_PROJECT_NAME"] == projects["1"]
    state = json.loads(
        (path.parent / "deepseek-flash.json").read_text(encoding="utf-8")
    )
    assert len(state) == 1
    assert (path.parent.parent / state[0]).is_dir()
