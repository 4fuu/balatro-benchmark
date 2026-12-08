from __future__ import annotations

import json
from pathlib import Path

from balatro_bench.runner import RunConfig, run_once


def test_runner_scripted_adapter_plays_one_run_through_the_server(tmp_path: Path) -> None:
    artifact = run_once(
        RunConfig(
            client="scripted",
            seed="BENCHMRK",
            runs_dir=tmp_path / "runs",
        )
    )
    result = artifact.result
    transcript = json.loads(artifact.transcript_path.read_text(encoding="utf-8"))

    assert result["schema"] == "balatro-bench/result/1"
    assert result["seed"] == "BENCHMRK"
    assert result["deck"] == "b_red"
    assert result["stake"] == 1
    assert result["ended"] in {"game_over", "won"}
    assert result["won"] is False
    assert result["hands_played"] > 0
    assert result["invalid_tool_calls"] == 0
    assert transcript["error"] is None
    assert len(transcript["tool_calls"]) == result["tool_calls"]
    assert all(call["ok"] for call in transcript["tool_calls"])
    assert transcript["tool_calls"][0]["name"] == "balatro_select_blind"
    assert transcript["tool_calls"][1]["name"] == "balatro_play_hand"
    assert transcript["tool_calls"][1]["arguments"]["card_ids"]

    raw = json.loads((artifact.result_path.parent / "server-result.json").read_text(encoding="utf-8"))
    assert raw["schema"] == "balatro-bench/result/1"
    assert raw["ended"] == result["ended"]
    print(
        "\nRunner integration:"
        f" ended={result['ended']}"
        f" tool_calls={result['tool_calls']}"
        f" max_ante={result['max_ante']}"
        f" hands_played={result['hands_played']}"
        f" state_hash={result['state_hash']}"
    )
