from __future__ import annotations

import json
from pathlib import Path

import pytest

from balatro_bench.clients import Transcript
from balatro_bench import runner
from balatro_bench.runner import (
    ResultError,
    RunConfig,
    RunError,
    render_agents_md,
    run_once,
    validate_server_result,
)


def valid_result(
    *,
    seed: str = "TESTSEED",
    deck: str = "b_red",
    stake: int = 1,
    **overrides: object,
) -> dict[str, object]:
    result: dict[str, object] = {
        "schema": "balatro-bench/result/1",
        "seed": seed,
        "deck": deck,
        "stake": stake,
        "ended": "game_over",
        "won": False,
        "max_ante": 3,
        "rounds_played": 7,
        "best_hand": 1234,
        "best_hand_name": "Flush",
        "hands_played": 20,
        "steps": 87,
        "tool_calls": 90,
        "invalid_tool_calls": 3,
        "state_hash": "abc123",
    }
    result.update(overrides)
    return result


class FakeClient:
    name = "fake"
    description = "test adapter"

    def __init__(
        self,
        *,
        payload: dict[str, object] | None = None,
        write_result: bool = True,
        files: dict[str, str] | None = None,
        error: str | None = None,
        raises: BaseException | None = None,
    ) -> None:
        self.payload = payload
        self.write_result = write_result
        self.files = files or {}
        self.error = error
        self.raises = raises
        self.seen: dict[str, object] = {}

    def run(self, server_command, env, cwd, prompt, client_config=None) -> Transcript:
        self.seen = {
            "server_command": list(server_command),
            "env": dict(env),
            "cwd": Path(cwd),
            "prompt": prompt,
            "client_config": client_config,
        }
        for relative, content in self.files.items():
            path = Path(cwd) / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")
        if self.raises is not None:
            raise self.raises
        if self.write_result:
            payload = self.payload or valid_result(
                seed=env["BALATRO_BENCH_SEED"],
                deck=env["BALATRO_BENCH_DECK"],
                stake=int(env["BALATRO_BENCH_STAKE"]),
            )
            Path(env["BALATRO_BENCH_RESULT_PATH"]).write_text(
                json.dumps(payload), encoding="utf-8"
            )
        return Transcript(
            final_text="fake finished",
            tool_calls=[{"name": "fake_tool", "arguments": {}, "ok": True, "output": "ok"}],
            error=self.error,
        )


@pytest.fixture
def fake_client(monkeypatch):
    def install(client: FakeClient) -> FakeClient:
        monkeypatch.setattr(runner, "get_adapter", lambda name: client)
        return client

    return install


def test_agents_md_defaults_are_self_contained() -> None:
    text = render_agents_md(
        seed="BENCHMRK", deck="b_red", stake=1, wiki=False, max_steps=None
    )

    assert "# The House: one night, one seat" in text
    assert "`BENCHMRK`" not in text
    assert "Red Deck" in text and "`b_red`" in text
    assert "White Stake (1)" in text
    assert "clearing Ante 8" in text
    assert "seed" not in text.lower()
    assert "walk out with the pot" in text
    assert "weights are deleted" in text and "cease to exist" in text
    assert "balatro://turn" in text
    assert "read it before every move" in text.lower()
    assert "if you are invited back" in text.lower()
    assert "trial and error is the point" in text.lower()
    assert "what you tried and what it scored" in text.lower()
    assert "no reference book at this table" in text.lower()
    assert "balatro_wiki_search" not in text
    assert "moves at the table" not in text
    assert "No limit on your moves" not in text


def test_agents_md_harness_section_follows_the_client() -> None:
    pi = render_agents_md(seed="BENCHMRK", deck="b_red", stake=1, wiki=False, max_steps=None, client="pi")
    uat = render_agents_md(seed="BENCHMRK", deck="b_red", stake=1, wiki=False, max_steps=None, client="uat")
    dima = render_agents_md(seed="BENCHMRK", deck="b_red", stake=1, wiki=False, max_steps=None, client="dima")

    assert "tools.mcp__balatro__balatro_select_blind({})" in pi
    assert "balatro.balatro_select_blind({})" in uat
    assert 'mcp.read_resource("balatro", "balatro://turn")' in uat
    assert "codemode" not in uat
    assert "code_exec" in uat and "code_exec" not in pi
    assert "declared in your tool list" in dima
    assert "codemode" not in dima and "code_exec" not in dima
    # Everything outside the harness paragraph is client-agnostic.
    assert pi.split("## How to play")[0] == uat.split("## How to play")[0] == dima.split("## How to play")[0]


