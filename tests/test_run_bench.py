from __future__ import annotations

import json
import shlex
import shutil
import stat
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
CLEAN_LOG = ROOT / "tests" / "fixtures" / "pi" / "clean_exit.jsonl"
PROVIDER_ERROR = ROOT / "tests" / "fixtures" / "pi" / "provider_error.jsonl"
RUN_STAMP = "20261212-120000"
RUN_DIR_NAME = f"{RUN_STAMP}Z-pi-ALPHA"
NEXT_RUN_STAMP = "20261212-120001"
NEXT_RUN_DIR_NAME = f"{NEXT_RUN_STAMP}Z-pi-ALPHA"
RECOVERY_SESSION = "01a26974-0000-7000-8000-000000000001"

FAKE_DOCKER = """#!/usr/bin/env bash
set -euo pipefail
dump="${FAKE_DOCKER_DUMP:-/dev/null}"
cmd="${1:-}"
shift || true
if [ "$cmd" = "compose" ]; then
  while [ $# -gt 0 ] && [ "$1" = "-f" ]; do shift 2; done
  sub="${1:-}"
  shift || true
  case "$sub" in
    build|down) exit 0 ;;
    up)
      printf 'up\n' >> "$dump"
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
      printf 'ps %s\n' "$*" >> "$dump"
      case "$*" in
        *agent*) echo "agent-id" ;;
        *) echo "game-id" ;;
      esac
      exit 0
      ;;
    run)
      service=""
      for arg in "$@"; do
        case "$arg" in
          agent|game) service="$arg" ;;
        esac
      done
      printf 'run %s %s\n' "$service" "$*" >> "$dump"
      if [ "$service" = "agent" ]; then
        : "${FAKE_RESUME_COUNT_FILE:?}"
        count=0
        [ -f "$FAKE_RESUME_COUNT_FILE" ] && count="$(cat "$FAKE_RESUME_COUNT_FILE")"
        count=$((count + 1))
        printf '%s\n' "$count" > "$FAKE_RESUME_COUNT_FILE"
        code="$(printf '%s\n' "${FAKE_RESUME_EXITS:-}" | sed -n "${count}p")"
        printf '{"type":"agent_start"}\n'
        exit "${code:-1}"
      fi
      exit 0
      ;;
    exec)
      "$FAKE_PYTHON" "$FAKE_SERVER_HELPER"
      exit $?
      ;;
    *) exit 0 ;;
  esac
fi
if [ "$cmd" = "exec" ]; then
  case "${FAKE_LIVE_RESULT:-absent}" in
    absent) echo absent ;;
    present) echo present ;;
    *) exit 1 ;;
  esac
  exit 0
fi
if [ "$cmd" = "logs" ]; then
  cat "$FAKE_AGENT_LOG"
  exit 0
fi
if [ "$cmd" = "inspect" ]; then
  target="${@: -1}"
  if [ "$target" = "game-id" ]; then
    status="${FAKE_GAME_STATUS:-exited}"
    running="${FAKE_GAME_RUNNING:-false}"
    code="${FAKE_GAME_EXIT:-0}"
  else
    status="${FAKE_AGENT_STATUS:-exited}"
    running="${FAKE_AGENT_RUNNING:-false}"
    code="${FAKE_AGENT_EXIT:-0}"
  fi
  case "$*" in
    *State.Status*) echo "$status" ;;
    *State.Running*) echo "$running" ;;
    *State.ExitCode*) echo "$code" ;;
    *) echo "0" ;;
  esac
  exit 0
fi
if [ "$cmd" = "cp" ]; then
  src="$1"
  dest="$2"
  case "$src" in
    *"/run/result/events.jsonl")
      count=0
      [ -f "$FAKE_EVENTS_COUNT_FILE" ] && count="$(cat "$FAKE_EVENTS_COUNT_FILE")"
      count=$((count + 1))
      printf '%s\n' "$count" > "$FAKE_EVENTS_COUNT_FILE"
      if [ "${FAKE_EVENTS_BAD_AT:-0}" -gt 0 ] && [ "$count" -ge "${FAKE_EVENTS_BAD_AT}" ]; then
        if [ "${FAKE_EVENTS_BAD_KIND:-fail}" = "empty" ]; then
          : > "$dest"
          exit 0
        fi
        exit 1
      fi
      cp "$FAKE_GAME_EVENTS" "$dest"
      ;;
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

# Test double for the host recovery module developed on the other branch. It
# records the exact command protocol and returns fresh UUIDs for the configured
# number of launches, so the shell's 0/1/3 behavior is testable without shipping
# the module in this branch.
FAKE_RECOVERY = """#!/usr/bin/env bash
set -u
run_dir=""
while [ $# -gt 0 ]; do
  case "$1" in
    --run-dir) run_dir="$2"; shift 2 ;;
    *) shift ;;
  esac
