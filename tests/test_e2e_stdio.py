from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path
from typing import Any

from mcp import Client
from mcp.client.stdio import StdioServerParameters

from tests.e2e_bot import drive

REPO_ROOT = Path(__file__).resolve().parents[1]

TOOL_NAMES = {
    "balatro_select_blind",
    "balatro_skip_blind",
    "balatro_play_hand",
    "balatro_discard_hand",
    "balatro_sort_hand",
    "balatro_reorder_hand",
    "balatro_reorder_jokers",
    "balatro_cash_out",
    "balatro_next_round",
    "balatro_buy_card",
    "balatro_buy_and_use",
    "balatro_redeem_voucher",
    "balatro_open_booster",
    "balatro_reroll_shop",
    "balatro_reroll_boss",
    "balatro_sell_card",
    "balatro_use_consumable",
    "balatro_pick_pack_card",
    "balatro_skip_pack",
}


def server_params(
    run_dir: Path,
    result_path: Path,
    extra_args: tuple[str, ...] = (),
) -> StdioServerParameters:
    env = os.environ.copy()
    env["BALATRO_BENCH_SEED"] = "BENCHMRK"
    env["BALATRO_BENCH_RUN_DIR"] = str(run_dir)
    env["BALATRO_BENCH_RESULT_PATH"] = str(result_path)
    env["BALATRO_BENCH_DECK"] = "b_red"
    env["BALATRO_BENCH_STAKE"] = "1"
    env.pop("BALATRO_BENCH_WIKI_DIR", None)
    env.pop("BALATRO_BENCH_MAX_STEPS", None)
    env["PYTHONPATH"] = os.pathsep.join(
        [str(REPO_ROOT / "src"), env.get("PYTHONPATH", "")]
    ).rstrip(os.pathsep)
    return StdioServerParameters(
        command=sys.executable,
        args=["-m", "balatro_bench.server", *extra_args],
        env=env,
        cwd=str(REPO_ROOT),
    )


def run_bot(base: Path) -> tuple[Any, dict[str, Any]]:
    run_dir = base / "run"
    result_path = base / "result.json"

    async def scenario() -> Any:
        async with Client(server_params(run_dir, result_path)) as client:
            return await drive(client)

    report = asyncio.run(scenario())
    payload = json.loads(result_path.read_text(encoding="utf-8"))
    return report, payload


def test_stdio_full_run_reaches_game_over_and_writes_the_result(tmp_path: Path) -> None:
    run_dir = tmp_path / "run"
    result_path = tmp_path / "result.json"

    async def scenario() -> tuple[Any, set[str], set[str], str]:
        async with Client(server_params(run_dir, result_path)) as client:
            names = {tool.name for tool in (await client.list_tools()).tools}
            uris = {str(resource.uri) for resource in (await client.list_resources()).resources}
            report = await drive(client)
            final_turn = (await client.read_resource("balatro://turn")).contents[0].text
            return report, names, uris, final_turn

    report, names, uris, final_turn = asyncio.run(scenario())
    payload = json.loads(result_path.read_text(encoding="utf-8"))

    assert names == TOOL_NAMES
    assert "preview_play" not in names
    assert not any("preview" in name.lower() or "debug" in name.lower() for name in names)
    assert uris == {
        "balatro://turn",
        "balatro://hand",
        "balatro://jokers",
        "balatro://consumables",
        "balatro://shop",
        "balatro://pack",
        "balatro://deck",
        "balatro://ante",
        "balatro://run",
        "balatro://notes",
    }
    assert not any("preview" in uri.lower() or "debug" in uri.lower() for uri in uris)

    assert report.final_phase in ("game_over", "won")
    assert payload["schema"] == "balatro-bench/result/1"
    assert payload["ended"] == report.final_phase
    assert payload["tool_calls"] == report.calls
    assert payload["invalid_tool_calls"] == len(report.errors)
    assert payload["steps"] == report.calls
    assert payload["hands_played"] > 0
    assert payload["max_ante"] >= 1
    assert payload["seed"] == "BENCHMRK"
    assert payload["deck"] == "b_red"
    assert payload["stake"] == 1
    assert "## Run over" in final_turn
    assert f"Ended: {payload['ended']}" in final_turn

    print(
        "\nE2E result:"
        f" ended={payload['ended']}"
        f" tool_calls={payload['tool_calls']}"
        f" steps={payload['steps']}"
        f" invalid_tool_calls={payload['invalid_tool_calls']}"
        f" max_ante={payload['max_ante']}"
        f" rounds_played={payload['rounds_played']}"
        f" hands_played={payload['hands_played']}"
        f" best_hand={payload['best_hand']}"
        f" state_hash={payload['state_hash']}"
    )


def test_stdio_runs_are_deterministic_across_processes(tmp_path: Path) -> None:
    first_report, first_payload = run_bot(tmp_path / "first")
    second_report, second_payload = run_bot(tmp_path / "second")

    assert first_payload == second_payload
    assert first_report.calls == second_report.calls
    assert len(first_report.errors) == len(second_report.errors)
    print(
        "\nDeterminism result:"
        f" identical={first_payload == second_payload}"
        f" tool_calls={first_payload['tool_calls']}"
        f" max_ante={first_payload['max_ante']}"
        f" state_hash={first_payload['state_hash']}"
    )


def test_stdio_no_auto_context_flag(tmp_path: Path) -> None:
    async def scenario() -> tuple[str, str]:
        params = server_params(
            tmp_path / "run",
            tmp_path / "result.json",
            extra_args=("--no-auto-context",),
        )
        async with Client(params) as client:
            result = await client.call_tool("balatro_select_blind", {})
            text = "\n".join(
                block.text for block in result.content if getattr(block, "text", None) is not None
            )
            turn = (await client.read_resource("balatro://turn")).contents[0].text
            return text, turn

    text, turn = asyncio.run(scenario())

    assert text.startswith("OK:")
    assert "## Next:" not in text
    assert "Phase: selecting_hand" in turn
    assert "## Hand (8 cards)" in turn
