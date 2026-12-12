from __future__ import annotations

import json
import shutil
import stat
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
ENTRYPOINT = ROOT / "docker" / "clients" / "pi" / "entrypoint.sh"

MODELS = {
    "providers": {
        "lab": {
            "api": "openai-completions",
            "baseUrl": "https://gateway.example/v1",
            "apiKey": "$BALATRO_BENCH_PI_API_KEY",
            "models": [
                {
                    "id": "temporary-alias-01",
                    "name": "Temporary Alias 01",
                    "api": "openai-completions",
                    "reasoning": True,
                    "thinkingLevelMap": {"low": "low", "high": "high", "max": "max"},
                    "input": ["text"],
                    "cost": {"input": 0, "output": 0, "cacheRead": 0, "cacheWrite": 0},
                    "contextWindow": 128000,
                    "maxTokens": 16384,
                }
            ],
        }
    }
}


def _executable(path: Path, text: str) -> None:
    path.write_text(text, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR)


@pytest.fixture()
def fake_bin(tmp_path: Path) -> Path:
    directory = tmp_path / "bin"
    directory.mkdir()
    _executable(
        directory / "pi",
        "#!/usr/bin/env bash\nprintf '%s\\n' \"$@\" > \"$PI_DUMP\"\n",
    )
    # The entrypoint merges JSON with node in the pi image. Link the host's
    # node so the test exercises the real merge.
    node = shutil.which("node")
    if node is None:
        pytest.skip("node is required by the pi entrypoint")
    (directory / "node").symlink_to(node)
    return directory


