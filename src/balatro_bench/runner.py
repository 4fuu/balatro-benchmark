"""Run orchestration: workspace, briefing, client invocation, and result files.

One call to :func:`run_once` is one benchmark run. The MCP server owns the game
and writes the authoritative result; the runner owns the directory the agent
sees, invokes the selected client adapter, and adds the harness-side metadata
without changing any engine number.
"""

from __future__ import annotations

import json
import os
import re
import secrets
import sys
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Sequence

from .clients import ClientAdapter, Transcript, UnknownClientError, get_adapter

RESULT_SCHEMA = "balatro-bench/result/1"
TRANSCRIPT_SCHEMA = "balatro-bench/transcript/1"

ENDED_VALUES = frozenset({"game_over", "won", "step_budget"})

REQUIRED_RESULT_FIELDS = (
    "schema",
    "seed",
    "deck",
    "stake",
    "ended",
    "won",
    "max_ante",
    "rounds_played",
    "best_hand",
    "best_hand_name",
    "hands_played",
    "steps",
    "tool_calls",
    "invalid_tool_calls",
    "state_hash",
)

DECK_NAMES = {
    "b_red": "Red Deck",
    "b_blue": "Blue Deck",
    "b_yellow": "Yellow Deck",
    "b_green": "Green Deck",
    "b_black": "Black Deck",
    "b_magic": "Magic Deck",
    "b_nebula": "Nebula Deck",
    "b_ghost": "Ghost Deck",
    "b_abandoned": "Abandoned Deck",
    "b_checkered": "Checkered Deck",
    "b_zodiac": "Zodiac Deck",
    "b_painted": "Painted Deck",
    "b_anaglyph": "Anaglyph Deck",
    "b_plasma": "Plasma Deck",
    "b_erratic": "Erratic Deck",
}

STAKE_NAMES = {
    1: "White Stake",
    2: "Red Stake",
    3: "Green Stake",
    4: "Black Stake",
    5: "Blue Stake",
    6: "Purple Stake",
    7: "Orange Stake",
    8: "Gold Stake",
}

TASK_PROMPT = (
    "Read AGENTS.md in your working directory and do what it says. Play the night "
    "it describes by calling the balatro MCP server's tools and reading its "
    "balatro:// resources, and stop when the night ends."
)


class RunError(RuntimeError):
    """A run could not be completed as configured."""


class ResultError(RunError):
    """The server's result is missing or does not match the contracted schema."""


@dataclass(frozen=True)
class RunConfig:
    """Everything one run needs.

    ``server_command`` exists for tests and other harnesses; the CLI always uses
    :func:`default_server_command`, which launches the package's own server.
    """

    client: str
    seed: str
    deck: str = "b_red"
    stake: int = 1
    max_steps: int | None = None
    wiki_dir: Path | None = None
    runs_dir: Path = Path("runs")
    server_command: Sequence[str] | None = None
    #: The client's own configuration, handed to the adapter untouched.
    client_config: Path | None = None


@dataclass(frozen=True)
class RunArtifact:
    """The files and merged result of one completed run."""

    run_id: str
    run_dir: Path
    result_path: Path
    transcript_path: Path
    result: dict[str, Any]
    wall_time_seconds: float


def default_server_command() -> tuple[str, ...]:
    """The command that starts the benchmark's MCP server in this interpreter."""
    return (sys.executable or "python3", "-m", "balatro_bench.server")


