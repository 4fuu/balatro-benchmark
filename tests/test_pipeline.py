from __future__ import annotations

import json
from pathlib import Path

from balatro_bench.runner import RunArtifact, RunConfig, run_once


def _run(tmp_path: Path, seed: str, stub_command: list[str], **kwargs) -> RunArtifact:
    return run_once(
        RunConfig(
            client="scripted",
            seed=seed,
            runs_dir=tmp_path / "runs",
            server_command=stub_command,
            **kwargs,
        )
    )


def test_scripted_client_plays_a_full_run_through_stdio(tmp_path, stub_command) -> None:
    artifact = _run(tmp_path, "BENCHMRK", stub_command)

    result = artifact.result
    assert result["schema"] == "balatro-bench/result/1"
    assert result["seed"] == "BENCHMRK"
    assert result["ended"] == "game_over"
    assert result["won"] is False
    assert result["max_ante"] >= 1
    assert result["tool_calls"] >= 1
    assert result["invalid_tool_calls"] == 0
    assert result["state_hash"]

    transcript = json.loads(artifact.transcript_path.read_text(encoding="utf-8"))
    assert transcript["error"] is None
    assert len(transcript["tool_calls"]) == result["tool_calls"]
    assert all(call["ok"] for call in transcript["tool_calls"])
    assert transcript["tool_calls"][0]["name"] == "balatro_select_blind"
    assert transcript["tool_calls"][1]["name"] == "balatro_play_hand"
    assert transcript["tool_calls"][1]["arguments"]["card_ids"]


def test_two_runs_with_the_same_seed_and_adapter_have_the_same_state_hash(
    tmp_path, stub_command
) -> None:
    first = _run(tmp_path, "DETERMINISM", stub_command)
    second = _run(tmp_path, "DETERMINISM", stub_command)

    assert first.run_dir != second.run_dir
    assert first.result["state_hash"] == second.result["state_hash"]
    assert first.result["steps"] == second.result["steps"]
    assert first.result["tool_calls"] == second.result["tool_calls"]
    assert first.result["ended"] == second.result["ended"]


def test_tool_budget_ends_the_run(tmp_path, stub_command) -> None:
    artifact = _run(tmp_path, "BUDGET", stub_command, max_steps=2)

    assert artifact.result["ended"] == "step_budget"
    assert artifact.result["won"] is False
    assert artifact.result["tool_calls"] == 2
    assert artifact.result["steps"] == 2
    assert artifact.result["invalid_tool_calls"] == 0
    transcript = json.loads(artifact.transcript_path.read_text(encoding="utf-8"))
    assert transcript["error"] is None
    assert len(transcript["tool_calls"]) == 2
