from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest

from balatro_bench.dima_client import DimaClient, _collect

FAKE_DIM = f"""#!{sys.executable}
import json, os, sys
from pathlib import Path
argv = sys.argv[1:]
with Path(os.environ["DIMA_LOG"]).open("a") as handle:
    handle.write(json.dumps({{"argv": argv, "home": os.environ.get("HOME", "")}}) + "\\n")
if argv and argv[0] in ("provider", "mcp"):
    if argv[0] == "mcp" and argv[1] == "add-json":
        Path(os.environ["DIMA_MCP"]).write_text(argv[3])
    print("ok")
else:
    Path(os.environ["DIMA_DUMP"]).write_text(json.dumps({{"argv": argv, "home": os.environ.get("HOME", "")}}))
    print(json.dumps({{"jsonrpc": "2.0", "method": "session.event", "params": {{"event": {{"type": "step", "name": "tool-use", "data": {{"call": {{"id": "c1", "name": "codemode", "input": {{"code": "x"}}}}}}}}}}}}))
    print(json.dumps({{"jsonrpc": "2.0", "method": "session.event", "params": {{"event": {{"type": "step", "name": "tool-result", "data": {{"results": [{{"call_id": "c1", "result": {{"isError": False}}}}]}}}}}}}}))
    print(json.dumps({{"jsonrpc": "2.0", "method": "session.event", "params": {{"event": {{"type": "model", "name": "usage", "data": {{"usage": {{"totalTokens": 7}}}}}}}}}}))
    print(json.dumps({{"jsonrpc": "2.0", "method": "session.event", "params": {{"event": {{"type": "step", "name": "text", "data": {{"delta": "done"}}}}}}}}))
"""

SERVER_COMMAND = ["python", "-m", "balatro_bench.server"]
SERVER_ENV = {"BALATRO_BENCH_SEED": "TESTSEED"}


@pytest.fixture()
def fake_dim(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    for key in list(os.environ):
        if key.startswith("BALATRO_BENCH_DIMA_") or key == "BALATRO_BENCH_SERVER_URL":
            monkeypatch.delenv(key, raising=False)
    binary = tmp_path / "fake-dim"
    binary.write_text(FAKE_DIM)
    binary.chmod(0o755)
    dump = tmp_path / "dump.json"
    monkeypatch.setenv("BALATRO_BENCH_DIMA_BIN", str(binary))
    monkeypatch.setenv("DIMA_DUMP", str(dump))
    monkeypatch.setenv("DIMA_MCP", str(tmp_path / "mcp.json"))
    monkeypatch.setenv("DIMA_LOG", str(tmp_path / "log.jsonl"))
    monkeypatch.setenv("BALATRO_BENCH_DIMA_MODEL", "group/test")
    monkeypatch.setenv("BALATRO_BENCH_DIMA_BASE_URL", "https://example.test/v1")
    monkeypatch.setenv("BALATRO_BENCH_DIMA_API_KEY", "test-key")
    return dump


def _invocations(tmp_path: Path) -> list[dict]:
    return [
        json.loads(line)
        for line in (tmp_path / "log.jsonl").read_text(encoding="utf-8").splitlines()
    ]


def test_http_entry_and_provider_are_wired_and_model_comes_from_env(
    fake_dim: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("BALATRO_BENCH_SERVER_URL", "http://game:8000/mcp")

    transcript = DimaClient().run(SERVER_COMMAND, SERVER_ENV, tmp_path, "play")

    assert transcript.error is None
    assert transcript.final_text == "done"
    assert transcript.tool_calls == [{"name": "codemode", "arguments": {"code": "x"}, "ok": True}]
    assert transcript.usage == {"totalTokens": 7}

    assert json.loads((tmp_path / "mcp.json").read_text(encoding="utf-8")) == {
        "type": "http",
        "url": "http://game:8000/mcp",
    }
    calls = _invocations(tmp_path)
    provider_add = next(c for c in calls if c["argv"][:2] == ["provider", "add"])
    assert "--api-key" in provider_add["argv"]
    assert provider_add["argv"][provider_add["argv"].index("--api-key") + 1] == "test-key"
    assert any(c["argv"][:2] == ["mcp", "toggle"] for c in calls)

    record = json.loads(fake_dim.read_text(encoding="utf-8"))
    assert record["argv"][0] == "exec"
    assert "--provider" in record["argv"] and "bench" in record["argv"]
    assert record["home"].endswith("dima-home")


def test_missing_model_is_a_configuration_error(
    fake_dim: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("BALATRO_BENCH_DIMA_MODEL")

    transcript = DimaClient().run(SERVER_COMMAND, SERVER_ENV, tmp_path, "play")

    assert transcript.error is not None
    assert "BALATRO_BENCH_DIMA_MODEL" in transcript.error


def test_collect_marks_a_failed_call_and_keeps_usage() -> None:
    def envelope(kind: str, name: str, data: dict) -> dict:
        return {
            "method": "session.event",
            "params": {"event": {"type": kind, "name": name, "data": data}},
        }

    events = [
        envelope("step", "tool-use", {"call": {"id": "a", "name": "codemode", "input": {}}}),
        envelope("step", "tool-result", {"results": [{"call_id": "a", "result": {"isError": True}}]}),
        envelope("model", "usage", {"usage": {"totalTokens": 3}}),
    ]

    text, calls, usage = _collect(events)

    assert text == ""
    assert calls == [{"name": "codemode", "arguments": {}, "ok": False}]
    assert usage == {"totalTokens": 3}