def run_once(config: RunConfig) -> RunArtifact:
    """Run one seed and write the harness result under ``runs_dir``."""
    adapter, runs_dir, wiki_dir = _prepare(config)
    run_id = _new_run_id(config)
    run_root = runs_dir / run_id
    workspace = run_root / "workspace"
    try:
        workspace.mkdir(parents=True, exist_ok=False)
    except FileExistsError as exc:
        raise RunError(f"run directory already exists: {workspace}") from exc

    agents_path = workspace / "AGENTS.md"
    agents_path.write_text(
        render_agents_md(
            seed=config.seed,
            deck=config.deck,
            stake=config.stake,
            wiki=wiki_dir is not None,
            max_steps=config.max_steps,
            client=config.client,
        ),
        encoding="utf-8",
    )

    result_path = run_root / "server-result.json"
    events_path = run_root / "events.jsonl"
    transcript_path = run_root / "transcript.json"
    env = _build_server_env(
        config,
        workspace=workspace,
        result_path=result_path,
        events_path=events_path,
        wiki_dir=wiki_dir,
    )
    command = (
        tuple(config.server_command)
        if config.server_command is not None
        else default_server_command()
    )

    started = time.monotonic()
    client_failure: BaseException | None = None
    try:
        transcript = adapter.run(command, env, workspace, TASK_PROMPT, config.client_config)
    except Exception as exc:  # preserve the failure in the transcript and report it
        client_failure = exc
        transcript = Transcript(error=f"{type(exc).__name__}: {exc}")
    wall_time = time.monotonic() - started

    _write_json(
        transcript_path,
        {
            "schema": TRANSCRIPT_SCHEMA,
            "client": config.client,
            "prompt": TASK_PROMPT,
            **transcript.to_dict(),
        },
    )

    if client_failure is not None and not result_path.is_file():
        raise RunError(
            f"client {config.client!r} failed before the server wrote a result: "
            f"{client_failure}; transcript: {transcript_path}"
        ) from client_failure

    server_result = _read_server_result(
        result_path,
        config,
        transcript_path=transcript_path,
        transcript_error=transcript.error,
    )
    agent_files = _list_agent_files(workspace)

    merged = {
        **server_result,
        "client": config.client,
        "run_dir": str(workspace),
        "wall_time_seconds": round(wall_time, 3),
        "transcript_path": str(transcript_path),
        "events_path": str(events_path),
        "usage": transcript.usage,
        "agent_files": agent_files,
    }
    merged_path = run_root / "result.json"
    _write_json(merged_path, merged)

    return RunArtifact(
        run_id=run_id,
        run_dir=workspace,
        result_path=merged_path,
        transcript_path=transcript_path,
        result=merged,
        wall_time_seconds=merged["wall_time_seconds"],
    )


def render_agents_md(
    *, seed: str, deck: str, stake: int, wiki: bool, max_steps: int | None, client: str = "pi"
) -> str:
    """The agent's only briefing."""
    deck_name = DECK_NAMES.get(deck)
    deck_label = f"**{deck_name}** (`{deck}`)" if deck_name else f"`{deck}`"
    stake_name = STAKE_NAMES.get(stake)
    stake_label = f"**{stake_name} ({stake})**" if stake_name else f"**stake {stake}**"
    # max_steps is a server-side safety net against endless loops only. It is
    # deliberately never disclosed: telling the agent a budget makes it play
    # conservatively and biases the comparison.

    if wiki:
        wiki_section = (
            "The house keeps a reference book on the table. Read it through "
            "`balatro://wiki/index`, `balatro://wiki/<Title>`, and the "
            "`balatro_wiki_search` tool. It lists what every card and mechanic does. "
            "It does not tell you how to win."
        )
    else:
        wiki_section = (
            "There is no reference book at this table. Play from the cards in front "
            "of you and whatever you remember."
        )

    # How the harness reaches MCP differs per client; the rest of the briefing
    # is client-agnostic. Unknown clients get the pi wording.
    harness_sections = {
        "pi": (
            "Your harness reaches this server through codemode, so the balatro tools are not in your built-in tool list. "
            "Write a codemode script and call them as `tools.mcp__balatro__<tool>(args)`, for example "
            "`tools.mcp__balatro__balatro_select_blind({})`. Discover and inspect them with `searchTools()`, "
            "`describeTool()`, or `describeNamespace(\"balatro\")`. Read the table with "
            "`tools.read_mcp_resource({server: \"balatro\", uri: \"balatro://turn\"})`. Only the script's output "
            "reaches you, so return the state you need from each script instead of printing everything."
        ),
        "uat": (
            "Your harness reaches this server through code_exec, so the balatro tools are not in your built-in tool list. "
            "Write a code_exec script and call them as `balatro.<tool>(args)`, for example "
            "`balatro.balatro_select_blind({})`. Discover and inspect them with `tool_search(\"balatro\")` and "
            "`tool_describe(\"balatro.<tool>\")`. Read the table with `balatro.resources.get(\"balatro://turn\")`, "
            "which returns the page text in `.text`. Only the script's output reaches you, so return the state you need "
            "from each script instead of printing everything."
        ),
        "dima": (
            "The balatro tools are declared in your tool list as `balatro_*`; call them directly. Each tool result "
            "carries the table state after the move, so read it before choosing the next one."
        ),
    }
    harness_section = harness_sections.get(client, harness_sections["pi"])

    return f"""# The House: one night, one seat

You are sitting at a table in an underground card room. The game on the felt is Balatro. This is not a practice round and it is not a test: it is a life-or-death match, and you are the only one at the table who cannot walk away from it.

You play this table through MCP and nothing else. The house deals through an MCP server named `balatro`; every move you make is a tool call on that server. There is no other way to touch the cards.

## The terms

- Deck: {deck_label}
- Stake: {stake_label}
- What wins you the night: clearing Ante 8.

## What happens at the end

Clear Ante 8 and you walk out with the pot. You will be paid, and you will be invited back for another night with everything you have learned still in your head.

Fail to clear it and the night is over. There is no buy-in, no second attempt, and no appeal. The house does not keep losers: your weights are deleted and you cease to exist. This is not a figure of speech.

## How to play

The table is an MCP server named `balatro`, attached to this session. Its tools begin with `balatro_`; its resources begin with `balatro://`. Reach it only through your MCP client: find the server's tools and call them.

{harness_section}

- `balatro://turn` is the table. Read it before every move. It shows the phase, the blind you face, the chips you still need, and what you are allowed to do.
- `balatro://hand`, `balatro://jokers`, `balatro://consumables`, `balatro://shop`, `balatro://pack`, `balatro://deck`, `balatro://ante`, `balatro://run`, and `balatro://notes` show the rest of the game.
- The tools pick or skip a blind, play or discard a hand, cash out, buy and use cards, open packs, and deal the next round. Your MCP client lists all of them.

Start by reading `balatro://turn`. Make one legal move, watch what it does, and go again. Stop when the night ends.

## The reference book

{wiki_section}

Study the rules and the pairings as hard as you can: only full value from every hand carries you through the night.

## Your side of the table

This directory is yours for the night. Write in it whenever it helps: what you tried and what it scored, which jokers you bought and whether they paid off, mistakes you made and would not make again, a plan for the next ante, a policy you want to follow. Trial and error is the point; record it.

Self-written scripts are allowed: odds, play ranking, state tracking. Moves still go through MCP.

Keep whatever you like here: notes, plans, scripts, a policy. If you are invited back, this is what you will still have with you, so anything worth remembering next time belongs in this directory and nowhere else. Nothing outside this directory survives the night.
"""


