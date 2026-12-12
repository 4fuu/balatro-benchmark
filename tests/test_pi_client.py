from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest

from balatro_bench.pi_client import PiClient, is_verified_wrap_up
from tests.wrap_up_fixtures import wrap_up_case

FAKE_PI = f"""#!{sys.executable}
import json, os, sys
from pathlib import Path
argv = sys.argv[1:]
agent_dir = Path(argv[argv.index("--agent-dir") + 1])
files = {{p.name: p.read_text() for p in sorted(agent_dir.iterdir()) if p.is_file()}}
Path(os.environ["PI_DUMP"]).write_text(json.dumps({{"argv": argv, "files": files}}))
print(json.dumps({{"type": "session", "version": 3, "id": "fake", "cwd": os.getcwd()}}))
print(json.dumps({{"type": "message_end", "message": {{"role": "assistant", "content": [{{"type": "text", "text": "done"}}], "stopReason": "stop", "usage": {{"input": 1}}}}}}))
print(json.dumps({{"type": "agent_settled", "aborted": False}}))
"""

SERVER_COMMAND = ["python", "-m", "balatro_bench.server"]
SERVER_ENV = {"BALATRO_BENCH_SEED": "TESTSEED"}


@pytest.fixture()
def fake_pi(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    for key in list(os.environ):
        if key.startswith("BALATRO_BENCH_PI_") or key == "BALATRO_BENCH_SERVER_URL":
            monkeypatch.delenv(key, raising=False)
    binary = tmp_path / "fake-pi"
    binary.write_text(FAKE_PI)
    binary.chmod(0o755)
    dump = tmp_path / "dump.json"
    monkeypatch.setenv("BALATRO_BENCH_PI_BIN", str(binary))
    monkeypatch.setenv("PI_DUMP", str(dump))
    return dump


def test_supplied_config_is_copied_and_wired(fake_pi: Path, tmp_path: Path) -> None:
    config = tmp_path / "config"
    config.mkdir()
    models = '{"providers": {"custom": {"apiKey": "$MY_KEY"}}}\n'
    (config / "models.json").write_text(models)
    other = {"mcpServers": {"other": {"url": "http://other"}}}
    (config / "mcp.json").write_text(json.dumps(other))

    transcript = PiClient().run(SERVER_COMMAND, SERVER_ENV, tmp_path, "play", client_config=config)

    assert transcript.error is None
    assert transcript.final_text == "done"
    dump = json.loads(fake_pi.read_text())
    assert dump["files"]["models.json"] == models
    assert json.loads(dump["files"]["settings.json"]) == {
        "retry": {"enabled": True, "maxRetries": 30}
    }
    mcp = json.loads(dump["files"]["mcp.json"])
    assert mcp["mcpServers"]["other"] == {"url": "http://other"}
    bench = mcp["mcpServers"]["balatro"]
    assert bench["command"] == "python"
    assert bench["args"] == ["-m", "balatro_bench.server"]
    assert bench["env"] == SERVER_ENV
    assert bench["cwd"] == str(tmp_path)
    assert "--provider" not in dump["argv"]
    # The caller's directory is never written to.
    assert json.loads((config / "mcp.json").read_text()) == other
    assert sorted(p.name for p in config.iterdir()) == ["mcp.json", "models.json"]


def test_supplied_settings_keep_unrelated_keys_and_gain_retry_budget(
    fake_pi: Path, tmp_path: Path
) -> None:
    config = tmp_path / "config"
    config.mkdir()
    (config / "models.json").write_text("{}")
    original = {
        "theme": "dark",
        "notifications": {"enabled": False},
        "retry": {
            "baseDelayMs": 500,
            "provider": {"maxRetries": 0},
        },
    }
    (config / "settings.json").write_text(json.dumps(original))

    transcript = PiClient().run(SERVER_COMMAND, SERVER_ENV, tmp_path, "play", client_config=config)

    assert transcript.error is None
    dump = json.loads(fake_pi.read_text())
    settings = json.loads(dump["files"]["settings.json"])
    assert settings["theme"] == "dark"
    assert settings["notifications"] == {"enabled": False}
    assert settings["retry"] == {
        "enabled": True,
        "maxRetries": 30,
        "baseDelayMs": 500,
        "provider": {"maxRetries": 0},
    }
    assert json.loads((config / "settings.json").read_text()) == original


def test_server_url_replaces_the_stdio_entry(fake_pi: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BALATRO_BENCH_SERVER_URL", "http://game:8000/mcp")
    config = tmp_path / "config"
    config.mkdir()
    (config / "models.json").write_text("{}")

    transcript = PiClient().run(SERVER_COMMAND, SERVER_ENV, tmp_path, "play", client_config=config)

    assert transcript.error is None
    dump = json.loads(fake_pi.read_text())
    mcp = json.loads(dump["files"]["mcp.json"])
    entry = mcp["mcpServers"]["balatro"]
    assert entry["url"] == "http://game:8000/mcp"
    assert entry["description"]
    assert not (config / "mcp.json").exists()


def test_convenience_mode_installs_the_shipped_catalog(fake_pi: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BALATRO_BENCH_PI_MODEL", "group/deepseek-flash")
    monkeypatch.setenv("BALATRO_BENCH_PI_BASE_URL", "https://api.example.com/v1")
    monkeypatch.setenv("BALATRO_BENCH_PI_API_KEY", "sk-secret")

    transcript = PiClient().run(SERVER_COMMAND, SERVER_ENV, tmp_path, "play")

    assert transcript.error is None
    dump = json.loads(fake_pi.read_text())
    assert json.loads(dump["files"]["settings.json"]) == {
        "retry": {"enabled": True, "maxRetries": 30}
    }
    catalog = json.loads(dump["files"]["models.json"])
    bench = catalog["providers"]["bench"]
    assert bench["apiKey"] == "$BALATRO_BENCH_PI_API_KEY"
    assert bench["baseUrl"] == "https://api.example.com/v1"
    entry = next(m for m in bench["models"] if m["id"] == "group/deepseek-flash")
    # Without the reasoning flag and the level map pi sends no thinking parameter.
    assert entry["reasoning"] is True
    assert entry["thinkingLevelMap"]["max"] == "max"
    argv = dump["argv"]
    assert argv[argv.index("--provider") + 1] == "bench"
    assert argv[argv.index("--model") + 1] == "group/deepseek-flash"
    assert argv[argv.index("--thinking") + 1] == "max"
    # The key value never reaches a file or the command line.
    assert "sk-secret" not in fake_pi.read_text()


def test_usage_sums_every_assistant_request(fake_pi: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BALATRO_BENCH_PI_MODEL", "group/deepseek-flash")
    monkeypatch.setenv("BALATRO_BENCH_PI_API_KEY", "k")
    binary = tmp_path / "fake-pi-usage"
    binary.write_text(f"""#!{sys.executable}
import json
print(json.dumps({{"type": "session", "version": 3, "id": "usage"}}))
for role, usage in (
    ("user", None),
    ("assistant", {{"input": 100, "output": 10, "cacheRead": 1000, "cacheWrite": 0, "reasoning": 4, "totalTokens": 1110}}),
    ("toolResult", None),
    ("assistant", {{"input": 50, "output": 7, "cacheRead": 900, "cacheWrite": 1, "reasoning": 2, "totalTokens": 958}}),
):
    message = {{"role": role, "content": [], "stopReason": "stop"}}
    if usage:
        message["usage"] = usage
    print(json.dumps({{"type": "message_end", "message": message}}))
print(json.dumps({{"type": "agent_settled", "aborted": False}}))
""")
    binary.chmod(0o755)
    monkeypatch.setenv("BALATRO_BENCH_PI_BIN", str(binary))

    transcript = PiClient().run(SERVER_COMMAND, SERVER_ENV, tmp_path, "play")

    assert transcript.error is None
    assert transcript.usage["input"] == 150
    assert transcript.usage["output"] == 17
    assert transcript.usage["cacheRead"] == 1900
    assert transcript.usage["cacheWrite"] == 1
    assert transcript.usage["reasoning"] == 6
    assert transcript.usage["requests"] == 2


def test_explicit_model_selection_with_supplied_config(fake_pi: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BALATRO_BENCH_PI_PROVIDER", "custom")
    monkeypatch.setenv("BALATRO_BENCH_PI_MODEL", "m2")
    monkeypatch.setenv("BALATRO_BENCH_PI_THINKING", "high")
    config = tmp_path / "config"
    config.mkdir()
    models = '{"providers": {"custom": {}}}\n'
    (config / "models.json").write_text(models)

    transcript = PiClient().run(SERVER_COMMAND, SERVER_ENV, tmp_path, "play", client_config=config)

    assert transcript.error is None
    dump = json.loads(fake_pi.read_text())
    argv = dump["argv"]
    assert argv[argv.index("--provider") + 1] == "custom"
    assert argv[argv.index("--model") + 1] == "m2"
    assert argv[argv.index("--thinking") + 1] == "high"
    assert dump["files"]["models.json"] == models


def test_missing_config_dir_reports_error(fake_pi: Path, tmp_path: Path) -> None:
    transcript = PiClient().run(SERVER_COMMAND, SERVER_ENV, tmp_path, "play", client_config=tmp_path / "nope")
    assert transcript.error is not None
    assert "not found" in transcript.error


def test_malformed_mcp_json_reports_error(fake_pi: Path, tmp_path: Path) -> None:
    config = tmp_path / "config"
    config.mkdir()
    (config / "mcp.json").write_text("not json")

    transcript = PiClient().run(SERVER_COMMAND, SERVER_ENV, tmp_path, "play", client_config=config)

    assert transcript.error is not None
    assert "could not prepare" in transcript.error


def test_provider_error_is_reported_even_when_pi_exits_zero(
    fake_pi: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fixture = Path(__file__).parent / "fixtures" / "pi" / "provider_error.jsonl"
    binary = tmp_path / "fake-pi-provider"
    binary.write_text(
        f"#!{sys.executable}\nimport sys\nsys.stdout.write({fixture.read_text(encoding='utf-8')!r})\n"
    )
    binary.chmod(0o755)
    monkeypatch.setenv("BALATRO_BENCH_PI_BIN", str(binary))

    transcript = PiClient().run(SERVER_COMMAND, SERVER_ENV, tmp_path, "play")

    assert transcript.error is not None
    assert "model request failed" in transcript.error


def test_a_clean_event_stream_has_no_error(
    fake_pi: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fixture = Path(__file__).parent / "fixtures" / "pi" / "clean_exit.jsonl"
    binary = tmp_path / "fake-pi-clean"
    binary.write_text(
        f"#!{sys.executable}\nimport sys\nsys.stdout.write({fixture.read_text(encoding='utf-8')!r})\n"
    )
    binary.chmod(0o755)
    monkeypatch.setenv("BALATRO_BENCH_PI_BIN", str(binary))

    transcript = PiClient().run(SERVER_COMMAND, SERVER_ENV, tmp_path, "play")

    assert transcript.error is None
    assert transcript.final_text == "I am done."


def _terminal_tool_result_event(transcript: dict) -> dict:
    for event in transcript["raw_events"]:
        if event.get("type") != "message_end":
            continue
        message = event.get("message")
        if isinstance(message, dict) and message.get("role") == "toolResult":
            return event
    raise AssertionError("fixture has no toolResult message")


def _terminal_tool_result(transcript: dict) -> dict:
    return _terminal_tool_result_event(transcript)["message"]


def _terminal_text(transcript: dict) -> str:
    return _terminal_tool_result(transcript)["content"][0]["text"]


def _set_terminal_text(transcript: dict, text: str) -> None:
    _terminal_tool_result(transcript)["content"][0]["text"] = text
    _outer_event(transcript, "tool_execution_end")["result"]["content"][0]["text"] = text


def _outer_event(transcript: dict, kind: str) -> dict:
    for event in transcript["raw_events"]:
        if event.get("type") == kind and event.get("toolName") == "play_hand":
            return event
    raise AssertionError(f"fixture has no outer {kind}")


def _set_ended(result: dict, events: list[dict], ended: str) -> None:
    result["ended"] = ended
    result["won"] = False
    events[-1]["result"] = dict(result)


@pytest.mark.parametrize("rendering", ["full", "compact"])
def test_verified_wrap_up_accepts_terminal_loss_and_win(rendering: str) -> None:
    for ended, won in (("game_over", False), ("won", True)):
        result, transcript, events = wrap_up_case(
            rendering=rendering, ended=ended, won=won
        )
        assert result["phase"] == ("game_over" if ended == "game_over" else "round_eval")
        assert is_verified_wrap_up(transcript, result, events)
        lines = _terminal_text(transcript).splitlines()
        assert lines[0].startswith("OK:")
        if rendering == "full":
            assert lines[1] == "# Turn"
            assert "## Run over" in lines
        else:
            assert "Legal: - none (the run is over)" in lines
        names = {
            event.get("toolName")
            for event in transcript["raw_events"]
            if event.get("type", "").startswith("tool_execution_")
        }
        assert "play_hand" in names
        assert "mcp__balatro__balatro_play_hand" in names


@pytest.mark.parametrize("rendering", ["full", "compact"])
def test_verified_wrap_up_allows_an_earlier_rejected_move(rendering: str) -> None:
    result, transcript, events = wrap_up_case(rendering=rendering)
    rejected = {
        "type": "toolCall",
        "id": "call-rejected",
        "name": "play_hand",
        "arguments": {"card_ids": [1]},
    }
    transcript["raw_events"][4:4] = [
        {
            "type": "message_end",
            "message": {
                "role": "assistant",
                "content": [rejected],
                "stopReason": "toolUse",
            },
        },
        {
            "type": "tool_execution_start",
            "toolCallId": "call-rejected",
            "toolName": "play_hand",
        },
        {
            "type": "tool_execution_end",
            "toolCallId": "call-rejected",
            "toolName": "play_hand",
            "isError": False,
            "result": {
                "content": [{"type": "text", "text": "rejected"}],
                "details": {"action": "play_hand", "ok": False, "full": False},
            },
        },
        {
            "type": "message_end",
            "message": {
                "role": "toolResult",
                "toolCallId": "call-rejected",
                "toolName": "play_hand",
                "content": [{"type": "text", "text": "rejected"}],
                "isError": False,
            },
        },
    ]
    assert is_verified_wrap_up(transcript, result, events)


@pytest.mark.parametrize(
    "mutate",
    [
        pytest.param(
            lambda result, transcript, events: transcript.__setitem__("raw_events", []),
            id="missing-raw-events",
        ),
        pytest.param(
            lambda result, transcript, events: transcript.__setitem__(
                "raw_events", "not-a-list"
            ),
            id="raw-events-not-a-list",
        ),
        pytest.param(
            lambda result, transcript, events: transcript.__setitem__(
                "error", "a different failure"
            ),
            id="error-reason-mismatch",
        ),
        pytest.param(
            lambda result, transcript, events: transcript["raw_events"].insert(
                -4,
                {
                    "type": "message_end",
                    "message": {
                        "role": "assistant",
                        "content": [],
                        "stopReason": "error",
                    },
                },
            ),
            id="earlier-assistant-error",
        ),
        pytest.param(
            lambda result, transcript, events: transcript["raw_events"].insert(
                -4, {"type": "auto_retry_end", "success": False}
            ),
            id="retry",
        ),
        pytest.param(
            lambda result, transcript, events: next(
                event
                for event in transcript["raw_events"]
                if event.get("type") == "agent_end"
            ).__setitem__("willRetry", True),
            id="will-retry",
        ),
        pytest.param(
            lambda result, transcript, events: transcript["raw_events"][-1].__setitem__(
                "aborted", True
            ),
            id="aborted",
        ),
        pytest.param(
            lambda result, transcript, events: _outer_event(
                transcript, "tool_execution_start"
            ).__setitem__("toolCallId", "wrong-call"),
            id="outer-start-id-mismatch",
        ),
        pytest.param(
            lambda result, transcript, events: _outer_event(
                transcript, "tool_execution_end"
            ).__setitem__("toolName", "discard_hand"),
            id="outer-end-name-mismatch",
        ),
        pytest.param(
            lambda result, transcript, events: _outer_event(
                transcript, "tool_execution_end"
            ).__setitem__("isError", True),
            id="failed-execution-end",
        ),
        pytest.param(
            lambda result, transcript, events: _outer_event(
                transcript, "tool_execution_end"
            )["result"]["details"].__setitem__("ok", False),
            id="rejected-move-details",
        ),
        pytest.param(
            lambda result, transcript, events: transcript["raw_events"].remove(
                _terminal_tool_result_event(transcript)
            ),
            id="missing-tool-result",
        ),
        pytest.param(
            lambda result, transcript, events: _set_terminal_text(
                transcript,
                _terminal_text(transcript).replace(
                    "Phase: game_over", "Phase: selecting_hand"
                ),
            ),
            id="phase-mismatch",
        ),
        pytest.param(
            lambda result, transcript, events: _set_terminal_text(
                transcript,
                _terminal_text(transcript).replace(
                    "## Run over\nEnded: game_over · won: no", ""
                ),
            ),
            id="missing-run-over",
        ),
        pytest.param(
            lambda result, transcript, events: events[-2]["arguments"].__setitem__(
                "card_ids", [9, 9]
            ),
            id="server-action-arguments-mismatch",
        ),
        pytest.param(
            lambda result, transcript, events: events[-2]["state"].__setitem__(
                "phase", "selecting_hand"
            ),
            id="server-action-phase-mismatch",
        ),
        pytest.param(
            lambda result, transcript, events: events[-2]["replay"].__setitem__(
                "phase", "selecting_hand"
            ),
            id="server-action-replay-phase-mismatch",
        ),
        pytest.param(
            lambda result, transcript, events: _set_ended(result, events, "agent_exit"),
            id="agent-exit",
        ),
        pytest.param(
            lambda result, transcript, events: _set_ended(
                result, events, "step_budget"
            ),
            id="step-budget",
        ),
        pytest.param(
            lambda result, transcript, events: transcript["raw_events"].insert(
                -4,
                {
                    "type": "message_end",
                    "message": {
                        "role": "assistant",
                        "content": [
                            {
                                "type": "toolCall",
                                "id": "call-pending",
                                "name": "play_hand",
                                "arguments": {"card_ids": [1]},
                            }
                        ],
                        "stopReason": "toolUse",
                    },
                },
            ),
            id="pending-table-call",
        ),
        pytest.param(
            lambda result, transcript, events: transcript["raw_events"].insert(
                -4,
                {
                    "type": "tool_execution_start",
                    "toolCallId": "call-note",
                    "toolName": "bash",
                },
            ),
            id="later-execution-before-failure",
        ),
        pytest.param(
            lambda result, transcript, events: transcript["raw_events"].insert(
                -4,
                {
                    "type": "tool_execution_start",
                    "toolCallId": "call-wrap-up",
                    "toolName": "bash",
                },
            ),
            id="executed-wrap-up-call",
        ),
        pytest.param(
            lambda result, transcript, events: transcript["raw_events"][-4]["message"][
                "content"
            ].append(
                {
                    "type": "toolCall",
                    "id": "call-table-wrap-up",
                    "name": "play_hand",
                    "arguments": {"card_ids": [1]},
                }
            ),
            id="failing-message-table-call",
        ),
    ],
)
def test_verified_wrap_up_rejects_incomplete_or_contradictory_evidence(mutate) -> None:
    result, transcript, events = wrap_up_case()
    mutate(result, transcript, events)
    assert not is_verified_wrap_up(transcript, result, events)


@pytest.mark.parametrize("rendering", ["full", "compact"])
def test_verified_wrap_up_rejects_nonempty_legal_actions(rendering: str) -> None:
    result, transcript, events = wrap_up_case(
        rendering=rendering, legal=["balatro_play_hand(card_ids)"]
    )
    assert not is_verified_wrap_up(transcript, result, events)


def test_wrap_up_requires_consistent_legal_actions() -> None:
    result, transcript, events = wrap_up_case(rendering="compact")
    _set_terminal_text(transcript, _terminal_text(transcript) + "\nLegal: play_hand")
    assert not is_verified_wrap_up(transcript, result, events)


def test_wrap_up_rejects_an_outstanding_call_before_the_final_play() -> None:
    result, transcript, events = wrap_up_case()
    transcript["raw_events"][4]["message"]["content"].insert(
        0, {"type": "toolCall", "name": "discard_hand", "id": "unresolved"}
    )
    assert not is_verified_wrap_up(transcript, result, events)


@pytest.mark.parametrize("field", ["state", "replay"])
def test_wrap_up_requires_matching_lifecycle_phase(field: str) -> None:
    result, transcript, events = wrap_up_case()
    events[-1][field] = {**events[-1][field], "phase": "selecting_hand"}
    assert not is_verified_wrap_up(transcript, result, events)


def test_verified_wrap_up_rejects_contradictory_result_outcome() -> None:
    result, transcript, events = wrap_up_case()
    result["phase"] = "round_eval"
    events[-2]["state"]["phase"] = "round_eval"
    events[-1]["state"]["phase"] = "round_eval"
    events[-1]["replay"]["phase"] = "round_eval"
    events[-1]["result"] = dict(result)
    assert not is_verified_wrap_up(transcript, result, events)

    result, transcript, events = wrap_up_case(ended="won", won=True)
    result["won"] = False
    events[-1]["result"] = dict(result)
    assert not is_verified_wrap_up(transcript, result, events)