done
count=0
[ -f "$FAKE_RECOVERY_COUNT_FILE" ] && count="$(cat "$FAKE_RECOVERY_COUNT_FILE")"
count=$((count + 1))
printf '%s\\n' "$count" > "$FAKE_RECOVERY_COUNT_FILE"
exits="$(find "$run_dir" -maxdepth 1 -name '*.exit' -printf '%f\\n' 2>/dev/null | sort | tr '\\n' ',' | sed 's/,$//')"
events=no
[ -f "$run_dir/events.jsonl" ] && events=yes
result=no
[ -f "$run_dir/server-result.json" ] && result=yes
printf 'call=%s run_dir=%s token=%s events=%s result=%s exits=%s\\n' \\
  "$count" "$run_dir" "${BALATRO_BENCH_RUN_TOKEN:+set}" "$events" "$result" "$exits" \\
  >> "$FAKE_RECOVERY_DUMP"
if [ "${FAKE_RECOVERY_BAD:-0}" = "1" ]; then
  echo "not-a-uuid"
  exit 0
fi
if [ "$count" -le "${FAKE_RECOVERY_CALLS:-0}" ]; then
  printf '%s\\n' "${FAKE_RECOVERY_SESSION:?}"
  exit 0
fi
echo "no safe recovery" >&2
exit 1
"""


def _executable(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR)


def _run_bench(
    tmp_path: Path,
    *,
    model: str | None,
    agent_log: Path = CLEAN_LOG,
    history: bool = False,
    resume_exits: tuple[int, ...] = (),
    recovery_calls: int = 0,
    recovery_bad: bool = False,
    precreate_run: bool = False,
    events_bad_at: int = 0,
    events_bad_kind: str = "fail",
    live_result: str = "absent",
) -> tuple[subprocess.CompletedProcess, dict]:
    repo = tmp_path / "repo"
    repo.mkdir()
    shutil.copy2(ROOT / "run-bench.sh", repo / "run-bench.sh")
    (repo / "docker" / "clients" / "pi").mkdir(parents=True)
    (repo / "docker" / "clients" / "pi" / "Dockerfile").write_text("", encoding="utf-8")
    (repo / "docker" / "clients" / "pi" / "compose.yaml").write_text("", encoding="utf-8")
    (repo / "docker" / "empty-config").mkdir(parents=True)
    if precreate_run:
        old_run = repo / "runs" / RUN_DIR_NAME
        old_run.mkdir(parents=True)
        (old_run / "server-result.json").write_text("old result\n", encoding="utf-8")
        (old_run / "events.jsonl").write_text('{"old":true}\n', encoding="utf-8")
        (old_run / "agent.log.exit").write_text("23\n", encoding="utf-8")
    recovery = tmp_path / "fake_recovery"
    _executable(recovery, FAKE_RECOVERY)
    python = repo / ".venv" / "bin" / "python"
    python.parent.mkdir(parents=True)
    _executable(
        python,
        "\n".join(
            [
                "#!/usr/bin/env bash",
                'if [ "${1:-}" = "-m" ] && [ "${2:-}" = "balatro_bench.pi_recovery" ]; then',
                "  shift 2",
                f'  exec {shlex.quote(str(recovery))} "$@"',
                "fi",
                f'exec {shlex.quote(sys.executable)} "$@"',
                "",
            ]
        ),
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
    _executable(
        fake_bin / "date",
        """#!/usr/bin/env bash