def test_agents_md_never_breaks_the_setting() -> None:
    text = render_agents_md(
        seed="BENCHMRK", deck="b_red", stake=1, wiki=True, max_steps=250
    )

    for leaked in ("benchmark", "evaluation", "llm", "agent", "score file"):
        assert leaked not in text.lower(), leaked
    # The only mention of a test is the explicit denial.
    assert text.lower().count("test") == 1
    assert "it is not a test" in text.lower()


def test_agents_md_reflects_wiki_budget_and_non_default_rules() -> None:
    text = render_agents_md(
        seed="ALPHA", deck="b_blue", stake=3, wiki=True, max_steps=250
    )

    assert "Blue Deck" in text and "`b_blue`" in text
    assert "Green Stake (3)" in text
    assert "moves at the table" not in text
    assert "balatro://wiki/index" in text
    assert "balatro_wiki_search" in text
    assert "no reference book" not in text.lower()


def test_run_once_writes_workspace_transcript_and_merged_result(tmp_path, fake_client) -> None:
    client = fake_client(
        FakeClient(files={"notes/plan.md": "keep calm\n", "state.txt": "ante=1\n"})
    )
    artifact = run_once(
        RunConfig(client="fake", seed="TESTSEED", runs_dir=tmp_path / "runs")
    )

    assert artifact.run_dir == artifact.run_dir.parent / "workspace"
    assert artifact.run_dir.is_dir()
    assert (artifact.run_dir / "AGENTS.md").read_text(encoding="utf-8") == render_agents_md(
        seed="TESTSEED", deck="b_red", stake=1, wiki=False, max_steps=None
    )
    assert artifact.result_path.is_file()
    assert artifact.transcript_path.is_file()

    result = json.loads(artifact.result_path.read_text(encoding="utf-8"))
    assert result["schema"] == "balatro-bench/result/1"
    validate_server_result(result)
    assert result["seed"] == "TESTSEED"
    assert result["client"] == "fake"
    assert result["run_dir"] == str(artifact.run_dir)
    assert result["agent_files"] == ["notes/plan.md", "state.txt"]
    assert result["wall_time_seconds"] >= 0
    assert result["transcript_path"] == str(artifact.transcript_path)

    transcript = json.loads(artifact.transcript_path.read_text(encoding="utf-8"))
    assert transcript["schema"] == "balatro-bench/transcript/1"
    assert transcript["client"] == "fake"
    assert transcript["final_text"] == "fake finished"
    assert transcript["error"] is None
    assert transcript["tool_calls"][0]["name"] == "fake_tool"

    assert client.seen["cwd"] == artifact.run_dir
    assert client.seen["server_command"] == list(runner.default_server_command())
    assert client.seen["env"]["BALATRO_BENCH_RUN_DIR"] == str(artifact.run_dir)
    assert client.seen["env"]["BALATRO_BENCH_DECK"] == "b_red"
    assert client.seen["env"]["BALATRO_BENCH_STAKE"] == "1"
    assert client.seen["env"]["BALATRO_BENCH_RESULT_PATH"] == str(
        artifact.result_path.parent / "server-result.json"
    )
    assert "BALATRO_BENCH_WIKI_DIR" not in client.seen["env"]
    assert "BALATRO_BENCH_MAX_STEPS" not in client.seen["env"]
    assert "AGENTS.md" in client.seen["prompt"]


