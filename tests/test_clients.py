from __future__ import annotations

import pytest

from balatro_bench.clients import (
    ClientAdapter,
    UnknownClientError,
    adapter_names,
    get_adapter,
    list_adapters,
)
from balatro_bench.scripted import ScriptedClient, detect_phase, extract_card_ids


def test_scripted_is_registered_and_satisfies_the_protocol() -> None:
    assert "scripted" in adapter_names()
    adapter = get_adapter("scripted")
    assert isinstance(adapter, ScriptedClient)
    assert isinstance(adapter, ClientAdapter)
    assert adapter.description


def test_unknown_client_lists_the_available_clients() -> None:
    with pytest.raises(UnknownClientError, match="unknown client 'missing'.*scripted"):
        get_adapter("missing")


def test_list_adapters_includes_descriptions() -> None:
    entries = dict(list_adapters())
    assert "scripted" in entries
    assert "MCP" in entries["scripted"]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("# Turn\n\n- Phase: `selecting_hand`\n", "selecting_hand"),
        ("| Phase | shop |", "shop"),
        ("**Phase:** Pack opening", "pack_opening"),
        ("phase: round_eval", "round_eval"),
        ("Phase: step-budget", "step_budget"),
        ("Phase: Blind selection", "blind_select"),
        ('{"phase": "blind_select", "ante": 1}', "blind_select"),
        ('{"ended": "step_budget"}', "step_budget"),
        ("The run is over. Game over.", "game_over"),
        ("You won the run.", "won"),
        ("# Turn\n\n- Phase: `selecting_hand`\n\nNext: balatro://shop\n", "selecting_hand"),
        ("nothing useful here", None),
    ],
)
def test_detect_phase_handles_rendered_and_structured_turns(text: str, expected: str | None) -> None:
    assert detect_phase(text) == expected


def test_detect_phase_falls_back_to_legal_action_names() -> None:
    text = "## Legal actions\n\n- `balatro_play_hand`\n- `balatro_discard_hand`\n"
    from balatro_bench.scripted import _phase_from_actions

    assert detect_phase(text) is None
    assert _phase_from_actions(text) == "selecting_hand"


def test_extract_card_ids_from_markdown_and_json() -> None:
    markdown = (
        "| id | rank | suit |\n"
        "| --- | --- | --- |\n"
        "| 4593140147754347 | King | Clubs |\n"
        "| 622198906300676 | Jack | Hearts |\n"
    )
    assert extract_card_ids(markdown) == [4593140147754347, 622198906300676]

    assert extract_card_ids('{"hand": [{"id": 123456789012345, "rank": "King"}]}') == [
        123456789012345
    ]
    assert extract_card_ids("[123456789012345, 123456789012345]") == [123456789012345]
    assert extract_card_ids("| 1,234,567,890,123 |") == [1234567890123]
    assert extract_card_ids("no cards") == []
