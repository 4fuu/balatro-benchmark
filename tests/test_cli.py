from __future__ import annotations

import json
from pathlib import Path

from balatro_bench import cli, runner


def test_list_clients(capsys) -> None:
    assert cli.main(["list-clients"]) == 0
    output = capsys.readouterr().out
    assert "scripted" in output
    assert "agent CLI" in output


def test_seed_list_runs_each_seed_and_prints_one_table(
    tmp_path, stub_command, monkeypatch, capsys
) -> None:
    monkeypatch.setattr(runner, "default_server_command", lambda: tuple(stub_command))

    code = cli.main(
        [
            "run",
            "--client",
            "scripted",
            "--seeds",
            "ALPHA,BETA,GAMMA",
            "--runs-dir",
            str(tmp_path / "runs"),
        ]
    )
    captured = capsys.readouterr()

    assert code == 0
    for header in (
        "seed",
        "ended",
        "max ante",
        "rounds",
        "best hand",
        "tool calls",
        "invalid",
        "wall",
    ):
        assert header in captured.out
    for seed in ("ALPHA", "BETA", "GAMMA"):
        assert seed in captured.out
    assert captured.err.count("running seed") == 3

    result_lines = [line for line in captured.out.splitlines() if line.startswith("result: ")]
    assert len(result_lines) == 3

    results = sorted((tmp_path / "runs").glob("*/result.json"))
    assert len(results) == 3
    for path in results:
        data = json.loads(path.read_text(encoding="utf-8"))
        assert data["schema"] == "balatro-bench/result/1"
        assert data["ended"] == "game_over"
        assert data["tool_calls"] > 0


def test_single_seed_run(tmp_path, stub_command, monkeypatch, capsys) -> None:
    monkeypatch.setattr(runner, "default_server_command", lambda: tuple(stub_command))

    code = cli.main(
        [
            "run",
            "--client",
            "scripted",
            "--seed",
            "SOLO",
            "--runs-dir",
            str(tmp_path / "runs"),
        ]
    )
    output = capsys.readouterr().out

    assert code == 0
    assert "SOLO" in output
    assert "game_over" in output
    assert len(list(Path(tmp_path / "runs").glob("*/result.json"))) == 1