set -eu
count_file="${FAKE_DATE_COUNT_FILE:-/dev/null}"
count=0
[ -f "$count_file" ] && count="$(cat "$count_file")"
count=$((count + 1))
printf '%s\\n' "$count" > "$count_file"
if [ "$count" -gt 1 ] && [ -n "${FAKE_DATE_NEXT:-}" ]; then
  printf '%s\\n' "$FAKE_DATE_NEXT"
else
  printf '%s\\n' "${FAKE_DATE:?}"
fi
""",
    )
    _executable(tmp_path / "fake_server.py", FAKE_SERVER)
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    (workspace / "notes.md").write_text("private notes\n", encoding="utf-8")
    env_dump = tmp_path / "compose-env.txt"
    game_events = tmp_path / "game-events.jsonl"
    game_events.write_text('{"type":"state"}\n', encoding="utf-8")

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
        "FAKE_DOCKER_DUMP": str(tmp_path / "docker.log"),
        "FAKE_GAME_EVENTS": str(game_events),
        "FAKE_GAME_RUNNING": "true" if history else "false",
        "FAKE_RESUME_EXITS": "\n".join(str(code) for code in resume_exits),
        "FAKE_RESUME_COUNT_FILE": str(tmp_path / "resume-count"),
        "FAKE_RECOVERY_COUNT_FILE": str(tmp_path / "recovery-count"),
        "FAKE_RECOVERY_DUMP": str(tmp_path / "recovery.log"),
        "FAKE_RECOVERY_CALLS": str(recovery_calls),
        "FAKE_RECOVERY_BAD": "1" if recovery_bad else "0",
        "FAKE_RECOVERY_SESSION": RECOVERY_SESSION,
        "FAKE_LIVE_RESULT": live_result,
        "FAKE_DATE": RUN_STAMP,
        "FAKE_DATE_NEXT": NEXT_RUN_STAMP,
        "FAKE_DATE_COUNT_FILE": str(tmp_path / "date-count"),
        "FAKE_EVENTS_COUNT_FILE": str(tmp_path / "events-count"),
        "FAKE_EVENTS_BAD_AT": str(events_bad_at),
        "FAKE_EVENTS_BAD_KIND": events_bad_kind,
    }
    if history:
        base["HISTORY"] = "1"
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


def _recovery_records(path: Path) -> list[dict[str, str]]:
    return [
        dict(part.split("=", 1) for part in line.split())
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def _docker_lines(tmp_path: Path) -> list[str]:
    return (tmp_path / "docker.log").read_text(encoding="utf-8").splitlines()


def test_run_bench_keeps_an_existing_same_second_archive(tmp_path: Path) -> None:
    completed, _ = _run_bench(tmp_path, model=None, precreate_run=True)

    assert completed.returncode == 0, completed.stderr + completed.stdout
    runs = tmp_path / "repo" / "runs"
    old = runs / RUN_DIR_NAME
    assert (old / "server-result.json").read_text(encoding="utf-8") == "old result\n"
    assert (old / "events.jsonl").read_text(encoding="utf-8") == '{"old":true}\n'
    assert (old / "agent.log.exit").read_text(encoding="utf-8") == "23\n"
    assert sorted(path.name for path in runs.iterdir()) == [
        RUN_DIR_NAME,
        NEXT_RUN_DIR_NAME,
    ]
    # The new run keeps the standard <timestamp>Z-<label>-<seed> shape the panel
    # matches exactly; there is no numeric suffix.
    assert NEXT_RUN_DIR_NAME.endswith("-ALPHA")


def test_run_bench_does_not_resume_without_history(tmp_path: Path) -> None:
    completed, _ = _run_bench(tmp_path, model=None)

    assert completed.returncode == 0, completed.stderr + completed.stdout
    run_dir = next((tmp_path / "repo" / "runs").iterdir())
    assert (run_dir / "agent.log.exit").read_text(encoding="utf-8").strip() == "0"
    assert not list(run_dir.glob("agent.resume-*.log"))
    assert not (tmp_path / "recovery.log").exists()
    assert not [line for line in _docker_lines(tmp_path) if line.startswith("run agent ")]


def test_pi_history_stops_when_the_host_finds_no_recovery(tmp_path: Path) -> None:
    completed, _ = _run_bench(tmp_path, model=None, history=True, recovery_calls=0)

    assert completed.returncode == 0, completed.stderr + completed.stdout
    run_dir = next((tmp_path / "repo" / "runs").iterdir())
    assert (run_dir / "agent.log.exit").read_text(encoding="utf-8").strip() == "0"
    assert not list(run_dir.glob("agent.resume-*.log"))

    records = _recovery_records(tmp_path / "recovery.log")
    assert len(records) == 1
    assert records[0]["token"] == "set"
    assert records[0]["events"] == "yes"
    assert records[0]["result"] == "no"
    assert records[0]["exits"] == "agent.log.exit"
    assert not [line for line in _docker_lines(tmp_path) if line.startswith("run agent ")]


def test_pi_history_refuses_a_non_uuid_recovery_result(tmp_path: Path) -> None:
    completed, _ = _run_bench(
        tmp_path,
        model=None,
        history=True,
        recovery_calls=1,
        recovery_bad=True,
    )

    assert completed.returncode == 0, completed.stderr + completed.stdout
    assert "no exact session id" in completed.stderr
    run_dir = next((tmp_path / "repo" / "runs").iterdir())
    assert not list(run_dir.glob("agent.resume-*.log"))
    assert not [line for line in _docker_lines(tmp_path) if line.startswith("run agent ")]


def test_pi_history_restarts_once_with_the_same_session(tmp_path: Path) -> None:
    completed, _ = _run_bench(
        tmp_path,
        model=None,
        agent_log=PROVIDER_ERROR,
        history=True,
        resume_exits=(1,),
        recovery_calls=1,
    )

    assert completed.returncode != 0
    run_dir = next((tmp_path / "repo" / "runs").iterdir())
    # A provider error may leave pi with exit code 0; the log still drives the
    # recovery decision.
    assert (run_dir / "agent.log.exit").read_text(encoding="utf-8").strip() == "0"
    assert (run_dir / "agent.resume-1.log.exit").read_text(encoding="utf-8").strip() == "1"
    assert not (run_dir / "agent.resume-2.log").exists()

    agent_runs = [
        line for line in _docker_lines(tmp_path) if line.startswith("run agent ")
    ]
    assert len(agent_runs) == 1
    assert "--no-deps" in agent_runs[0]
    assert " -T " in f" {agent_runs[0]} "
    assert "--rm" in agent_runs[0]
    assert f"BALATRO_BENCH_PI_RESUME_SESSION={RECOVERY_SESSION}" in agent_runs[0]
    assert " game " not in f" {agent_runs[0]} "

    records = _recovery_records(tmp_path / "recovery.log")
    assert len(records) == 2
    assert all(record["token"] == "set" for record in records)
    assert all(record["events"] == "yes" for record in records)
    assert all(record["result"] == "no" for record in records)
    assert records[0]["exits"] == "agent.log.exit"
    assert records[1]["exits"] == "agent.log.exit,agent.resume-1.log.exit"


@pytest.mark.parametrize(
    ("kind", "warning"),
    [
        ("fail", "could not read the live event stream"),
        ("empty", "the live event stream is empty"),
    ],
)
def test_pi_history_stops_when_live_events_are_not_fresh(
    tmp_path: Path, kind: str, warning: str
) -> None:
    completed, _ = _run_bench(
        tmp_path,
        model=None,
        agent_log=PROVIDER_ERROR,
        history=True,
        resume_exits=(1,),
        recovery_calls=2,
        events_bad_at=2,
        events_bad_kind=kind,
    )

    assert completed.returncode != 0
    assert warning in completed.stderr
    run_dir = next((tmp_path / "repo" / "runs").iterdir())
    assert (run_dir / "agent.log.exit").read_text(encoding="utf-8").strip() == "0"
    assert (run_dir / "agent.resume-1.log.exit").read_text(encoding="utf-8").strip() == "1"
    assert not (run_dir / "agent.resume-2.log").exists()
    # The stale snapshot is removed before the failed copy, and the module is
    # not consulted again.
    assert not (run_dir / "events.jsonl").exists()
    records = _recovery_records(tmp_path / "recovery.log")
    assert len(records) == 1
    assert records[0]["events"] == "yes"
    agent_runs = [
        line for line in _docker_lines(tmp_path) if line.startswith("run agent ")
    ]
    assert len(agent_runs) == 1


@pytest.mark.parametrize(
    ("live_result", "warning"),
    [
        ("present", "the game already wrote its result"),
        ("fail", "could not check the live game result"),
    ],
)
def test_pi_history_stops_when_the_live_result_is_not_absent(
    tmp_path: Path, live_result: str, warning: str
) -> None:
    completed, _ = _run_bench(
        tmp_path,
        model=None,
        agent_log=PROVIDER_ERROR,
        history=True,
        recovery_calls=1,
        live_result=live_result,
    )

    assert completed.returncode != 0
    assert warning in completed.stderr
    run_dir = next((tmp_path / "repo" / "runs").iterdir())
    assert (run_dir / "agent.log.exit").read_text(encoding="utf-8").strip() == "0"
    assert not (tmp_path / "recovery.log").exists()
    assert not [line for line in _docker_lines(tmp_path) if line.startswith("run agent ")]


def test_pi_history_restarts_at_most_three_times(tmp_path: Path) -> None:
    completed, _ = _run_bench(
        tmp_path,
        model=None,
        agent_log=PROVIDER_ERROR,
        history=True,
        resume_exits=(1, 1, 1),
        recovery_calls=3,
    )

    assert completed.returncode != 0
    run_dir = next((tmp_path / "repo" / "runs").iterdir())
    assert (run_dir / "agent.log.exit").read_text(encoding="utf-8").strip() == "0"
    for attempt in range(1, 4):
        assert (
            run_dir / f"agent.resume-{attempt}.log.exit"
        ).read_text(encoding="utf-8").strip() == "1"
    assert not (run_dir / "agent.resume-4.log").exists()

    docker_lines = _docker_lines(tmp_path)
    assert docker_lines.count("up") == 1
    up_index = docker_lines.index("up")
    assert not [
        line for line in docker_lines[up_index + 1 :] if line.startswith("run game ")
    ]

    agent_runs = [line for line in docker_lines if line.startswith("run agent ")]
    assert len(agent_runs) == 3
    # Every restart continues the one session certified for this run.
    for line in agent_runs:
        assert f"BALATRO_BENCH_PI_RESUME_SESSION={RECOVERY_SESSION}" in line
        assert "--no-deps" in line
        assert " -T " in f" {line} "
    assert " game " not in f" {agent_runs[0]} "

    records = _recovery_records(tmp_path / "recovery.log")
    assert len(records) == 3
    assert records[2]["exits"] == (
        "agent.log.exit,agent.resume-1.log.exit,agent.resume-2.log.exit"
    )
    assert (run_dir / "pi-recovery.err").read_text(encoding="utf-8") == ""
