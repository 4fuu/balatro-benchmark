from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest

from balatro_bench.uat_client import UatClient

FAKE_UAT = f"""#!{sys.executable}
import json, os, sys
from pathlib import Path
config = Path(os.environ["UAT_CONFIG_DIR"])
files = {{p.name: p.read_text() for p in sorted(config.iterdir()) if p.is_file()}}
Path(os.environ["UAT_DUMP"]).write_text(json.dumps({{
    "argv": sys.argv[1:],
    "files": files,
    "key": os.environ.get("UAT_API_KEY", ""),
    "offline": os.environ.get("UAT_OFFLINE", ""),
    "thinking": os.environ.get("UAT_THINKING", ""),
}}))
for event in [
    {{"kind": "assistant_text", "text": "done"}},
    {{"kind": "tool_call", "call_id": "c1", "name": "code_exec", "arguments": {{"code": "balatro.balatro_select_blind({{}})"}}}},
    {{"kind": "tool_result", "call_id": "c1", "name": "code_exec", "output": "ok", "failed": False}},
    {{"kind": "tool_call", "call_id": "c2", "name": "code_exec", "arguments": {{}}}},
    {{"kind": "tool_result", "call_id": "c2", "name": "code_exec", "output": "boom", "failed": True}},
    {{"kind": "tool_call", "call_id": "c3", "name": "read", "arguments": {{}}}},
    {{"kind": "usage", "input": 10, "output": 5, "cache_read": 1, "cache_write": 2, "total": 16}},
    {{"kind": "usage", "input": 3, "output": 2, "total": 5}},
]:
    print(json.dumps(event))
"""

SERVER_COMMAND = ["python", "-m", "balatro_bench.server"]
SERVER_ENV = {"BALATRO_BENCH_SEED": "TESTSEED"}


@pytest.fixture()
def fake_uat(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    for key in list(os.environ):
        if key.startswith("BALATRO_BENCH_UAT_") or key == "BALATRO_BENCH_SERVER_URL":
            monkeypatch.delenv(key, raising=False)
    binary = tmp_path / "fake-uat"
    binary.write_text(FAKE_UAT)
    binary.chmod(0o755)
    dump = tmp_path / "dump.json"
    monkeypatch.setenv("BALATRO_BENCH_UAT_BIN", str(binary))
    monkeypatch.setenv("UAT_DUMP", str(dump))
    return dump


def test_supplied_config_is_copied_and_wired(fake_uat: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    config = tmp_path / "config"
    config.mkdir()
    models = '{"providers": {"custom": {"models": [{"id": "m"}]}}}\n'
    (config / "models.json").write_text(models)
    (config / "mcp.json").write_text(json.dumps({"servers": {"other": {"url": "http://other"}}}))
    monkeypatch.setenv("BALATRO_BENCH_SERVER_URL", "http://game:8000/mcp")

    transcript = UatClient().run(SERVER_COMMAND, SERVER_ENV, tmp_path, "play", client_config=config)

    assert transcript.error is None
    dump = json.loads(fake_uat.read_text())
    assert dump["files"]["models.json"] == models
    mcp = json.loads(dump["files"]["mcp.json"])
    assert mcp["servers"]["other"] == {"url": "http://other"}
    assert mcp["servers"]["balatro"]["transport"] == "streamable-http"
    assert mcp["servers"]["balatro"]["url"] == "http://game:8000/mcp"
    assert mcp["servers"]["balatro"]["description"]


def test_convenience_catalog_and_key_never_touch_disk(fake_uat: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BALATRO_BENCH_UAT_PROVIDER", "bench")
    monkeypatch.setenv("BALATRO_BENCH_UAT_MODEL", "group/deepseek-flash")
    monkeypatch.setenv("BALATRO_BENCH_UAT_BASE_URL", "https://gateway.example/v1")
    monkeypatch.setenv("BALATRO_BENCH_UAT_API_KEY", "secret-key")

    transcript = UatClient().run(SERVER_COMMAND, SERVER_ENV, tmp_path, "play")

    assert transcript.error is None
    dump = json.loads(fake_uat.read_text())
    catalog = json.loads(dump["files"]["models.json"])
    bench = catalog["providers"]["bench"]
    assert bench["baseUrl"] == "https://gateway.example/v1"
    entry = next(m for m in bench["models"] if m["id"] == "group/deepseek-flash")
    # Metadata comes from the shipped models.dev / pi.dev catalog, not invented.
    assert entry["reasoning"] is True
    assert entry["thinkingLevelMap"]["max"] == "max"
    assert entry["contextWindow"] == 1000000
    assert "apiKey" not in dump["files"]["models.json"]
    assert dump["key"] == "secret-key"
    assert dump["offline"] == "1"
    assert dump["thinking"] == "max"
    assert "--jsonl" in dump["argv"] and "-x" in dump["argv"]
    assert dump["argv"][dump["argv"].index("--model") + 1] == "group/deepseek-flash"
    assert dump["argv"][dump["argv"].index("--provider") + 1] == "bench"


def test_stdio_server_gets_environment_mapping(fake_uat: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BALATRO_BENCH_UAT_PROVIDER", "bench")
    monkeypatch.setenv("BALATRO_BENCH_UAT_MODEL", "m")

    transcript = UatClient().run(SERVER_COMMAND, SERVER_ENV, tmp_path, "play")

    assert transcript.error is None
    dump = json.loads(fake_uat.read_text())
    mcp = json.loads(dump["files"]["mcp.json"])
    entry = mcp["servers"]["balatro"]
    assert entry["transport"] == "stdio"
    assert entry["command"] == SERVER_COMMAND[0]
    assert entry["args"] == SERVER_COMMAND[1:]
    assert entry["environment"] == {"BALATRO_BENCH_SEED": "BALATRO_BENCH_SEED"}
    assert json.loads(dump["files"]["environment.json"]) == SERVER_ENV


def test_events_collect_text_calls_and_usage(fake_uat: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BALATRO_BENCH_UAT_PROVIDER", "bench")
    monkeypatch.setenv("BALATRO_BENCH_UAT_MODEL", "m")

    transcript = UatClient().run(SERVER_COMMAND, SERVER_ENV, tmp_path, "play")

    assert transcript.error is None
    assert transcript.final_text == "done"
    assert [c["name"] for c in transcript.tool_calls] == ["code_exec", "code_exec"]
    assert [c["ok"] for c in transcript.tool_calls] == [True, False]
    assert transcript.usage["input"] == 13
    assert transcript.usage["output"] == 7
    assert transcript.usage["totalTokens"] == 21
    assert len(transcript.raw_events) == 8
