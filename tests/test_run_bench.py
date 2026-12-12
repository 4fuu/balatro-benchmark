from __future__ import annotations

import json
import shlex
import shutil
import stat
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CLEAN_LOG = ROOT / "tests" / "fixtures" / "pi" / "clean_exit.jsonl"

FAKE_DOCKER = """#!/usr/bin/env bash
set -euo pipefail
cmd="${1:-}"
shift || true
if [ "$cmd" = "compose" ]; then
  while [ $# -gt 0 ] && [ "$1" = "-f" ]; do shift 2; done
  sub="${1:-}"
  shift || true
  case "$sub" in
    build|run|down) exit 0 ;;
    up)
      : > "$FAKE_ENV_DUMP"
      for name in BALATRO_BENCH_PI_MODEL BALATRO_BENCH_PI_PROVIDER \
                  BALATRO_BENCH_PI_THINKING BALATRO_BENCH_PI_API_KEY \
                  BALATRO_BENCH_PI_BASE_URL BALATRO_BENCH_PI_API; do
        value="$(printenv "$name" 2>/dev/null || true)"
        if [ -n "$value" ]; then
          printf '%s=%s\n' "$name" "$value" >> "$FAKE_ENV_DUMP"
        fi
      done
      echo "compose up"
      exit 0
      ;;
    ps)
      case "$*" in
        *agent*) echo "agent-id" ;;
        *) echo "game-id" ;;
      esac
      exit 0
      ;;
    exec)
      "$FAKE_PYTHON" "$FAKE_SERVER_HELPER"
      exit $?
      ;;
    *) exit 0 ;;
  esac
fi
if [ "$cmd" = "logs" ]; then
  cat "$FAKE_AGENT_LOG"
  exit 0
fi
if [ "$cmd" = "inspect" ]; then
  case "$*" in
    *State.Status*) echo "exited" ;;
    *State.ExitCode*) echo "0" ;;
    *) echo "0" ;;
  esac
  exit 0
fi
if [ "$cmd" = "cp" ]; then
  src="$1"
  dest="$2"
  case "$src" in
    *"/run/result/.") cp -a "$FAKE_RESULT_DIR"/. "$dest"/ ;;
    *"/run/agent/.") mkdir -p "$dest"; cp -a "$FAKE_WORKSPACE"/. "$dest"/ ;;
  esac
  exit 0
fi
exit 0
"""

FAKE_SERVER = """\
import json
import os
from pathlib import Path

from balatro_bench.server import BenchServer, Config

root = Path(os.environ["FAKE_RESULT_DIR"])
root.mkdir(parents=True, exist_ok=True)
server = BenchServer(
    Config(
        seed=os.environ["BALATRO_BENCH_SEED"],
        deck=os.environ.get("BALATRO_BENCH_DECK", "b_red"),
        stake=int(os.environ.get("BALATRO_BENCH_STAKE", "1")),
        run_dir=root / "run",
        result_path=root / "server-result.json",
        events_path=root / "events.jsonl",
        run_token=os.environ.get("BALATRO_BENCH_RUN_TOKEN") or None,
        control_token=os.environ.get("BALATRO_BENCH_CONTROL_TOKEN") or None,
    )
)
print(json.dumps(server.finish_agent_exit()))
"""


def _executable(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR)


def _run_bench(
    tmp_path: Path, *, model: str | None, agent_log: Path = CLEAN_LOG
) -> tuple[subprocess.CompletedProcess, dict]:
    repo = tmp_path / "repo"
    repo.mkdir()
    shutil.copy2(ROOT / "run-bench.sh", repo / "run-bench.sh")
    (repo / "docker" / "clients" / "pi").mkdir(parents=True)
    (repo / "docker" / "clients" / "pi" / "Dockerfile").write_text("", encoding="utf-8")
    (repo / "docker" / "clients" / "pi" / "compose.yaml").write_text("", encoding="utf-8")
    (repo / "docker" / "empty-config").mkdir(parents=True)
    python = repo / ".venv" / "bin" / "python"
    python.parent.mkdir(parents=True)
    _executable(
        python,
        f'#!/usr/bin/env bash\nexec {shlex.quote(sys.executable)} "$@"\n',
    )

    config = tmp_path / "config"
    config.mkdir()
    (config / "models.json").write_text(
        json.dumps(
            {
                "providers": {
                    "lab": {
                        "api": "openai-completions",
                        "baseUrl": "https://gateway.example/v1",
                        "apiKey": "$BALATRO_BENCH_PI_API_KEY",
                        "models": [
                            {
                                "id": "temporary-alias-01",
                                "reasoning": True,
                                "thinkingLevelMap": {"high": "high", "max": "max"},
                            }
                        ],
                    }
                }
            }
        ),
        encoding="utf-8",
    )

    fake_bin = tmp_path / "bin"
    _executable(fake_bin / "docker", FAKE_DOCKER)
    _executable(tmp_path / "fake_server.py", FAKE_SERVER)
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    (workspace / "notes.md").write_text("private notes\n", encoding="utf-8")
    env_dump = tmp_path / "compose-env.txt"

    base = {
        "PATH": f"{fake_bin}:/usr/bin:/bin",
        "HOME": str(tmp_path / "home"),
        "PYTHONPATH": str(ROOT / "src"),
        "LC_ALL": "C",
        "CLIENT": "pi",
        "CLIENT_CONFIG": str(config),
        "WIKI": "0",
        "FAKE_ENV_DUMP": str(env_dump),
        "FAKE_AGENT_LOG": str(agent_log),
        "FAKE_RESULT_DIR": str(tmp_path / "result"),
        "FAKE_WORKSPACE": str(workspace),
        "FAKE_PYTHON": str(python),
        "FAKE_SERVER_HELPER": str(tmp_path / "fake_server.py"),
    }
    if model is not None:
        base.update({"MODEL": model, "PROVIDER": "lab", "THINKING": "high"})

    completed = subprocess.run(
        ["bash", "run-bench.sh", "--seed", "ALPHA"],
        cwd=repo,
        env=base,
        capture_output=True,
        text=True,
        check=False,
    )
    assert env_dump.is_file(), completed.stderr
    dump = dict(
        line.split("=", 1)
        for line in env_dump.read_text(encoding="utf-8").splitlines()
        if "=" in line
    )
    return completed, dump