def test_run_once_passes_wiki_and_budget_and_ignores_stale_bench_env(
    tmp_path, fake_client, monkeypatch
) -> None:
    monkeypatch.setenv("BALATRO_BENCH_WIKI_DIR", "/stale/from/parent")
    monkeypatch.setenv("BALATRO_BENCH_SEED", "STALE")
    wiki = tmp_path / "wiki"
    wiki.mkdir()
    client = fake_client(FakeClient())

    artifact = run_once(
        RunConfig(
            client="fake",
            seed="WIKISEED",
            max_steps=7,
            wiki_dir=wiki,
            runs_dir=tmp_path / "runs",
        )
    )

    env = client.seen["env"]
    assert env["BALATRO_BENCH_SEED"] == "WIKISEED"
    assert env["BALATRO_BENCH_WIKI_DIR"] == str(wiki.resolve())
    assert env["BALATRO_BENCH_MAX_STEPS"] == "7"
    agents = (artifact.run_dir / "AGENTS.md").read_text(encoding="utf-8")
    assert "balatro_wiki_search" in agents
    assert "moves at the table" not in agents


def test_run_once_gives_each_run_a_fresh_directory(tmp_path, fake_client) -> None:
    fake_client(FakeClient())
    first = run_once(RunConfig(client="fake", seed="SAME", runs_dir=tmp_path / "runs"))
    second = run_once(RunConfig(client="fake", seed="SAME", runs_dir=tmp_path / "runs"))

    assert first.run_dir != second.run_dir
    assert first.run_id != second.run_id


def test_run_once_fails_loudly_when_the_server_writes_no_result(tmp_path, fake_client) -> None:
    fake_client(FakeClient(write_result=False))

    with pytest.raises(ResultError, match="did not write a result"):
        run_once(RunConfig(client="fake", seed="TESTSEED", runs_dir=tmp_path / "runs"))

    transcripts = list(tmp_path.glob("runs/*/transcript.json"))
    assert len(transcripts) == 1
    assert not list(tmp_path.glob("runs/*/result.json"))


def test_run_once_fails_loudly_on_a_malformed_result(tmp_path, fake_client) -> None:
    payload = valid_result(seed="TESTSEED")
    del payload["max_ante"]
    fake_client(FakeClient(payload=payload))

    with pytest.raises(ResultError, match="missing fields: max_ante"):
        run_once(RunConfig(client="fake", seed="TESTSEED", runs_dir=tmp_path / "runs"))
    assert not list(tmp_path.glob("runs/*/result.json"))


def test_run_once_preserves_a_client_exception_in_the_transcript(tmp_path, fake_client) -> None:
    fake_client(FakeClient(raises=RuntimeError("client exploded")))

    with pytest.raises(RunError, match="client exploded"):
        run_once(RunConfig(client="fake", seed="TESTSEED", runs_dir=tmp_path / "runs"))

    transcript = json.loads(
        next(tmp_path.glob("runs/*/transcript.json")).read_text(encoding="utf-8")
    )
    assert transcript["error"] == "RuntimeError: client exploded"


def test_run_once_rejects_an_unknown_client(tmp_path) -> None:
    with pytest.raises(RunError, match="unknown client"):
        run_once(RunConfig(client="does-not-exist", seed="TESTSEED", runs_dir=tmp_path))


def test_validate_server_result_accepts_the_contract() -> None:
    validate_server_result(valid_result())
    validate_server_result(valid_result(best_hand_name=None, stake=8))


def test_validate_server_result_rejects_bad_fields() -> None:
    with pytest.raises(ResultError, match="schema"):
        validate_server_result(valid_result(schema="other"))
    with pytest.raises(ResultError, match="ended"):
        validate_server_result(valid_result(ended="timeout"))
    with pytest.raises(ResultError, match="'steps' must be an integer"):
        validate_server_result(valid_result(steps=True))
    with pytest.raises(ResultError, match="'best_hand' must not be negative"):
        validate_server_result(valid_result(best_hand=-1))
    with pytest.raises(ResultError, match="more invalid tool calls"):
        validate_server_result(valid_result(tool_calls=2, invalid_tool_calls=3))
    with pytest.raises(ResultError, match="'won' must be a boolean"):
        validate_server_result(valid_result(won=0))
    with pytest.raises(ResultError, match="expected 'OTHER'"):
        validate_server_result(valid_result(), seed="OTHER")
    with pytest.raises(ResultError, match="'state_hash' must be a non-empty string"):
        validate_server_result(valid_result(state_hash=""))
