from __future__ import annotations

import json
from pathlib import Path

import pytest

from balatro_bench import pi_client
from balatro_bench.agent_transcript import main as transcript_main

FIXTURES = Path(__file__).parent / "fixtures" / "pi"


def fixture_events(name: str) -> list[dict]:
    return [
        json.loads(line)
        for line in (FIXTURES / name).read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


@pytest.mark.parametrize(
    ("fixture", "status"),
    [
        ("clean_exit.jsonl", pi_client.AGENT_EXIT),
        ("tool_then_stop.jsonl", pi_client.AGENT_EXIT),
        ("provider_error.jsonl", pi_client.PROVIDER_ERROR),
        ("aborted.jsonl", pi_client.ABORTED),
        ("length.jsonl", pi_client.LENGTH),
        ("truncated.jsonl", pi_client.TRUNCATED),
    ],
)
def test_classify_exit_reads_the_authoritative_final_message(
    fixture: str, status: str
) -> None:
    exit = pi_client.classify_exit(fixture_events(fixture))

    assert exit.status == status
    assert exit.voluntary is (status == pi_client.AGENT_EXIT)


def test_classify_exit_treats_a_nonzero_status_as_a_crash_even_with_a_clean_log() -> None:
    exit = pi_client.classify_exit(fixture_events("clean_exit.jsonl"), 137, "killed")

    assert exit.status == pi_client.CRASHED
    assert "137" in exit.reason


def test_classify_exit_rejects_a_concatenated_session_stream() -> None:
    events = fixture_events("clean_exit.jsonl") + fixture_events("clean_exit.jsonl")

    exit = pi_client.classify_exit(events)

    assert exit.status == pi_client.TRUNCATED
    assert "exactly one session" in exit.reason


def test_classify_exit_rejects_a_final_message_that_still_wants_a_tool() -> None:
    events = fixture_events("clean_exit.jsonl")
    events[3]["message"]["content"] = [
        {"type": "toolCall", "id": "call_1", "name": "table_state", "arguments": {}}
    ]

    exit = pi_client.classify_exit(events)

    assert exit.status == pi_client.INCOMPLETE
    assert not exit.voluntary


def test_tool_then_stop_still_collects_the_table_read() -> None:
    events = fixture_events("tool_then_stop.jsonl")

    _, tool_calls, usage = pi_client._collect(events)

    assert [call["name"] for call in tool_calls] == ["table_state"]
    assert usage["requests"] == 2
    assert pi_client.classify_exit(events).voluntary


def test_agent_transcript_writes_a_clean_error_and_requires_a_voluntary_stop(
    tmp_path: Path,
) -> None:
    log = tmp_path / "compose.log"
    out = tmp_path / "transcript.json"
    log.write_text((FIXTURES / "clean_exit.jsonl").read_text(encoding="utf-8"))

    assert transcript_main(
        ["--log", str(log), "--out", str(out), "--exit-code", "0", "--require-agent-exit"]
    ) == 0
    transcript = json.loads(out.read_text(encoding="utf-8"))
    assert transcript["schema"] == "balatro-bench/transcript/1"
    assert transcript["client"] == "pi"
    assert transcript["error"] is None

    log.write_text((FIXTURES / "provider_error.jsonl").read_text(encoding="utf-8"))
    assert transcript_main(
        ["--log", str(log), "--out", str(out), "--exit-code", "0", "--require-agent-exit"]
    ) == 1
    transcript = json.loads(out.read_text(encoding="utf-8"))
    assert "model request failed" in transcript["error"]


def test_agent_transcript_distinguishes_a_crash_from_a_clean_exit(tmp_path: Path) -> None:
    log = tmp_path / "compose.log"
    out = tmp_path / "transcript.json"
    log.write_text((FIXTURES / "clean_exit.jsonl").read_text(encoding="utf-8"))

    assert transcript_main(
        ["--log", str(log), "--out", str(out), "--exit-code", "143", "--require-agent-exit"]
    ) == 1
    transcript = json.loads(out.read_text(encoding="utf-8"))
    assert "143" in transcript["error"]