def test_run_bench_forwards_a_private_catalog_alias_exactly(tmp_path: Path) -> None:
    completed, env = _run_bench(tmp_path, model="temporary-alias-01")

    assert completed.returncode == 0, completed.stderr + completed.stdout
    assert env["BALATRO_BENCH_PI_MODEL"] == "temporary-alias-01"
    assert env["BALATRO_BENCH_PI_PROVIDER"] == "lab"
    assert env["BALATRO_BENCH_PI_THINKING"] == "high"
    assert "BALATRO_BENCH_PI_API_KEY" not in env
    assert "BALATRO_BENCH_PI_BASE_URL" not in env
    assert "BALATRO_BENCH_PI_API" not in env

    run_dir = next((tmp_path / "repo" / "runs").iterdir())
    result = json.loads((run_dir / "server-result.json").read_text(encoding="utf-8"))
    transcript = json.loads((run_dir / "transcript.json").read_text(encoding="utf-8"))
    assert result["ended"] == "agent_exit"
    assert result["steps"] == 0
    assert transcript["client"] == "pi"
    assert transcript["error"] is None

    from balatro_bench.publish import publish_results

    out = tmp_path / "published"
    publish_results(
        tmp_path / "repo" / "runs",
        labels=["pi"],
        out=out,
        batch_id="fake-docker",
        source_commit="deadbeef",
    )
    manifest = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["client"] == "pi"
    assert manifest["clients"] == ["pi"]


def test_run_bench_keeps_config_only_model_selection(tmp_path: Path) -> None:
    completed, env = _run_bench(tmp_path, model=None)

    assert completed.returncode == 0, completed.stderr + completed.stdout
    assert "BALATRO_BENCH_PI_MODEL" not in env
    assert "BALATRO_BENCH_PI_PROVIDER" not in env
    assert "BALATRO_BENCH_PI_THINKING" not in env

    run_dir = next((tmp_path / "repo" / "runs").iterdir())
    result = json.loads((run_dir / "server-result.json").read_text(encoding="utf-8"))
    assert result["ended"] == "agent_exit"


def test_run_bench_does_not_print_provider_details(tmp_path: Path) -> None:
    events = [
        json.loads(line)
        for line in (ROOT / "tests" / "fixtures" / "pi" / "provider_error.jsonl")
        .read_text(encoding="utf-8")
        .splitlines()
        if line.strip()
    ]
    for event in events:
        if event.get("type") == "message_end":
            message = event.get("message") or {}
            if message.get("role") == "assistant":
                message["errorMessage"] = (
                    "500: https://private.example/v1 sk-secret-sentinel"
                )
    log = tmp_path / "provider.log"
    log.write_text(
        "".join(json.dumps(event) + "\n" for event in events), encoding="utf-8"
    )

    completed, _ = _run_bench(tmp_path, model=None, agent_log=log)

    visible = completed.stdout + completed.stderr
    assert completed.returncode != 0
    assert "private.example" not in visible
    assert "sk-secret-sentinel" not in visible
    assert "upstream exploded" not in visible
    assert "agent exit was not confirmed" in visible

    run_dir = next((tmp_path / "repo" / "runs").iterdir())
    transcript = json.loads((run_dir / "transcript.json").read_text(encoding="utf-8"))
    assert transcript["client"] == "pi"
    assert "private.example" in transcript["error"]