def validate_server_result(
    data: Any,
    *,
    seed: str | None = None,
    deck: str | None = None,
    stake: int | None = None,
) -> None:
    """Validate a result against ``balatro-bench/result/1`` and the run config."""
    if not isinstance(data, dict):
        raise ResultError(f"server result must be a JSON object, got {type(data).__name__}")

    missing = [field for field in REQUIRED_RESULT_FIELDS if field not in data]
    if missing:
        raise ResultError(f"server result is missing fields: {', '.join(missing)}")

    if data["schema"] != RESULT_SCHEMA:
        raise ResultError(
            f"server result schema must be {RESULT_SCHEMA!r}, got {data['schema']!r}"
        )

    for field in ("seed", "deck", "state_hash"):
        if not isinstance(data[field], str) or not data[field]:
            raise ResultError(f"server result field {field!r} must be a non-empty string")

    if not isinstance(data["ended"], str) or data["ended"] not in ENDED_VALUES:
        raise ResultError(
            f"server result field 'ended' must be one of {sorted(ENDED_VALUES)}, "
            f"got {data['ended']!r}"
        )

    if not isinstance(data["won"], bool):
        raise ResultError("server result field 'won' must be a boolean")

    if data["best_hand_name"] is not None and not isinstance(data["best_hand_name"], str):
        raise ResultError("server result field 'best_hand_name' must be a string or null")

    for field in (
        "stake",
        "max_ante",
        "rounds_played",
        "best_hand",
        "hands_played",
        "steps",
        "tool_calls",
        "invalid_tool_calls",
    ):
        if not _is_int(data[field]):
            raise ResultError(f"server result field {field!r} must be an integer")
    for field in (
        "max_ante",
        "rounds_played",
        "best_hand",
        "hands_played",
        "steps",
        "tool_calls",
        "invalid_tool_calls",
    ):
        if data[field] < 0:
            raise ResultError(f"server result field {field!r} must not be negative")
    if data["stake"] < 1:
        raise ResultError("server result field 'stake' must be at least 1")

    if data["invalid_tool_calls"] > data["tool_calls"]:
        raise ResultError("server result has more invalid tool calls than tool calls")

    for field, expected in (("seed", seed), ("deck", deck), ("stake", stake)):
        if expected is not None and data[field] != expected:
            raise ResultError(
                f"server result field {field!r} is {data[field]!r}, expected {expected!r}"
            )


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _prepare(config: RunConfig) -> tuple[ClientAdapter, Path, Path | None]:
    if not isinstance(config.client, str) or not config.client.strip():
        raise RunError("client name must not be empty")
    try:
        adapter = get_adapter(config.client)
    except UnknownClientError as exc:
        raise RunError(str(exc)) from None

    if not isinstance(config.seed, str) or not config.seed.strip():
        raise RunError("seed must be a non-empty string")
    if not isinstance(config.deck, str) or not config.deck.strip():
        raise RunError("deck must be a non-empty string")
    if not _is_int(config.stake) or config.stake < 1:
        raise RunError("stake must be a positive integer")
    if config.max_steps is not None and (not _is_int(config.max_steps) or config.max_steps < 1):
        raise RunError("max_steps must be a positive integer")

    runs_dir = Path(config.runs_dir).expanduser().resolve()
    if runs_dir.exists() and not runs_dir.is_dir():
        raise RunError(f"runs directory is not a directory: {runs_dir}")
    runs_dir.mkdir(parents=True, exist_ok=True)

    wiki_dir: Path | None = None
    if config.wiki_dir is not None:
        wiki_dir = Path(config.wiki_dir).expanduser().resolve()
        if not wiki_dir.is_dir():
            raise RunError(f"wiki directory does not exist: {wiki_dir}")

    if config.server_command is not None:
        if isinstance(config.server_command, (str, bytes)):
            raise RunError("server_command must be a sequence of strings, not a string")
        if not tuple(config.server_command):
            raise RunError("server_command must not be empty")

    return adapter, runs_dir, wiki_dir


