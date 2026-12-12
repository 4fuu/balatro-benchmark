from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from balatro_bench import pi_client, pi_segments
from balatro_bench.agent_exit import verify_run
from balatro_bench.agent_transcript import main as transcript_main
from balatro_bench.pi_recovery import main as recovery_main
from tests.wrap_up_fixtures import terminal_events, terminal_result

FIXTURES = Path(__file__).parent / "fixtures" / "pi" / "recovery"
TOKEN = "recovery-run-token"
SEED = "SEED01"


def fixture(name: str) -> list[dict]:
    return [
        json.loads(line)
        for line in (FIXTURES / name).read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def session_id(name: str) -> str:
    return next(event["id"] for event in fixture(name) if event.get("type") == "session")


def write_log(path: Path, events: list[dict]) -> None:
    path.write_text(
        "".join(json.dumps(event) + "\n" for event in events), encoding="utf-8"
    )


def write_segment(run_dir: Path, name: str, fixture_name: str, exit_code: int) -> None:
    (run_dir / name).write_text(
        (FIXTURES / fixture_name).read_text(encoding="utf-8"), encoding="utf-8"
    )
    (run_dir / (name + ".exit")).write_text(f"{exit_code}\n", encoding="utf-8")


def start_event(*, token: str = TOKEN, phase: str = "blind_select") -> dict:
    return {
        "seq": 1,
        "ts": "2026-12-12T00:00:00Z",
        "kind": "lifecycle",
        "name": "start",
        "arguments": {},
        "ok": True,
        "error": None,
        "duration_ms": 0.0,
        "state": {"phase": phase, "steps": 0, "state_hash": "start-hash"},
        "replay": {"phase": phase, "ante": 1},
        "run": {"seed": SEED, "deck": "b_red", "stake": 1, "token": token},
    }


def action_event(*, card_ids: list[int], token: str = TOKEN) -> dict:
    return {
        "seq": 2,
        "ts": "2026-12-12T00:00:01Z",
        "kind": "tool",
        "name": "balatro_play_hand",
        "arguments": {"card_ids": card_ids},
        "ok": True,
        "error": None,
        "duration_ms": 1.0,
        "state": {"phase": "selecting_hand", "steps": 1, "state_hash": "action-hash"},
        "replay": {"phase": "selecting_hand", "ante": 1},
        "run": {"seed": SEED, "deck": "b_red", "stake": 1, "token": token},
    }


def write_prefix(run_dir: Path, events: list[dict]) -> None:
    write_log(run_dir / "events.jsonl", events)


def run_recovery(run_dir: Path, capsys, *, token: str = TOKEN) -> tuple[int, str, str]:
    code = recovery_main(["--run-dir", str(run_dir), "--run-token", token])
    captured = capsys.readouterr()
    return code, captured.out, captured.err


def test_recovery_accepts_pi_1_10_retry_exhaustion(tmp_path: Path, capsys) -> None:
    write_prefix(tmp_path, [start_event()])
    write_segment(tmp_path, "agent.log", "exhausted.jsonl", 0)

    code, out, err = run_recovery(tmp_path, capsys)

    assert code == 0
    assert out == session_id("exhausted.jsonl") + "\n"
    assert err == ""


def test_recovery_accepts_crash_after_a_completed_tool_call(tmp_path: Path, capsys) -> None:
    write_prefix(tmp_path, [start_event(), action_event(card_ids=[1, 2])])
    write_segment(tmp_path, "agent.log", "crashed.jsonl", 137)

    code, out, err = run_recovery(tmp_path, capsys)

    assert code == 0
    assert out == session_id("crashed.jsonl") + "\n"
    assert err == ""


def test_recovery_rejects_zero_exit_with_only_a_header(tmp_path: Path, capsys) -> None:
    events = [
        {
            "type": "session",
            "version": 3,
            "id": "01a26974-0000-7000-8000-000000000077",
            "timestamp": "2026-12-12T10:00:00.000Z",
            "cwd": "/run/agent",
        },
    ]
    write_prefix(tmp_path, [start_event()])
    write_log(tmp_path / "agent.log", events)
    (tmp_path / "agent.log.exit").write_text("0\n", encoding="utf-8")

    code, out, err = run_recovery(tmp_path, capsys)

    assert code != 0
    assert out == ""


def test_recovery_accepts_an_explicit_provider_failure_without_a_response(
    tmp_path: Path, capsys
) -> None:
    events = [
        {
            "type": "session",
            "version": 3,
            "id": "01a26974-0000-7000-8000-000000000077",
            "timestamp": "2026-12-12T10:00:00.000Z",
            "cwd": "/run/agent",
        },
        {"type": "agent_start"},
        {"type": "auto_retry_end", "success": False, "attempt": 30},
        {"type": "agent_settled", "aborted": False},
    ]
    write_prefix(tmp_path, [start_event()])
    write_log(tmp_path / "agent.log", events)
    (tmp_path / "agent.log.exit").write_text("0\n", encoding="utf-8")

    code, out, err = run_recovery(tmp_path, capsys)

    assert code == 0
    assert out == "01a26974-0000-7000-8000-000000000077\n"
    assert err == ""


@pytest.mark.parametrize(
    "fixture_name",
    ["resumed.jsonl", "length.jsonl", "aborted.jsonl"],
)
def test_recovery_rejects_signal_exits_with_explicit_stop_evidence(
    tmp_path: Path, capsys, fixture_name: str
) -> None:
    write_prefix(tmp_path, [start_event()])
    write_segment(tmp_path, "agent.log", fixture_name, 137)

    code, out, err = run_recovery(tmp_path, capsys)

    assert code != 0
    assert out == ""


@pytest.mark.parametrize(
    ("fixture_name", "exit_code"),
    [
        ("resumed.jsonl", 0),
        ("exhausted.jsonl", 1),
    ],
)
def test_recovery_rejects_a_non_recoverable_segment(
    tmp_path: Path, capsys, fixture_name: str, exit_code: int
) -> None:
    write_prefix(tmp_path, [start_event()])
    write_segment(tmp_path, "agent.log", fixture_name, exit_code)

    code, out, err = run_recovery(tmp_path, capsys)

    assert code != 0
    assert out == ""
    assert "not safe to resume" in err


def test_recovery_rejects_an_aborted_segment(tmp_path: Path, capsys) -> None:
    write_prefix(tmp_path, [start_event()])
    write_segment(tmp_path, "agent.log", "aborted.jsonl", 0)

    code, out, err = run_recovery(tmp_path, capsys)

    assert code != 0
    assert out == ""


def test_recovery_rejects_a_pending_tool_call(tmp_path: Path, capsys) -> None:
    events = fixture("crashed.jsonl")
    events = events[: events.index(next(e for e in events if e.get("type") == "tool_execution_start")) + 1]
    write_prefix(tmp_path, [start_event(), action_event(card_ids=[1, 2])])
    write_log(tmp_path / "agent.log", events)
    (tmp_path / "agent.log.exit").write_text("137\n", encoding="utf-8")

    code, out, err = run_recovery(tmp_path, capsys)

    assert code != 0
    assert out == ""
    assert "not safe to resume" in err


def test_recovery_rejects_a_voluntary_stop(tmp_path: Path, capsys) -> None:
    write_prefix(tmp_path, [start_event()])
    write_segment(tmp_path, "agent.log", "resumed.jsonl", 0)

    code, out, err = run_recovery(tmp_path, capsys)

    assert code != 0
    assert out == ""


def test_recovery_rejects_a_terminal_game(tmp_path: Path, capsys) -> None:
    result = terminal_result(seed=SEED)
    events = terminal_events(result, arguments={"card_ids": [1, 2]})
    events[0]["run"]["token"] = TOKEN
    events[-1]["run"]["token"] = TOKEN
    write_prefix(tmp_path, events)
    write_segment(tmp_path, "agent.log", "crashed.jsonl", 137)

    code, out, err = run_recovery(tmp_path, capsys)

    assert code != 0
    assert out == ""


def test_recovery_rejects_a_wrong_run_token(tmp_path: Path, capsys) -> None:
    write_prefix(tmp_path, [start_event(token="another-run")])
    write_segment(tmp_path, "agent.log", "crashed.jsonl", 137)

    code, out, err = run_recovery(tmp_path, capsys)

    assert code != 0
    assert out == ""


def test_recovery_rejects_an_action_that_does_not_match_the_game(
    tmp_path: Path, capsys
) -> None:
    write_prefix(tmp_path, [start_event(), action_event(card_ids=[1, 3])])
    write_segment(tmp_path, "agent.log", "crashed.jsonl", 137)

    code, out, err = run_recovery(tmp_path, capsys)

    assert code != 0
    assert out == ""


def test_recovery_rejects_a_different_session(tmp_path: Path, capsys) -> None:
    write_prefix(tmp_path, [start_event()])
    write_segment(tmp_path, "agent.log", "crashed.jsonl", 137)
    write_segment(tmp_path, "agent.resume-1.log", "exhausted.jsonl", 0)

    code, out, err = run_recovery(tmp_path, capsys)

    assert code != 0
    assert out == ""


def test_recovery_rejects_a_missing_resume_segment(tmp_path: Path, capsys) -> None:
    write_prefix(tmp_path, [start_event()])
    write_segment(tmp_path, "agent.log", "crashed.jsonl", 137)
    write_segment(tmp_path, "agent.resume-2.log", "crashed.jsonl", 137)

    code, out, err = run_recovery(tmp_path, capsys)

    assert code != 0
    assert out == ""


def test_recovery_rejects_more_than_three_restarts(tmp_path: Path, capsys) -> None:
    write_prefix(tmp_path, [start_event()])
    write_segment(tmp_path, "agent.log", "crashed.jsonl", 137)
    for number in range(1, 5):
        write_segment(tmp_path, f"agent.resume-{number}.log", "crashed.jsonl", 137)

    code, out, err = run_recovery(tmp_path, capsys)

    assert code != 0
    assert out == ""


def test_recovery_rejects_a_missing_exit_code(tmp_path: Path, capsys) -> None:
    write_prefix(tmp_path, [start_event()])
    (tmp_path / "agent.log").write_text(
        (FIXTURES / "crashed.jsonl").read_text(encoding="utf-8"), encoding="utf-8"
    )

    code, out, err = run_recovery(tmp_path, capsys)

    assert code != 0
    assert out == ""


def test_recovery_never_prints_provider_text(tmp_path: Path, capsys) -> None:
    events = fixture("exhausted.jsonl")
    secret = "sk-private-provider-text"
    for event in events:
        message = event.get("message")
        if isinstance(message, dict) and message.get("role") == "assistant":
            message["errorMessage"] = f"503: {secret}"
    write_prefix(tmp_path, [start_event()])
    write_log(tmp_path / "agent.log", events)
    (tmp_path / "agent.log.exit").write_text("0\n", encoding="utf-8")

    code, out, err = run_recovery(tmp_path, capsys)

    assert code == 0
    assert out == session_id("exhausted.jsonl") + "\n"
    assert secret not in out
    assert secret not in err


def recovered_run(
    tmp_path: Path, *, seed: str = SEED, name: str = "run"
) -> tuple[Path, dict]:
    run_dir = tmp_path / name
    run_dir.mkdir()
    result = terminal_result(seed=seed)
    events = terminal_events(result, arguments={"card_ids": [1, 2]})
    events[0]["run"]["token"] = TOKEN
    events[-1]["run"]["token"] = TOKEN
    write_prefix(run_dir, events)
    (run_dir / "server-result.json").write_text(
        json.dumps(result) + "\n", encoding="utf-8"
    )
    write_segment(run_dir, "agent.log", "crashed.jsonl", 137)
    write_segment(run_dir, "agent.resume-1.log", "resumed.jsonl", 0)
    return run_dir, result


def build_transcript(run_dir: Path) -> None:
    ret = transcript_main(
        [
            "--log",
            str(run_dir / "agent.log"),
            "--out",
            str(run_dir / "transcript.json"),
            "--exit-code",
            "0",
            "--require-agent-exit",
        ]
    )
    assert ret == 0



def same_session_events(fixture_name: str, base_name: str = "crashed.jsonl") -> list[dict]:
    header = next(event for event in fixture(base_name) if event.get("type") == "session")
    events = fixture(fixture_name)
    events[0] = {**events[0], **{key: header[key] for key in ("id", "timestamp", "cwd")}}
    return events


def test_classify_exit_keeps_pi_1_10_exhaustion_as_a_provider_error() -> None:
    events = fixture("exhausted.jsonl")

    ending = pi_client.classify_exit(events, 0)
    _, tool_calls, usage = pi_client._collect(events)

    assert ending.status == pi_client.PROVIDER_ERROR
    assert "model request failed" in ending.reason
    assert usage["requests"] == 31
    assert tool_calls == []


def test_transcript_rejects_an_early_non_recoverable_segment(tmp_path: Path) -> None:
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    write_log(run_dir / "agent.log", same_session_events("aborted.jsonl"))
    (run_dir / "agent.log.exit").write_text("0\n", encoding="utf-8")
    write_segment(run_dir, "agent.resume-1.log", "resumed.jsonl", 0)

    ret = transcript_main(
        [
            "--log",
            str(run_dir / "agent.log"),
            "--out",
            str(run_dir / "transcript.json"),
            "--exit-code",
            "0",
            "--require-agent-exit",
        ]
    )

    assert ret == 1
    transcript = json.loads((run_dir / "transcript.json").read_text(encoding="utf-8"))
    assert "safe boundary" in transcript["error"]


def test_transcript_rejects_a_provider_error_as_the_final_segment(
    tmp_path: Path,
) -> None:
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    write_segment(run_dir, "agent.log", "crashed.jsonl", 137)
    write_log(run_dir / "agent.resume-1.log", same_session_events("exhausted.jsonl"))
    (run_dir / "agent.resume-1.log.exit").write_text("0\n", encoding="utf-8")

    ret = transcript_main(
        [
            "--log",
            str(run_dir / "agent.log"),
            "--out",
            str(run_dir / "transcript.json"),
            "--exit-code",
            "0",
            "--require-agent-exit",
        ]
    )

    assert ret == 1
    transcript = json.loads((run_dir / "transcript.json").read_text(encoding="utf-8"))
    assert "model request failed" in transcript["error"]


def test_recovered_archive_rejects_a_missing_exit_file(tmp_path: Path) -> None:
    run_dir, _ = recovered_run(tmp_path)
    build_transcript(run_dir)
    (run_dir / "agent.resume-1.log.exit").unlink()

    with pytest.raises(RuntimeError, match="exit code"):
        verify_run(run_dir, run_token=TOKEN, require_live=True)



def terminal_run(
    actions: int, names: list[str] | None = None
) -> tuple[list[dict], dict]:
    result = terminal_result(seed=SEED)
    result.update(steps=actions, tool_calls=actions, state_hash="final-hash")
    names = names or ["play_hand"] * actions
    events = [start_event()]
    for number, name in enumerate(names, start=1):
        event = action_event(card_ids=[1, 2])
        event["name"] = f"balatro_{name}"
        event["seq"] = number + 1
        event["state"] = {
            "phase": "game_over" if number == actions else "selecting_hand",
            "steps": number,
            "state_hash": result["state_hash"] if number == actions else f"action-{number}",
        }
        events.append(event)
    run = {"seed": SEED, "deck": "b_red", "stake": 1, "token": TOKEN}
    events.append(
        {
            "seq": actions + 2,
            "ts": "2026-12-12T00:00:02Z",
            "kind": "lifecycle",
            "name": "result",
            "arguments": {},
            "ok": True,
            "error": None,
            "duration_ms": 0.0,
            "state": {
                "phase": "game_over",
                "ante": result["max_ante"],
                "steps": actions,
                "state_hash": result["state_hash"],
                "won": False,
            },
            "replay": {"phase": "game_over", "ante": result["max_ante"]},
            "result": dict(result),
            "run": run,
        }
    )
    return events, result


def test_recovery_rejects_a_fourth_restart(tmp_path: Path, capsys) -> None:
    write_prefix(tmp_path, [start_event()])
    write_segment(tmp_path, "agent.log", "crashed.jsonl", 137)
    for number in range(1, 4):
        write_segment(tmp_path, f"agent.resume-{number}.log", "crashed.jsonl", 137)

    code, out, err = run_recovery(tmp_path, capsys)

    assert code != 0
    assert out == ""
    assert "three pi restarts" in err



def resumed_with_action(name: str) -> list[dict]:
    events = fixture("resumed.jsonl")
    final_index = next(
        index
        for index, event in enumerate(events)
        if event.get("type") == "message_end"
        and event.get("message", {}).get("role") == "assistant"
    )
    assistant = {
        "role": "assistant",
        "content": [
            {"type": "toolCall", "id": "call-play-1", "name": name, "arguments": {"card_ids": [1, 2]}}
        ],
        "stopReason": "toolUse",
        "usage": {
            "input": 10,
            "output": 2,
            "cacheRead": 0,
            "cacheWrite": 0,
            "reasoning": 0,
            "totalTokens": 12,
        },
    }
    inserted = [
        {"type": "turn_start"},
        {"type": "message_end", "message": assistant},
        {
            "type": "tool_execution_start",
            "toolCallId": "call-play-1",
            "toolName": name,
            "args": {"card_ids": [1, 2]},
        },
        {
            "type": "tool_execution_end",
            "toolCallId": "call-play-1",
            "toolName": name,
            "result": {"content": [{"type": "text", "text": "OK"}], "details": {"ok": True}},
            "isError": False,
        },
        {
            "type": "message_end",
            "message": {
                "role": "toolResult",
                "toolCallId": "call-play-1",
                "toolName": name,
                "content": [{"type": "text", "text": "OK"}],
                "isError": False,
            },
        },
        {"type": "turn_end", "message": assistant, "toolResults": []},
    ]
    events[final_index:final_index] = inserted
    return events


def test_two_segments_with_different_actions_reuse_the_same_id(
    tmp_path: Path,
) -> None:
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    events, result = terminal_run(2, names=["play_hand", "discard_hand"])
    write_prefix(run_dir, events)
    (run_dir / "server-result.json").write_text(
        json.dumps(result) + "\n", encoding="utf-8"
    )
    write_segment(run_dir, "agent.log", "crashed.jsonl", 137)
    write_log(run_dir / "agent.resume-1.log", resumed_with_action("discard_hand"))
    (run_dir / "agent.resume-1.log.exit").write_text("0\n", encoding="utf-8")
    build_transcript(run_dir)

    transcript = json.loads((run_dir / "transcript.json").read_text(encoding="utf-8"))
    assert [call["name"] for call in transcript["tool_calls"]] == [
        "play_hand",
        "discard_hand",
    ]
    assert transcript["usage"]["requests"] == 3
    assert verify_run(run_dir, run_token=TOKEN, require_live=True) == result


def test_recovered_archive_allows_three_restarts_and_reused_ids(
    tmp_path: Path,
) -> None:
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    events, result = terminal_run(3)
    write_prefix(run_dir, events)
    (run_dir / "server-result.json").write_text(
        json.dumps(result) + "\n", encoding="utf-8"
    )
    write_segment(run_dir, "agent.log", "crashed.jsonl", 137)
    write_segment(run_dir, "agent.resume-1.log", "crashed.jsonl", 137)
    write_segment(run_dir, "agent.resume-2.log", "crashed.jsonl", 137)
    write_segment(run_dir, "agent.resume-3.log", "resumed.jsonl", 0)
    build_transcript(run_dir)

    transcript = json.loads((run_dir / "transcript.json").read_text(encoding="utf-8"))
    assert [call["name"] for call in transcript["tool_calls"]] == [
        "play_hand",
        "play_hand",
        "play_hand",
    ]
    assert transcript["usage"]["requests"] == 4
    assert transcript["usage"]["input"] == 40
    assert transcript["usage"]["output"] == 8
    assert len(transcript["segments"]) == 4
    assert verify_run(run_dir, run_token=TOKEN, require_live=True) == result


def test_collect_keeps_segment_order_and_reused_ids_across_processes() -> None:
    first = fixture("crashed.jsonl")
    second = fixture("crashed.jsonl")
    assistant = None
    for event in second:
        if event.get("type") != "message_end":
            continue
        message = event.get("message")
        if not isinstance(message, dict) or message.get("role") != "assistant":
            continue
        message["content"] = [
            {"type": "toolCall", "id": "call-play-1", "name": "discard_hand", "arguments": {"card_ids": [3, 4]}}
        ]
        assistant = message
    assert assistant is not None
    second.append({"type": "agent_end", "messages": [assistant], "willRetry": False})

    _, tool_calls, usage = pi_client._collect(first + second)

    assert [call["name"] for call in tool_calls] == ["play_hand", "discard_hand"]
    assert usage["requests"] == 2


def test_recovered_archive_rejects_a_missing_resume_log_with_its_exit(
    tmp_path: Path,
) -> None:
    run_dir, _ = recovered_run(tmp_path)
    build_transcript(run_dir)
    (run_dir / "agent.resume-1.log").unlink()

    with pytest.raises(RuntimeError, match="no segment log"):
        verify_run(run_dir, run_token=TOKEN, require_live=True)


def test_recovered_archive_rejects_missing_logs_but_kept_transcript_segments(
    tmp_path: Path,
) -> None:
    run_dir, _ = recovered_run(tmp_path)
    build_transcript(run_dir)
    (run_dir / "agent.resume-1.log").unlink()
    (run_dir / "agent.resume-1.log.exit").unlink()

    with pytest.raises(RuntimeError, match="no resume segment"):
        verify_run(run_dir, run_token=TOKEN, require_live=True)


def test_recovered_archive_rejects_a_concatenated_agent_log(
    tmp_path: Path,
) -> None:
    run_dir, _ = recovered_run(tmp_path)
    build_transcript(run_dir)
    write_log(
        run_dir / "agent.log",
        fixture("crashed.jsonl") + fixture("resumed.jsonl"),
    )
    (run_dir / "agent.resume-1.log").unlink()
    (run_dir / "agent.resume-1.log.exit").unlink()

    with pytest.raises(RuntimeError, match="exactly one pi session header"):
        verify_run(run_dir, run_token=TOKEN, require_live=True)


def test_transcript_refuses_an_orphan_resume_exit(tmp_path: Path) -> None:
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    write_segment(run_dir, "agent.log", "crashed.jsonl", 137)
    (run_dir / "agent.resume-1.log.exit").write_text("0\n", encoding="utf-8")

    ret = transcript_main(
        [
            "--log",
            str(run_dir / "agent.log"),
            "--out",
            str(run_dir / "transcript.json"),
            "--exit-code",
            "137",
            "--require-agent-exit",
        ]
    )

    assert ret == 2


def test_transcript_refuses_recovery_metadata_without_logs(tmp_path: Path) -> None:
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    write_segment(run_dir, "agent.log", "crashed.jsonl", 137)
    (run_dir / "transcript.json").write_text(
        json.dumps({"segments": [{"log": "agent.log"}, {"log": "agent.resume-1.log"}]}),
        encoding="utf-8",
    )

    ret = transcript_main(
        [
            "--log",
            str(run_dir / "agent.log"),
            "--out",
            str(run_dir / "transcript.json"),
            "--exit-code",
            "137",
            "--require-agent-exit",
        ]
    )

    assert ret == 2


def test_crash_and_resume_count_each_request_and_action_once(tmp_path: Path) -> None:
    run_dir, _ = recovered_run(tmp_path)
    build_transcript(run_dir)
    transcript = json.loads((run_dir / "transcript.json").read_text(encoding="utf-8"))

    assert transcript["error"] is None
    assert transcript["usage"]["requests"] == 2
    assert transcript["usage"]["input"] == 20
    assert transcript["usage"]["output"] == 4
    assert [call["name"] for call in transcript["tool_calls"]] == ["play_hand"]
    assert transcript["session_id"] == session_id("crashed.jsonl")
    assert [segment["exit"] for segment in transcript["segments"]] == [137, 0]
    assert len(transcript["raw_events"]) == len(fixture("crashed.jsonl")) + len(
        fixture("resumed.jsonl")
    )


def test_retry_exhaustion_and_resume_count_each_request_once(tmp_path: Path) -> None:
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    write_segment(run_dir, "agent.log", "exhausted.jsonl", 0)
    write_segment(run_dir, "agent.resume-1.log", "resumed-exhausted.jsonl", 0)
    build_transcript(run_dir)
    transcript = json.loads((run_dir / "transcript.json").read_text(encoding="utf-8"))

    assert transcript["error"] is None
    assert transcript["usage"]["requests"] == 32
    assert transcript["usage"]["input"] == 5
    assert transcript["usage"]["output"] == 2
    assert transcript["tool_calls"] == []


def test_recovered_archive_passes_the_original_verifier(tmp_path: Path) -> None:
    run_dir, result = recovered_run(tmp_path)
    build_transcript(run_dir)

    assert verify_run(run_dir, run_token=TOKEN, require_live=True) == result


def test_recovered_archive_rejects_a_forged_transcript(tmp_path: Path) -> None:
    run_dir, _ = recovered_run(tmp_path)
    build_transcript(run_dir)
    path = run_dir / "transcript.json"
    transcript = json.loads(path.read_text(encoding="utf-8"))
    transcript["usage"]["requests"] = 99
    path.write_text(json.dumps(transcript) + "\n", encoding="utf-8")

    with pytest.raises(RuntimeError, match="usage or actions"):
        verify_run(run_dir, run_token=TOKEN, require_live=True)


def test_recovered_archive_rejects_a_missing_segment(tmp_path: Path) -> None:
    run_dir, _ = recovered_run(tmp_path)
    build_transcript(run_dir)
    (run_dir / "agent.resume-1.log").rename(run_dir / "agent.resume-2.log")
    (run_dir / "agent.resume-1.log.exit").rename(run_dir / "agent.resume-2.log.exit")

    with pytest.raises(RuntimeError, match="missing a resume segment"):
        verify_run(run_dir, run_token=TOKEN, require_live=True)


def test_recovered_archive_rejects_too_many_restarts(tmp_path: Path) -> None:
    run_dir, _ = recovered_run(tmp_path)
    build_transcript(run_dir)
    for number in range(2, 5):
        write_segment(run_dir, f"agent.resume-{number}.log", "crashed.jsonl", 137)

    with pytest.raises(RuntimeError, match="more than three"):
        verify_run(run_dir, run_token=TOKEN, require_live=True)


def test_recovered_archive_rejects_a_nonvoluntary_final_segment(tmp_path: Path) -> None:
    run_dir, _ = recovered_run(tmp_path)
    build_transcript(run_dir)
    header = next(event for event in fixture("resumed.jsonl") if event.get("type") == "session")
    events = fixture("exhausted.jsonl")
    events[0] = {**events[0], **{key: header[key] for key in ("id", "timestamp", "cwd")}}
    write_log(run_dir / "agent.resume-1.log", events)
    (run_dir / "agent.resume-1.log.exit").write_text("0\n", encoding="utf-8")

    with pytest.raises(RuntimeError, match="final pi invocation"):
        verify_run(run_dir, run_token=TOKEN, require_live=True)


def test_recovered_archive_rejects_a_different_session(tmp_path: Path) -> None:
    run_dir, _ = recovered_run(tmp_path)
    build_transcript(run_dir)
    shutil.copyfile(FIXTURES / "exhausted.jsonl", run_dir / "agent.resume-1.log")
    (run_dir / "agent.resume-1.log.exit").write_text("137\n", encoding="utf-8")

    with pytest.raises(RuntimeError, match="one session"):
        verify_run(run_dir, run_token=TOKEN, require_live=True)


def test_transcript_rejects_a_mismatched_final_exit_code(tmp_path: Path) -> None:
    run_dir, _ = recovered_run(tmp_path)

    ret = transcript_main(
        [
            "--log",
            str(run_dir / "agent.log"),
            "--out",
            str(run_dir / "transcript.json"),
            "--exit-code",
            "137",
            "--require-agent-exit",
        ]
    )

    assert ret == 2


def test_legacy_single_segment_still_works_without_an_exit_file(
    tmp_path: Path,
) -> None:
    log = tmp_path / "agent.log"
    log.write_text((FIXTURES / "resumed.jsonl").read_text(encoding="utf-8"), encoding="utf-8")
    out = tmp_path / "transcript.json"

    assert transcript_main(["--log", str(log), "--out", str(out)]) == 0
    transcript = json.loads(out.read_text(encoding="utf-8"))
    assert transcript["schema"] == "balatro-bench/transcript/1"
    assert transcript["error"] is None
    assert "segments" not in transcript


def test_run_panel_uses_the_shared_recovered_archive_check(tmp_path: Path) -> None:
    from tests.test_run_panel import make_panel, run_panel

    path = make_panel(tmp_path)
    panel = run_panel.load_panel(path)
    slot = panel.slots[0]
    runs_root = path.parent.parent
    run_dir = runs_root / f"20261212-000000Z-batch-1-deepseek-flash-{slot.seed}"
    run_dir.mkdir()
    result = terminal_result(seed=slot.seed)
    events = terminal_events(result, arguments={"card_ids": [1, 2]})
    events[0]["run"]["token"] = TOKEN
    events[-1]["run"]["token"] = TOKEN
    write_prefix(run_dir, events)
    (run_dir / "server-result.json").write_text(
        json.dumps(result) + "\n", encoding="utf-8"
    )
    write_segment(run_dir, "agent.log", "crashed.jsonl", 137)
    write_segment(run_dir, "agent.resume-1.log", "resumed.jsonl", 0)
    build_transcript(run_dir)

    facts = run_panel._verify_run(
        run_dir,
        slot,
        label="batch-1-deepseek-flash",
        runs_root=runs_root,
    )
    assert facts["run_id"] == run_dir.name

    transcript_path = run_dir / "transcript.json"
    transcript = json.loads(transcript_path.read_text(encoding="utf-8"))
    transcript["usage"]["requests"] = 99
    transcript_path.write_text(json.dumps(transcript) + "\n", encoding="utf-8")
    with pytest.raises(run_panel.PanelError):
        run_panel._verify_run(
            run_dir,
            slot,
            label="batch-1-deepseek-flash",
            runs_root=runs_root,
        )


def test_publisher_uses_the_shared_recovered_archive_check(tmp_path: Path) -> None:
    from balatro_bench import publish

    runs = tmp_path / "runs"
    runs.mkdir()
    run_dir = runs / "20261212-000000Z-model-SEED01"
    run_dir.mkdir()
    result = terminal_result(seed=SEED)
    (run_dir / "server-result.json").write_text(
        json.dumps(result) + "\n", encoding="utf-8"
    )
    write_segment(run_dir, "agent.log", "crashed.jsonl", 137)
    write_segment(run_dir, "agent.resume-1.log", "exhausted.jsonl", 0)

    with pytest.raises(ValueError, match="one session"):
        publish.publish_results(
            runs,
            labels="model",
            out=tmp_path / "published",
            client="pi",
        )
