from __future__ import annotations

import asyncio
import json
import re
import sys
import types
from pathlib import Path
from typing import Any

import pytest
from jackdaw.core import GameBuilder
from mcp import Client
from starlette.testclient import TestClient

from balatro_bench import events as event_stream
from balatro_bench.agent_exit import verify_run
from balatro_bench.engine import FORBIDDEN_ENGINE_METHODS, Engine, build_action
from balatro_bench.server import BenchServer, Config, load_wiki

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

RESOURCE_URIS = {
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

RESULT_KEYS = {
    "schema",
    "seed",
    "deck",
    "stake",
    "ended",
    "won",
    "phase",
    "max_ante",
    "rounds_played",
    "best_hand",
    "best_hand_name",
    "hands_played",
    "dollars",
    "blinds_seen",
    "steps",
    "tool_calls",
    "invalid_tool_calls",
    "state_hash",
}


_UNSET = object()


def make_server(tmp_path: Path, *, wiki: Any = _UNSET, **overrides: Any) -> BenchServer:
    values: dict[str, Any] = {
        "seed": "BENCHMRK",
        "run_dir": tmp_path / "run",
        "result_path": tmp_path / "result.json",
    }
    values.update(overrides)
    kwargs = {} if wiki is _UNSET else {"wiki": wiki}
    return BenchServer(Config(**values), **kwargs)


def text_of(result: Any) -> str:
    return "\n".join(block.text for block in result.content if getattr(block, "text", None) is not None)


def make_server_at_ante_eight_boss(
    tmp_path: Path, *, joker: str | None = None
) -> BenchServer:
    engine = Engine("TERMINAL8", view_key=1)
    builder = (
        GameBuilder("b_red", stake=1, seed="TERMINAL8")
        .ante(8)
        .boss("bl_hook")
        .select_blind()
    )
    if joker is not None:
        builder.joker(joker)
    engine._game = builder.build()
    engine._max_ante = 8
    return BenchServer(
        Config(
            seed="TERMINAL8",
            run_dir=tmp_path / "run",
            result_path=tmp_path / "result.json",
        ),
        engine=engine,
        wiki=None,
    )


async def call(client: Client, name: str, arguments: dict[str, Any] | None = None) -> Any:
    return await client.call_tool(name, arguments or {})


async def read(client: Client, uri: str) -> str:
    result = await client.read_resource(uri)
    return result.contents[0].text


def test_tool_and_resource_lists_contain_no_preview_or_debug(tmp_path: Path) -> None:
    server = make_server(tmp_path)

    async def scenario() -> tuple[set[str], set[str], list[Any]]:
        async with Client(server.mcp) as client:
            tools = await client.list_tools()
            names = {tool.name for tool in tools.tools}
            resources = await client.list_resources()
            uris = {str(resource.uri) for resource in resources.resources}
            templates = await client.list_resource_templates()
            return names, uris, templates.resource_templates

    names, uris, templates = asyncio.run(scenario())

    assert names == TOOL_NAMES
    assert all(name.startswith("balatro_") for name in names)
    assert "preview_play" not in names
    assert not (names & FORBIDDEN_ENGINE_METHODS)
    assert not any("preview" in name.lower() or "debug" in name.lower() for name in names)
    assert uris == RESOURCE_URIS
    assert not any("preview" in uri.lower() or "debug" in uri.lower() for uri in uris)
    assert templates == []


def test_illegal_call_reports_the_error_and_does_not_advance(tmp_path: Path) -> None:
    server = make_server(tmp_path)

    async def scenario() -> tuple[Any, Any, str, int]:
        async with Client(server.mcp) as client:
            await call(client, "balatro_select_blind")
            before_hash = server.engine.state_hash()
            before_steps = server.engine.steps
            bad = await call(client, "balatro_play_hand", {"card_ids": [999]})
            duplicate = await call(
                client,
                "balatro_play_hand",
                {"card_ids": [server.engine.view()["hand"][0]["id"]] * 2},
            )
            return bad, duplicate, before_hash, before_steps

    bad, duplicate, before_hash, before_steps = asyncio.run(scenario())

    assert bad.is_error
    message = text_of(bad)
    assert "not in the hand" in message
    assert "Run unchanged" in message
    assert "balatro_play_hand(card_ids)" in message
    assert server.engine.steps == before_steps
    assert server.engine.state_hash() == before_hash
    assert server.tool_calls == 3
    assert server.invalid_tool_calls == 2

    assert duplicate.is_error
    assert "duplicate" in text_of(duplicate)
    assert server.engine.steps == before_steps
    assert server.invalid_tool_calls == 2


def test_success_appends_fresh_context_and_errors_do_not(tmp_path: Path) -> None:
    server = make_server(tmp_path)

    async def scenario() -> tuple[Any, Any]:
        async with Client(server.mcp) as client:
            selected = await call(client, "balatro_select_blind")
            bad = await call(client, "balatro_play_hand", {"card_ids": [999]})
            return selected, bad

    selected, bad = asyncio.run(scenario())

    selected_text = text_of(selected)
    assert selected_text.startswith("OK:")
    assert "## Next: balatro://turn" in selected_text
    assert "Phase: selecting_hand" in selected_text
    assert "## Hand (8 cards)" in selected_text
    assert "## Next:" not in text_of(bad)

    plain = make_server(tmp_path / "plain", auto_context=False)

    async def plain_scenario() -> Any:
        async with Client(plain.mcp) as client:
            return await call(client, "balatro_select_blind")

    plain_result = asyncio.run(plain_scenario())
    assert "## Next:" not in text_of(plain_result)


def test_resources_are_rendered_from_the_view(tmp_path: Path) -> None:
    server = make_server(tmp_path)
    (server.config.run_dir / "plan.md").write_text("Hold the pair.\n", encoding="utf-8")

    async def scenario() -> dict[str, str]:
        async with Client(server.mcp) as client:
            before = {
                uri: await read(client, uri)
                for uri in RESOURCE_URIS
            }
            await call(client, "balatro_select_blind")
            after_turn = await read(client, "balatro://turn")
            after_hand = await read(client, "balatro://hand")
            after_deck = await read(client, "balatro://deck")
            after_run = await read(client, "balatro://run")
            return {
                **{f"before:{uri}": value for uri, value in before.items()},
                "turn": after_turn,
                "hand": after_hand,
                "deck": after_deck,
                "run": after_run,
            }

    rendered = asyncio.run(scenario())

    assert "Phase: blind_select" in rendered["before:balatro://turn"]
    assert "balatro_select_blind()" in rendered["before:balatro://turn"]
    assert "Hand is empty." in rendered["before:balatro://hand"]
    assert "(no jokers)" in rendered["before:balatro://jokers"]
    assert "(no consumables)" in rendered["before:balatro://consumables"]
    assert "No shop is open." in rendered["before:balatro://shop"]
    assert "No pack is open." in rendered["before:balatro://pack"]
    assert "Cards in deck: 52" in rendered["before:balatro://deck"]
    assert "Ante 1" in rendered["before:balatro://ante"]
    assert "Deck: b_red" in rendered["before:balatro://run"]
    assert "BENCHMRK" not in rendered["before:balatro://run"]
    assert "Hold the pair." in rendered["before:balatro://notes"]

    view_ids = [card["id"] for card in server.engine.view()["hand"]]
    assert "Phase: selecting_hand" in rendered["turn"]
    assert all(f"`{card_id}`" in rendered["turn"] for card_id in view_ids)
    assert all(f"`{card_id}`" in rendered["hand"] for card_id in view_ids)
    assert "Cards in deck: 44" in rendered["deck"]
    assert not re.search(r"\b\d{10,}\b", rendered["deck"])
    assert "BENCHMRK" not in rendered["run"]


def test_step_budget_ends_the_run_and_freezes_the_result(tmp_path: Path) -> None:
    server = make_server(tmp_path, max_steps=2)

    async def scenario() -> Any:
        async with Client(server.mcp) as client:
            await call(client, "balatro_select_blind")
            hand_id = server.engine.view()["hand"][0]["id"]
            final = await call(client, "balatro_play_hand", {"card_ids": [hand_id]})
            late = await call(client, "balatro_discard_hand", {"card_ids": [server.engine.view()["hand"][0]["id"]]})
            return final, late

    final, late = asyncio.run(scenario())

    assert server.ended
    assert "## Next: balatro://turn" in text_of(final)
    assert "Ended: step_budget" in text_of(final)
    assert "## Legal actions\n- none (the run is over)" in text_of(final)
    assert late.is_error
    assert "run is over" in text_of(late)
    assert server.tool_calls == 2
    assert server.invalid_tool_calls == 0

    payload = json.loads((tmp_path / "result.json").read_text(encoding="utf-8"))
    assert set(payload) == RESULT_KEYS
    assert payload["schema"] == "balatro-bench/result/1"
    assert payload["seed"] == "BENCHMRK"
    assert payload["deck"] == "b_red"
    assert payload["stake"] == 1
    assert payload["ended"] == "step_budget"
    assert payload["won"] is False
    assert payload["tool_calls"] == 2
    assert payload["steps"] == 2
    assert payload["invalid_tool_calls"] == 0
    assert payload["hands_played"] == 1
    assert payload["phase"] == "selecting_hand"
    assert payload["dollars"] == 4
    assert payload["blinds_seen"] == ["bl_small"]
    assert payload["state_hash"] == server.engine.state_hash()
    assert server.final_result == payload

    events = event_stream.read_event_stream(tmp_path / "events.jsonl")
    assert events is not None
    assert events[0]["name"] == "start"
    assert events[-1]["name"] == "result"
    assert events[-1]["result"] == payload
    assert event_stream.verified_events(tmp_path) is not None


def test_game_over_writes_the_engine_summary(tmp_path: Path) -> None:
    server = make_server(tmp_path)

    async def scenario() -> None:
        async with Client(server.mcp) as client:
            for _ in range(80):
                if server.engine.finished:
                    break
                phase = server.engine.phase
                if phase == "blind_select":
                    result = await call(client, "balatro_select_blind")
                elif phase == "selecting_hand":
                    card_id = server.engine.view()["hand"][0]["id"]
                    result = await call(client, "balatro_play_hand", {"card_ids": [card_id]})
                elif phase == "round_eval":
                    result = await call(client, "balatro_cash_out")
                elif phase == "shop":
                    result = await call(client, "balatro_next_round")
                else:
                    raise AssertionError(f"unexpected phase {phase}")
                assert not result.is_error

    asyncio.run(scenario())

    payload = json.loads((tmp_path / "result.json").read_text(encoding="utf-8"))
    assert server.engine.finished
    assert payload["ended"] == ("won" if payload["won"] else "game_over")
    assert payload["ended"] == "game_over"
    assert payload["won"] is False
    assert payload["tool_calls"] == server.tool_calls
    assert payload["steps"] == server.engine.steps
    assert payload["hands_played"] > 0
    assert payload["best_hand"] > 0
    assert re.fullmatch(r"[0-9a-f]{64}", payload["state_hash"])


def test_a_game_over_at_the_win_ante_is_recorded_as_a_loss(tmp_path: Path) -> None:
    server = make_server_at_ante_eight_boss(tmp_path)

    async def scenario() -> tuple[str, str]:
        async with Client(server.mcp) as client:
            for _ in range(10):
                if server.ended:
                    break
                card_id = server.engine.view()["hand"][0]["id"]
                result = await call(client, "balatro_play_hand", {"card_ids": [card_id]})
                assert not result.is_error
            turn = await read(client, "balatro://turn")
            run_info = await read(client, "balatro://run")
            return turn, run_info

    turn, run_info = asyncio.run(scenario())

    assert server.ended
    assert server.engine.phase == "game_over"
    # jackdaw 1.3.0 sets this before it checks game_over.
    assert server.engine._game.won is True

    payload = json.loads((tmp_path / "result.json").read_text(encoding="utf-8"))
    assert payload["ended"] == "game_over"
    assert payload["won"] is False
    assert payload["phase"] == "game_over"
    assert payload["max_ante"] == 8
    assert server.final_result == payload
    assert "Ended: game_over · won: no" in turn
    assert "Won: no" in run_info

    events = event_stream.read_event_stream(tmp_path / "events.jsonl")
    assert events is not None
    assert events[-1]["result"] == payload
    assert events[-1]["state"]["won"] is False
    assert events[-1]["state"]["phase"] == "game_over"
    assert events[-1]["replay"]["phase"] == "game_over"
    assert events[-1]["replay"]["ante"] == 8
    assert event_stream.verified_events(tmp_path) is not None


def test_a_winning_ante_clear_is_recorded_as_a_win(tmp_path: Path) -> None:
    server = make_server_at_ante_eight_boss(tmp_path)
    target = server.engine.view()["blind"]["chips"]
    server.engine._game.debug_set(chips=float(target) - 0.01)

    async def scenario() -> str:
        async with Client(server.mcp) as client:
            card_id = server.engine.view()["hand"][0]["id"]
            result = await call(client, "balatro_play_hand", {"card_ids": [card_id]})
            assert not result.is_error
            return await read(client, "balatro://turn")

    turn = asyncio.run(scenario())

    payload = json.loads((tmp_path / "result.json").read_text(encoding="utf-8"))
    assert payload["ended"] == "won"
    assert payload["won"] is True
    assert payload["phase"] == "round_eval"
    assert payload["max_ante"] == 9
    assert "Ended: won · won: yes" in turn

    events = event_stream.read_event_stream(tmp_path / "events.jsonl")
    assert events is not None
    assert events[-1]["result"] == payload
    assert events[-1]["state"]["won"] is True
    assert events[-1]["state"]["phase"] == "round_eval"
    assert events[-1]["replay"]["phase"] == "round_eval"
    assert events[-1]["replay"]["ante"] == 9
    assert event_stream.verified_events(tmp_path) is not None


async def enter_shop(client: Client, server: BenchServer) -> None:
    await call(client, "balatro_select_blind")
    server.engine._game.debug_set(chips=1000, money=100)
    card_id = server.engine.view()["hand"][0]["id"]
    await call(client, "balatro_play_hand", {"card_ids": [card_id]})
    await call(client, "balatro_cash_out")
    assert server.engine.phase == "shop"


def test_skip_blind_takes_the_tag_and_moves_the_ladder(tmp_path: Path) -> None:
    server = make_server(tmp_path)

    async def scenario() -> Any:
        async with Client(server.mcp) as client:
            return await call(client, "balatro_skip_blind")

    result = asyncio.run(scenario())

    assert not result.is_error
    assert "Skipped the blind" in text_of(result)
    assert "## Next: balatro://turn" in text_of(result)
    assert server.engine.phase == "blind_select"
    assert server.engine.view()["game"]["skips"] == 1
    assert server.engine.view()["game"]["blind_on_deck"] == "Big"
    assert server.engine.steps == 1


def test_voucher_booster_and_pack_flow(tmp_path: Path) -> None:
    server = make_server(tmp_path)

    async def scenario() -> tuple[Any, Any, str, Any, Any]:
        async with Client(server.mcp) as client:
            await enter_shop(client, server)
            shop = server.engine.view()["shop"]
            voucher_id = shop["vouchers"][0]["id"]
            booster_id = shop["boosters"][0]["id"]
            voucher = await call(client, "balatro_redeem_voucher", {"card_id": voucher_id})
            booster = await call(client, "balatro_open_booster", {"card_id": booster_id})
            pack = await read(client, "balatro://pack")
            cards = server.engine.view()["pack"]["cards"]
            picked = await call(client, "balatro_pick_pack_card", {"card_id": cards[0]["id"]})
            skipped = None
            if server.engine.phase == "pack_opening":
                skipped = await call(client, "balatro_skip_pack")
            return voucher, booster, pack, picked, skipped

    voucher, booster, pack, picked, skipped = asyncio.run(scenario())

    assert not voucher.is_error
    assert "Redeemed" in text_of(voucher)
    assert not booster.is_error
    assert "## Next: balatro://pack" in text_of(booster)
    assert "Phase: pack_opening" in pack
    assert "## Cards (" in pack
    assert not picked.is_error
    if skipped is not None:
        assert not skipped.is_error
    assert server.invalid_tool_calls == 0


def test_buy_and_use_leaves_no_consumable_behind(tmp_path: Path) -> None:
    server = make_server(tmp_path, seed="BU0")

    async def scenario() -> tuple[Any, int]:
        async with Client(server.mcp) as client:
            await enter_shop(client, server)
            shop = server.engine.view()["shop"]
            consumable = next(card for card in shop["jokers"] if card["key"].startswith("c_"))
            result = await call(client, "balatro_buy_and_use", {"card_id": consumable["id"]})
            return result, consumable["id"]

    result, consumable_id = asyncio.run(scenario())

    assert not result.is_error
    assert "Bought and used" in text_of(result)
    assert server.engine.phase == "shop"
    assert server.invalid_tool_calls == 0
    assert all(card["id"] != consumable_id for card in server.engine.view()["shop"]["jokers"])


def test_shop_card_kinds_are_checked_and_buying_moves_the_card(tmp_path: Path) -> None:
    server = make_server(tmp_path)

    async def scenario() -> tuple[Any, Any, Any]:
        async with Client(server.mcp) as client:
            await call(client, "balatro_select_blind")
            server.engine._game.debug_set(chips=1000, money=100)
            card_id = server.engine.view()["hand"][0]["id"]
            await call(client, "balatro_play_hand", {"card_ids": [card_id]})
            await call(client, "balatro_cash_out")
            assert server.engine.phase == "shop"
            shop = server.engine.view()["shop"]
            joker = next(card for card in shop["jokers"] if card["key"].startswith("j_"))
            booster = shop["boosters"][0]
            wrong_booster = await call(client, "balatro_open_booster", {"card_id": joker["id"]})
            wrong_card = await call(client, "balatro_buy_card", {"card_id": booster["id"]})
            bought = await call(client, "balatro_buy_card", {"card_id": joker["id"]})
            return wrong_booster, wrong_card, bought

    wrong_booster, wrong_card, bought = asyncio.run(scenario())

    assert wrong_booster.is_error
    assert "use balatro_buy_card(card_id)" in text_of(wrong_booster)
    assert wrong_card.is_error
    assert "use balatro_open_booster(card_id)" in text_of(wrong_card)
    assert not bought.is_error
    assert "## Next: balatro://shop" in text_of(bought)
    assert server.invalid_tool_calls == 2
    assert any(card["key"].startswith("j_") for card in server.engine.view()["jokers"])


def test_consumables_and_jokers_are_addressed_by_id(tmp_path: Path) -> None:
    server = make_server(tmp_path)

    async def scenario() -> tuple[Any, Any, Any]:
        async with Client(server.mcp) as client:
            await call(client, "balatro_select_blind")
            server.engine._game.debug_add("j_runner")
            server.engine._game.debug_add("c_mercury")
            view = server.engine.view()
            joker_id = view["jokers"][0]["id"]
            consumable_id = view["consumables"][0]["id"]
            wrong = await call(client, "balatro_use_consumable", {"card_id": joker_id})
            used = await call(client, "balatro_use_consumable", {"card_id": consumable_id})
            sold = await call(client, "balatro_sell_card", {"card_id": joker_id})
            return wrong, used, sold

    wrong, used, sold = asyncio.run(scenario())

    assert wrong.is_error
    assert "only consumables can be used" in text_of(wrong)
    assert not used.is_error
    assert not sold.is_error
    assert server.invalid_tool_calls == 1
    assert server.engine.view()["consumables"] == []
    assert server.engine.view()["jokers"] == []


def test_reorder_hand_and_jokers_sets_the_full_order(tmp_path: Path) -> None:
    server = make_server(tmp_path)

    async def scenario() -> None:
        async with Client(server.mcp) as client:
            await call(client, "balatro_select_blind")
            hand = [card["id"] for card in server.engine.view()["hand"]]
            reordered = await call(client, "balatro_reorder_hand", {"order": list(reversed(hand))})
            assert not reordered.is_error
            assert [card["id"] for card in server.engine.view()["hand"]] == list(reversed(hand))

            before = server.engine.state_hash()
            steps = server.engine.steps
            bad = await call(client, "balatro_reorder_hand", {"order": hand[:-1]})
            assert bad.is_error
            assert "exactly once" in text_of(bad)
            assert server.engine.state_hash() == before
            assert server.engine.steps == steps

            server.engine._game.debug_add("j_runner")
            server.engine._game.debug_add("j_mad")
            jokers = [card["id"] for card in server.engine.view()["jokers"]]
            result = await call(client, "balatro_reorder_jokers", {"order": list(reversed(jokers))})
            assert not result.is_error
            assert [card["id"] for card in server.engine.view()["jokers"]] == list(reversed(jokers))

    asyncio.run(scenario())


def test_sort_hand_matches_the_engine_action(tmp_path: Path) -> None:
    server = make_server(tmp_path)

    async def scenario() -> None:
        async with Client(server.mcp) as client:
            await call(client, "balatro_select_blind")
            result = await call(client, "balatro_sort_hand", {"mode": "rank"})
            assert not result.is_error

    asyncio.run(scenario())

    control = Engine("BENCHMRK", deck="b_red", stake=1, view_key=server.engine.view_key)
    control.apply(build_action("SelectBlind"))
    control.apply(build_action("SortHand", mode="rank"))
    assert control.state_hash() == server.engine.state_hash()


class FakeWiki:
    def __init__(self, root: Path) -> None:
        self.root = root

    def search(self, query: str, limit: int = 10) -> list[Any]:
        return [types.SimpleNamespace(title="The Fool", snippet="Copies the last tarot.")]

    def page(self, title: str) -> str | None:
        return f"# {title}\n\nA wiki page about {title}.\n" if title == "The Fool" else None

    def titles(self) -> list[str]:
        return ["The Fool", "The Magician"]


def test_wiki_is_absent_when_the_module_or_directory_is_missing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = tmp_path / "wiki"
    root.mkdir()
    monkeypatch.setitem(sys.modules, "balatro_bench.wiki", None)
    assert load_wiki(root) is None

    file_path = tmp_path / "not-a-directory"
    file_path.write_text("x", encoding="utf-8")
    assert load_wiki(file_path) is None
    assert load_wiki(None) is None

    server = make_server(tmp_path, wiki_dir=root)
    assert server.wiki is None

    async def scenario() -> set[str]:
        async with Client(server.mcp) as client:
            tools = await client.list_tools()
            return {tool.name for tool in tools.tools}

    names = asyncio.run(scenario())
    assert "balatro_wiki_search" not in names


def test_load_wiki_uses_the_documented_interface(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = tmp_path / "wiki"
    root.mkdir()
    module = types.ModuleType("balatro_bench.wiki")

    class Wiki:
        def __init__(self, root: Path) -> None:
            self.root = root

    module.Wiki = Wiki  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "balatro_bench.wiki", module)

    loaded = load_wiki(root)

    assert isinstance(loaded, Wiki)
    assert loaded.root == root


def test_load_wiki_disables_a_broken_index(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = tmp_path / "wiki"
    root.mkdir()
    module = types.ModuleType("balatro_bench.wiki")

    class Broken:
        def __init__(self, root: Path) -> None:
            raise RuntimeError("bad index")

    module.Wiki = Broken  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "balatro_bench.wiki", module)

    assert load_wiki(root) is None


def test_wiki_registers_search_and_pages_when_available(tmp_path: Path) -> None:
    wiki = FakeWiki(tmp_path)
    server = make_server(tmp_path, wiki=wiki)

    async def scenario() -> tuple[Any, str, str]:
        async with Client(server.mcp) as client:
            tools = {tool.name for tool in (await client.list_tools()).tools}
            assert "balatro_wiki_search" in tools
            resources = {str(resource.uri) for resource in (await client.list_resources()).resources}
            assert "balatro://wiki/index" in resources
            templates = {
                template.uri_template
                for template in (await client.list_resource_templates()).resource_templates
            }
            assert templates == {"balatro://wiki/{title}"}

            found = await call(client, "balatro_wiki_search", {"query": "fool"})
            index = await read(client, "balatro://wiki/index")
            page = await read(client, "balatro://wiki/The%20Fool")
            return found, index, page

    found, index, page = asyncio.run(scenario())

    assert "The Fool" in text_of(found)
    assert "`balatro://wiki/The%20Fool`" in text_of(found)
    assert "The Magician" in index
    assert "A wiki page about The Fool." in page


def test_config_comes_from_the_environment(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BALATRO_BENCH_SEED", "ENVSEED")
    monkeypatch.setenv("BALATRO_BENCH_RUN_DIR", str(tmp_path / "run"))
    monkeypatch.setenv("BALATRO_BENCH_DECK", "b_blue")
    monkeypatch.setenv("BALATRO_BENCH_STAKE", "2")
    monkeypatch.setenv("BALATRO_BENCH_MAX_STEPS", "12")
    monkeypatch.setenv("BALATRO_BENCH_RESULT_PATH", str(tmp_path / "result.json"))

    config = Config.from_env()

    assert config.seed == "ENVSEED"
    assert config.run_dir == tmp_path / "run"
    assert config.deck == "b_blue"
    assert config.stake == 2
    assert config.max_steps == 12
    assert config.result_path == tmp_path / "result.json"

    monkeypatch.delenv("BALATRO_BENCH_SEED")
    with pytest.raises(ValueError, match="BALATRO_BENCH_SEED"):
        Config.from_env()

    monkeypatch.setenv("BALATRO_BENCH_SEED", "ENVSEED")
    monkeypatch.setenv("BALATRO_BENCH_MAX_STEPS", "0")
    with pytest.raises(ValueError, match="positive"):
        Config.from_env()


def test_event_log_records_every_call_with_authoritative_state(tmp_path: Path) -> None:
    server = make_server(tmp_path)

    async def scenario() -> None:
        async with Client(server.mcp) as client:
            await read(client, "balatro://turn")
            await call(client, "balatro_select_blind")
            hand_id = server.engine.view()["hand"][0]["id"]
            await call(client, "balatro_play_hand", {"card_ids": [hand_id]})
            await call(client, "balatro_play_hand", {"card_ids": [999]})

    asyncio.run(scenario())

    events = [
        json.loads(line)
        for line in (tmp_path / "events.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    assert [event["seq"] for event in events] == list(range(1, len(events) + 1))
    assert events[0]["kind"] == "lifecycle"
    assert events[0]["name"] == "start"
    assert events[0]["state"]["steps"] == 0
    assert "replay" in events[0]
    assert events[1]["kind"] == "resource"
    assert events[1]["name"] == "turn"
    assert events[1]["ok"] is True
    assert "replay" not in events[1]

    played = [event for event in events if event["name"] == "balatro_play_hand"]
    assert len(played) == 2
    assert played[0]["ok"] is True
    assert played[0]["arguments"]["card_ids"]
    assert played[0]["state"]["blind"] == "bl_small"
    assert played[0]["state"]["last_score"]["total"] > 0
    assert played[0]["replay"]["pre"]["played_labels"]
    assert set(played[0]["replay"]) == {
        "phase",
        "ante",
        "round",
        "dollars",
        "hand",
        "jokers",
        "consumables",
        "hand_levels",
        "vouchers",
        "shop",
        "tags",
        "last_score",
        "blind",
        "pre",
    }
    assert played[0]["replay"]["blind"]["key"] == "bl_small"
    assert "replay" in next(event for event in events if event["name"] == "balatro_select_blind")
    assert events[0]["replay"]["phase"] == "blind_select"
    assert played[1]["ok"] is False
    assert "replay" not in played[1]
    assert "999" in played[1]["error"]
    assert events[-1]["state"]["state_hash"] == server.engine.state_hash()

    # The log belongs to the house, not to the agent's directory.
    assert not (tmp_path / "run" / "events.jsonl").exists()


def test_agent_exit_with_zero_moves_writes_a_verified_initial_state(
    tmp_path: Path,
) -> None:
    server = make_server(tmp_path, run_token="RUNTOKEN")

    result = server.finish_agent_exit()

    assert result["ended"] == "agent_exit"
    assert result["won"] is False
    assert result["steps"] == 0
    assert result["tool_calls"] == 0
    assert result["max_ante"] == 1
    payload = json.loads((tmp_path / "result.json").read_text(encoding="utf-8"))
    assert payload == result

    events = event_stream.read_event_stream(tmp_path / "events.jsonl")
    assert events is not None
    assert [event["name"] for event in events] == ["start", "result"]
    assert events[0]["run"]["token"] == "RUNTOKEN"
    assert events[0]["state"]["steps"] == 0
    assert events[0]["state"]["state_hash"] == payload["state_hash"]
    assert events[-1]["state"]["state_hash"] == payload["state_hash"]
    assert events[-1]["result"] == payload
    assert event_stream.verified_events(tmp_path) == events
    assert verify_run(tmp_path, run_token="RUNTOKEN") == payload

    with pytest.raises(RuntimeError, match="different run"):
        verify_run(tmp_path, run_token="OTHER")

    tampered = json.loads((tmp_path / "result.json").read_text(encoding="utf-8"))
    tampered["steps"] = 1
    (tmp_path / "result.json").write_text(json.dumps(tampered), encoding="utf-8")
    with pytest.raises(RuntimeError, match="does not match"):
        verify_run(tmp_path, run_token="RUNTOKEN")


def test_require_live_accepts_official_v2_without_a_token(tmp_path: Path) -> None:
    server = make_server(
        tmp_path,
        result_path=tmp_path / "server-result.json",
        events_path=tmp_path / "events.jsonl",
        run_token="RUNTOKEN",
    )
    result = server.finish_agent_exit()

    assert verify_run(tmp_path, require_live=True) == result
    assert verify_run(tmp_path) == result


def test_require_live_rejects_the_harness_result_copy(tmp_path: Path) -> None:
    server = make_server(
        tmp_path,
        result_path=tmp_path / "server-result.json",
        events_path=tmp_path / "events.jsonl",
    )
    result = server.finish_agent_exit()
    (tmp_path / "server-result.json").rename(tmp_path / "result.json")

    assert verify_run(tmp_path) == result
    with pytest.raises(RuntimeError, match="server-result.json"):
        verify_run(tmp_path, require_live=True)


def test_require_live_rejects_enriched_substitution(tmp_path: Path) -> None:
    server = make_server(
        tmp_path,
        result_path=tmp_path / "server-result.json",
        events_path=tmp_path / "events.jsonl",
    )
    result = server.finish_agent_exit()
    (tmp_path / "events.enriched.jsonl").write_text(
        (tmp_path / "events.jsonl").read_text(encoding="utf-8"), encoding="utf-8"
    )
    (tmp_path / "events.jsonl").unlink()

    assert verify_run(tmp_path) == result
    with pytest.raises(RuntimeError, match="lifecycle event stream"):
        verify_run(tmp_path, require_live=True)


def test_startup_clears_stale_results_and_truncates_stale_events(tmp_path: Path) -> None:
    (tmp_path / "result.json").write_text('{"ended": "won"}\n', encoding="utf-8")
    (tmp_path / "events.jsonl").write_text(
        '{"seq": 1, "kind": "tool", "name": "stale"}\n', encoding="utf-8"
    )

    server = make_server(tmp_path, run_token="FRESH")

    assert not (tmp_path / "result.json").exists()
    events = event_stream.read_event_stream(tmp_path / "events.jsonl")
    assert events is not None
    assert len(events) == 1
    assert events[0]["name"] == "start"
    assert events[0]["run"]["token"] == "FRESH"
    assert server.finish_agent_exit()["ended"] == "agent_exit"


def test_finish_refuses_a_truncated_event_log(tmp_path: Path) -> None:
    server = make_server(tmp_path)

    async def scenario() -> None:
        async with Client(server.mcp) as client:
            await call(client, "balatro_select_blind")

    asyncio.run(scenario())
    with (tmp_path / "events.jsonl").open("a", encoding="utf-8") as handle:
        handle.write('{"seq": ')

    with pytest.raises(RuntimeError, match="incomplete or truncated"):
        server.finish_agent_exit()
    assert not (tmp_path / "result.json").exists()


def test_finish_keeps_a_terminal_result(tmp_path: Path) -> None:
    server = make_server(tmp_path, max_steps=1)

    async def scenario() -> None:
        async with Client(server.mcp) as client:
            await call(client, "balatro_select_blind")

    asyncio.run(scenario())
    assert server.ended

    result = server.finish_agent_exit()

    assert result["ended"] == "step_budget"
    assert json.loads((tmp_path / "result.json").read_text(encoding="utf-8"))["ended"] == "step_budget"


def test_highest_ante_survives_a_rollback(tmp_path: Path) -> None:
    server = make_server(tmp_path)
    server._snapshot({"game": {"ante": 6}, "blind": {}, "run": {}})

    result = server.finish_agent_exit()

    assert result["max_ante"] == 6
    assert result["state_hash"] == server.engine.state_hash()
    assert event_stream.verified_events(tmp_path) is not None


def test_a_win_reason_implies_won(tmp_path: Path) -> None:
    server = make_server(tmp_path)
    server.engine._max_ante = 9

    result = server.finish_agent_exit()

    assert result["ended"] == "won"
    assert result["won"] is True
    assert event_stream.verified_events(tmp_path) is not None


def test_control_route_requires_the_harness_token(tmp_path: Path) -> None:
    server = make_server(tmp_path, control_token="secret")
    app = server.mcp.streamable_http_app()

    with TestClient(app) as client:
        assert client.post("/control/agent-exit").status_code == 403
        assert (
            client.post(
                "/control/agent-exit", headers={"Authorization": "Bearer wrong"}
            ).status_code
            == 403
        )
        response = client.post(
            "/control/agent-exit", headers={"Authorization": "Bearer secret"}
        )

    assert response.status_code == 200
    assert response.json()["ended"] == "agent_exit"
    assert server.ended


def test_control_route_is_disabled_without_a_token(tmp_path: Path) -> None:
    server = make_server(tmp_path)
    app = server.mcp.streamable_http_app()

    with TestClient(app) as client:
        response = client.post(
            "/control/agent-exit", headers={"Authorization": "Bearer anything"}
        )

    assert response.status_code == 404
    assert not server.ended


def test_auto_context_env_switch(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("BALATRO_BENCH_SEED", "ENVSEED")
    monkeypatch.setenv("BALATRO_BENCH_RUN_DIR", str(tmp_path / "run"))
    monkeypatch.setenv("BALATRO_BENCH_AUTO_CONTEXT", "0")
    assert Config.from_env().auto_context is False
    monkeypatch.setenv("BALATRO_BENCH_AUTO_CONTEXT", "1")
    assert Config.from_env().auto_context is True
    monkeypatch.delenv("BALATRO_BENCH_AUTO_CONTEXT")
    assert Config.from_env().auto_context is True
