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


def _run_entrypoint(
    tmp_path: Path,
    fake_bin: Path,
    *,
    model: str | None,
    provider: str | None = None,
    thinking: str | None = None,
    settings: dict | None = None,
) -> tuple[list[str], str, dict]:
    config = tmp_path / "config"
    config.mkdir()
    models_text = json.dumps(MODELS, indent=2) + "\n"
    (config / "models.json").write_text(models_text, encoding="utf-8")
    if settings is not None:
        (config / "settings.json").write_text(json.dumps(settings), encoding="utf-8")
    run_dir = tmp_path / "run"
    run_dir.mkdir()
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

    completed = subprocess.run(
        ["bash", str(ENTRYPOINT)],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr
    args = dump.read_text(encoding="utf-8").splitlines()
    copied = (tmp_path / "agent" / "models.json").read_text(encoding="utf-8")
    assert copied == models_text
    merged = json.loads((tmp_path / "agent" / "settings.json").read_text(encoding="utf-8"))
    return args, copied, merged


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