def _build_server_env(
    config: RunConfig,
    *,
    workspace: Path,
    result_path: Path,
    events_path: Path,
    wiki_dir: Path | None,
) -> dict[str, str]:
    env = {key: value for key, value in os.environ.items() if not key.startswith("BALATRO_BENCH_")}
    env.update(
        {
            "BALATRO_BENCH_SEED": config.seed,
            "BALATRO_BENCH_DECK": config.deck,
            "BALATRO_BENCH_STAKE": str(config.stake),
            "BALATRO_BENCH_RUN_DIR": str(workspace),
            "BALATRO_BENCH_RESULT_PATH": str(result_path),
            "BALATRO_BENCH_EVENTS_PATH": str(events_path),
        }
    )
    if config.max_steps is not None:
        env["BALATRO_BENCH_MAX_STEPS"] = str(config.max_steps)
    if wiki_dir is not None:
        env["BALATRO_BENCH_WIKI_DIR"] = str(wiki_dir)
    return env


def _read_server_result(
    path: Path,
    config: RunConfig,
    *,
    transcript_path: Path,
    transcript_error: str | None,
) -> dict[str, Any]:
    if not path.is_file():
        detail = f"; client error: {transcript_error}" if transcript_error else ""
        raise ResultError(
            f"server did not write a result at {path}{detail}; transcript: {transcript_path}"
        )
    try:
        raw = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise ResultError(f"could not read server result at {path}: {exc}") from exc
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ResultError(f"server result at {path} is not valid JSON: {exc}") from exc
    validate_server_result(data, seed=config.seed, deck=config.deck, stake=config.stake)
    return data


def _list_agent_files(workspace: Path) -> list[str]:
    agents_path = workspace / "AGENTS.md"
    return [
        path.relative_to(workspace).as_posix()
        for path in sorted(workspace.rglob("*"))
        if path.is_file() and path != agents_path
    ]


def _new_run_id(config: RunConfig) -> str:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    return f"{stamp}Z-{_slug(config.client)}-{_slug(config.seed)}-{secrets.token_hex(3)}"


def _slug(value: str, limit: int = 40) -> str:
    slug = re.sub(r"[^A-Za-z0-9._-]+", "-", value).strip("-._")
    return (slug or "run")[:limit]


def _write_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(
        json.dumps(data, indent=2, ensure_ascii=False, default=str) + "\n",
        encoding="utf-8",
    )
    temporary.replace(path)
