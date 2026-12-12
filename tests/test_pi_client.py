from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest

from balatro_bench.pi_client import PiClient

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