def _invoke_entrypoint(
    tmp_path: Path,
    fake_bin: Path,
    *,
    model: str | None,
    provider: str | None = None,
    thinking: str | None = None,
    settings: dict | None = None,
    resume_session: str | None = None,
) -> subprocess.CompletedProcess:
    config = tmp_path / "config"
    config.mkdir()
    models_text = json.dumps(MODELS, indent=2) + "\n"
    (config / "models.json").write_text(models_text, encoding="utf-8")
    if settings is not None:
        (config / "settings.json").write_text(json.dumps(settings), encoding="utf-8")
    run_dir = tmp_path / "run"
    run_dir.mkdir(exist_ok=True)
    dump = tmp_path / "argv.txt"
    env = {
        "PATH": f"{fake_bin}:/usr/bin:/bin",
        "HOME": str(tmp_path),
        "BALATRO_BENCH_SERVER_URL": "http://game:8000/mcp",
        "BALATRO_BENCH_RUN_DIR": str(run_dir),
        "BALATRO_BENCH_PI_AGENT_DIR": str(tmp_path / "agent"),
        "BALATRO_BENCH_CLIENT_CONFIG": str(config),
        "PI_DUMP": str(dump),
    }
    if model is not None:
        env["BALATRO_BENCH_PI_MODEL"] = model
    if provider is not None:
        env["BALATRO_BENCH_PI_PROVIDER"] = provider
    if thinking is not None:
        env["BALATRO_BENCH_PI_THINKING"] = thinking
    if resume_session is not None:
        env["BALATRO_BENCH_PI_RESUME_SESSION"] = resume_session

    return subprocess.run(
        ["bash", str(ENTRYPOINT)],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


def _run_entrypoint(
    tmp_path: Path,
    fake_bin: Path,
    *,
    model: str | None,
    provider: str | None = None,
    thinking: str | None = None,
    settings: dict | None = None,
    resume_session: str | None = None,
) -> tuple[list[str], str, dict]:
    completed = _invoke_entrypoint(
        tmp_path,
        fake_bin,
        model=model,
        provider=provider,
        thinking=thinking,
        settings=settings,
        resume_session=resume_session,
    )
    assert completed.returncode == 0, completed.stderr
    args = (tmp_path / "argv.txt").read_text(encoding="utf-8").splitlines()
    copied = (tmp_path / "agent" / "models.json").read_text(encoding="utf-8")
    assert copied == json.dumps(MODELS, indent=2) + "\n"
    merged = json.loads((tmp_path / "agent" / "settings.json").read_text(encoding="utf-8"))
    return args, copied, merged


def _write_session(
    tmp_path: Path,
    session_id: str,
    *,
    cwd: Path | None = None,
    complete: bool = True,
    stamp: str = "20261212T100000",
) -> Path:
    run_dir = cwd or (tmp_path / "run")
    run_dir.mkdir(exist_ok=True)
    encoded = f"--{str(run_dir).lstrip('/').replace('/', '-').replace(':', '-')}--"
    directory = tmp_path / "agent" / "sessions" / encoded
    directory.mkdir(parents=True, exist_ok=True)
    lines = [
        {
            "type": "session",
            "version": 3,
            "id": session_id,
            "timestamp": "2026-12-12T10:00:00.000Z",
            "cwd": str(run_dir),
        },
        {
            "type": "message",
            "id": "entry-1",
            "parentId": None,
            "timestamp": "2026-12-12T10:00:01.000Z",
            "message": {"role": "user", "content": [{"type": "text", "text": "play"}]},
        },
    ]
    text = "".join(json.dumps(line) + "\n" for line in lines)
    if not complete:
        text += '{"type":'
    path = directory / f"{stamp}_{session_id}.jsonl"
    path.write_text(text, encoding="utf-8")
    return path


def test_entrypoint_forwards_a_private_catalog_alias_exactly(
    tmp_path: Path, fake_bin: Path
) -> None:
    args, _, _ = _run_entrypoint(
        tmp_path,
        fake_bin,
        model="temporary-alias-01",
        provider="lab",
        thinking="high",
    )

    assert args[args.index("--provider") + 1] == "lab"
    assert args[args.index("--model") + 1] == "temporary-alias-01"
    assert args[args.index("--thinking") + 1] == "high"


def test_entrypoint_keeps_config_only_model_selection(
    tmp_path: Path, fake_bin: Path
) -> None:
    args, copied, merged = _run_entrypoint(tmp_path, fake_bin, model=None)

    assert "--provider" not in args
    assert "--model" not in args
    assert args[args.index("--thinking") + 1] == "max"
    catalog = json.loads(copied)
    model = catalog["providers"]["lab"]["models"][0]
    assert model["id"] == "temporary-alias-01"
    assert model["reasoning"] is True
    assert model["thinkingLevelMap"]["high"] == "high"
    # Without caller settings the entrypoint creates the retry budget.
    assert merged == {"retry": {"enabled": True, "maxRetries": 30}}


def test_entrypoint_merges_retry_budget_into_caller_settings(
    tmp_path: Path, fake_bin: Path
) -> None:
    original = {
        "theme": "dark",
        "notifications": {"enabled": False},
        "retry": {
            "baseDelayMs": 500,
            "provider": {"maxRetries": 0},
        },
    }
    _, _, merged = _run_entrypoint(
        tmp_path, fake_bin, model="temporary-alias-01", settings=original
    )

    assert merged["theme"] == "dark"
    assert merged["notifications"] == {"enabled": False}
    assert merged["retry"] == {
        "enabled": True,
        "maxRetries": 30,
        "baseDelayMs": 500,
        "provider": {"maxRetries": 0},
    }
    # The caller's directory is never written to.
    assert json.loads((tmp_path / "config" / "settings.json").read_text()) == original


SESSION_ID = "01a26974-0000-7000-8000-000000000001"
OTHER_SESSION_ID = "01a26974-0000-7000-8000-000000000002"


def test_entrypoint_resumes_the_exact_session_with_a_continue_prompt(
    tmp_path: Path, fake_bin: Path
) -> None:
    target = _write_session(tmp_path, SESSION_ID, stamp="20261212T100000")
    _write_session(tmp_path, OTHER_SESSION_ID, stamp="20261212T120000")

    args, _, merged = _run_entrypoint(
        tmp_path,
        fake_bin,
        model="temporary-alias-01",
        provider="lab",
        thinking="high",
        resume_session=SESSION_ID,
    )

    assert args[args.index("--session") + 1] == SESSION_ID
    assert "--continue" not in args
    assert args[-1] == (
        "Continue this same game. Read the current table state with the table "
        "tools before acting, then resume the night. Do not repeat your last action."
    )
    assert "Read AGENTS.md" not in args[-1]
    # The retry budget still applies to the resumed process.
    assert merged == {"retry": {"enabled": True, "maxRetries": 30}}
    assert target.is_file()


def test_entrypoint_refuses_a_missing_session_instead_of_using_another(
    tmp_path: Path, fake_bin: Path
) -> None:
    _write_session(tmp_path, OTHER_SESSION_ID)

    completed = _invoke_entrypoint(
        tmp_path, fake_bin, model="temporary-alias-01", resume_session=SESSION_ID
    )

    assert completed.returncode != 0
    assert "cannot resume pi" in completed.stderr
    assert not (tmp_path / "argv.txt").exists()


def test_entrypoint_refuses_an_incomplete_session_file(
    tmp_path: Path, fake_bin: Path
) -> None:
    _write_session(tmp_path, SESSION_ID, complete=False)

    completed = _invoke_entrypoint(
        tmp_path, fake_bin, model="temporary-alias-01", resume_session=SESSION_ID
    )

    assert completed.returncode != 0
    assert "incomplete" in completed.stderr
    assert not (tmp_path / "argv.txt").exists()
