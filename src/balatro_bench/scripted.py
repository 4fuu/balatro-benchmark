"""The scripted reference client.

It talks to the MCP server directly over stdio and plays one full run with a
deterministic greedy policy: take every blind, play a full hand of up to five
cards whenever a hand is offered, cash out, leave shops, and skip packs. It has
no access to hidden state and no score preview, so it is a smoke-test bot and
the reference implementation of :class:`~balatro_bench.clients.ClientAdapter`,
not a strong player.

The MCP server's rendered Markdown is not byte-fixed by the specification, so
the bot reads the phase from the turn resource (with a JSON fallback and an
action-name fallback) and the card ids from the hand resource. It takes the first
five ids the hand exposes, so it needs no ranks, suits, or particular Markdown
layout.
"""

from __future__ import annotations

import asyncio
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping, Sequence

from mcp import Client, StdioServerParameters

from .clients import Transcript, register_adapter

TERMINAL_PHASES = frozenset({"game_over", "won"})
MAX_STEPS = 2000
MAX_CONSECUTIVE_FAILURES = 5
OUTPUT_LIMIT = 4000

_PHASE_LABEL = re.compile(r"(?i)\bphase\b[^A-Za-z0-9_]{0,24}([A-Za-z_]+)")

_PHASE_ALIASES = {
    "blind": "blind_select",
    "blind select": "blind_select",
    "blind selection": "blind_select",
    "blind_select": "blind_select",
    "select blind": "blind_select",
    "selecting blind": "blind_select",
    "selecting": "selecting_hand",
    "select": "selecting_hand",
    "hand": "selecting_hand",
    "hand selection": "selecting_hand",
    "selecting hand": "selecting_hand",
    "selecting_hand": "selecting_hand",
    "play": "selecting_hand",
    "playing": "selecting_hand",
    "round": "round_eval",
    "round eval": "round_eval",
    "round evaluation": "round_eval",
    "round_eval": "round_eval",
    "round over": "round_eval",
    "cash": "round_eval",
    "cash out": "round_eval",
    "shop": "shop",
    "shopping": "shop",
    "pack": "pack_opening",
    "pack opening": "pack_opening",
    "pack_opening": "pack_opening",
    "opening": "pack_opening",
    "game": "game_over",
    "game over": "game_over",
    "game_over": "game_over",
    "lost": "game_over",
    "defeat": "game_over",
    "won": "won",
    "win": "won",
    "victory": "won",
    "step budget": "step_budget",
    "step_budget": "step_budget",
    "step": "step_budget",
    "budget": "step_budget",
}

# Ordered from terminal to ordinary so a fallback scan prefers the run ending.
_PHASE_VARIANTS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("game_over", ("game over", "game_over", "run over")),
    ("won", ("run won", "won the run", "victory", "you won")),
    ("step_budget", ("step_budget", "step budget", "budget exhausted", "out of steps")),
    ("pack_opening", ("pack_opening", "pack opening", "opening a pack")),
    ("blind_select", ("blind_select", "blind select", "blind selection")),
    ("selecting_hand", ("selecting_hand", "selecting hand", "hand selection")),
    ("round_eval", ("round_eval", "round eval", "round evaluation")),
    ("shop", ("shop", "shopping")),
)

_ACTION_PHASES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("pack_opening", ("balatro_skip_pack", "skippack")),
    ("blind_select", ("balatro_select_blind", "balatro_skip_blind", "selectblind", "skipblind")),
    ("round_eval", ("balatro_cash_out", "cashout")),
    (
        "shop",
        (
            "balatro_next_round",
            "balatro_buy_card",
            "balatro_reroll_shop",
            "buycard",
            "nextround",
            "reroll",
        ),
    ),
    ("selecting_hand", ("balatro_play_hand", "balatro_discard_hand", "playhand")),
)


def detect_phase(text: str) -> str | None:
    """Find the run phase in a turn or run resource, rendered as Markdown or JSON."""
    if not text or not text.strip():
        return None

    data = _try_json(text)
    if data is not None:
        found = _phase_from_json(data)
        if found is not None:
            return found

    match = _PHASE_LABEL.search(text)
    if match is not None:
        mapped = _map_phase(match.group(1))
        if mapped is not None:
            return mapped

    lowered = text.lower()
    for phase, variants in _PHASE_VARIANTS:
        for variant in variants:
            if re.search(rf"(?<![a-z0-9_]){re.escape(variant)}(?![a-z0-9_])", lowered):
                return phase
    return None


def extract_card_ids(text: str) -> list[int]:
    """Extract card ids from a hand resource rendered as Markdown or JSON."""
    data = _try_json(text)
    if data is not None:
        collected: list[int] = []
        if isinstance(data, list) and all(_is_int(item) for item in data):
            collected = [int(item) for item in data]
        else:
            _collect_ids(data, collected)
        if collected:
            return _dedupe(collected)

    if not text:
        return []
    cleaned = re.sub(r"(?<=\d),(?=\d{3}(?:\D|$))", "", text)
    return _dedupe(int(match) for match in re.findall(r"(?<!\d)(\d{6,})(?!\d)", cleaned))


def _try_json(text: str) -> Any:
    stripped = text.strip()
    if not stripped or stripped[0] not in "{[":
        return None
    try:
        return json.loads(stripped)
    except json.JSONDecodeError:
        return None


def _phase_from_json(value: Any) -> str | None:
    if isinstance(value, dict):
        for key in ("phase", "status", "ended"):
            candidate = value.get(key)
            if isinstance(candidate, str):
                mapped = _map_phase(candidate)
                if mapped is not None:
                    return mapped
        for item in value.values():
            found = _phase_from_json(item)
            if found is not None:
                return found
    elif isinstance(value, list):
        for item in value:
            found = _phase_from_json(item)
            if found is not None:
                return found
    return None


def _map_phase(token: str) -> str | None:
    normalized = " ".join(token.strip().lower().replace("-", " ").replace("_", " ").split())
    if normalized in _PHASE_ALIASES:
        return _PHASE_ALIASES[normalized]
    return _PHASE_ALIASES.get(token.strip().lower())


def _collect_ids(value: Any, out: list[int]) -> None:
    if isinstance(value, dict):
        for key, item in value.items():
            if key in {"id", "card_id"} and _is_int(item):
                out.append(int(item))
            elif key in {"id", "card_id"} and isinstance(item, str) and item.isdigit():
                out.append(int(item))
            else:
                _collect_ids(item, out)
    elif isinstance(value, list):
        for item in value:
            _collect_ids(item, out)


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _dedupe(values: Any) -> list[int]:
    seen: set[int] = set()
    result: list[int] = []
    for value in values:
        if value not in seen:
            seen.add(value)
            result.append(value)
    return result


def _phase_from_actions(text: str) -> str | None:
    lowered = text.lower()
    for phase, needles in _ACTION_PHASES:
        for needle in needles:
            if needle in lowered:
                return phase
    return None


def _first_tool(tools: Mapping[str, Any], *names: str) -> str | None:
    for name in names:
        if name in tools:
            return name
    return None


def _array_argument(tool: Any, preferred: str) -> str:
    schema = getattr(tool, "input_schema", None)
    if not isinstance(schema, dict):
        return preferred
    properties = schema.get("properties")
    if not isinstance(properties, dict):
        return preferred
    if preferred in properties:
        return preferred
    for name, spec in properties.items():
        if isinstance(spec, dict) and spec.get("type") == "array":
            return str(name)
    return preferred


def _truncate(text: str, limit: int = OUTPUT_LIMIT) -> str:
    if len(text) <= limit:
        return text
    return text[:limit] + "...[truncated]"


def _tool_output(result: Any) -> str:
    parts: list[str] = []
    for block in getattr(result, "content", None) or []:
        text = getattr(block, "text", None)
        parts.append(text if text is not None else str(block))
    if not parts:
        structured = getattr(result, "structured_content", None)
        if structured is not None:
            parts.append(json.dumps(structured, ensure_ascii=False, default=str))
    return "\n".join(parts)


async def _read_resource(client: Client, uri: str) -> str:
    result = await client.read_resource(uri)
    parts: list[str] = []
    for item in getattr(result, "contents", None) or []:
        text = getattr(item, "text", None)
        if text is not None:
            parts.append(text)
    return "\n\n".join(parts)


@dataclass
class _State:
    tool_calls: list[dict[str, Any]] = field(default_factory=list)
    error: str | None = None
    final_text: str = ""
    consecutive_failures: int = 0


class ScriptedClient:
    """Reference adapter: a deterministic MCP bot, no agent CLI required."""

    name = "scripted"
    description = (
        "Reference bot that drives the MCP server over stdio with a deterministic "
        "greedy policy; requires no agent CLI."
    )

    def run(
        self,
        server_command: Sequence[str],
        env: Mapping[str, str],
        cwd: Path,
        prompt: str,
        client_config: Path | None = None,
    ) -> Transcript:
        state = _State()
        try:
            asyncio.run(self._play(server_command, env, cwd, prompt, state))
        except Exception as exc:  # the adapter reports failures instead of hiding them
            if state.error is None:
                state.error = f"{type(exc).__name__}: {exc}"
        if not state.final_text:
            state.final_text = "scripted client stopped before the run ended"
        return Transcript(
            final_text=state.final_text,
            tool_calls=state.tool_calls,
            error=state.error,
        )

    async def _play(
        self,
        server_command: Sequence[str],
        env: Mapping[str, str],
        cwd: Path,
        prompt: str,
        state: _State,
    ) -> None:
        if not server_command:
            raise ValueError("server_command must not be empty")
        command, *arguments = server_command
        parameters = StdioServerParameters(
            command=str(command),
            args=[str(argument) for argument in arguments],
            env={str(key): str(value) for key, value in env.items()},
            cwd=str(cwd),
        )
        result_path = Path(env["BALATRO_BENCH_RESULT_PATH"]) if env.get("BALATRO_BENCH_RESULT_PATH") else None

        async with Client(parameters, read_timeout_seconds=300.0) as client:
            tools = {tool.name: tool for tool in (await client.list_tools()).tools}
            if not tools:
                state.error = "server exposed no tools"
                return

            for _ in range(MAX_STEPS):
                if result_path is not None and result_path.exists():
                    state.final_text = (
                        f"run ended after {len(state.tool_calls)} tool calls; "
                        "the server wrote its result"
                    )
                    return

                turn = await _read_resource(client, "balatro://turn")
                phase = detect_phase(turn)
                if phase is None:
                    phase = detect_phase(await _read_resource(client, "balatro://run"))
                if phase is None:
                    phase = _phase_from_actions(turn)
                if phase is None:
                    state.error = "could not determine the phase from balatro://turn or balatro://run"
                    state.final_text = "scripted client stopped: unknown phase"
                    return

                if phase in TERMINAL_PHASES:
                    state.final_text = (
                        f"run ended in phase {phase} after {len(state.tool_calls)} tool calls"
                    )
                    return
                if phase == "step_budget":
                    state.final_text = (
                        f"tool budget exhausted after {len(state.tool_calls)} tool calls"
                    )
                    return

                choice = await self._choose(client, tools, phase, turn, state)
                if choice is None:
                    return
                name, arguments = choice
                ok = await self._call(client, name, arguments, state)
                if ok:
                    state.consecutive_failures = 0
                else:
                    state.consecutive_failures += 1
                    if state.consecutive_failures >= MAX_CONSECUTIVE_FAILURES:
                        state.error = (
                            f"{MAX_CONSECUTIVE_FAILURES} consecutive tool calls failed; "
                            f"last call was {name}"
                        )
                        state.final_text = "scripted client stopped after repeated tool failures"
                        return

            state.error = f"scripted client exceeded {MAX_STEPS} steps without the run ending"
            state.final_text = "scripted client stopped: step guard reached"

    async def _choose(
        self,
        client: Client,
        tools: Mapping[str, Any],
        phase: str,
        turn: str,
        state: _State,
    ) -> tuple[str, dict[str, Any]] | None:
        if phase == "blind_select":
            name = _first_tool(tools, "balatro_select_blind", "balatro_skip_blind")
            if name is None:
                return self._missing_tools(state, phase, "balatro_select_blind")
            return name, {}

        if phase == "selecting_hand":
            hand_text = await _read_resource(client, "balatro://hand")
            card_ids = extract_card_ids(hand_text) or extract_card_ids(turn)
            if not card_ids:
                state.error = "balatro://hand exposed no card ids"
                state.final_text = "scripted client stopped: no cards to play"
                return None
            name = _first_tool(tools, "balatro_play_hand", "balatro_discard_hand")
            if name is None:
                return self._missing_tools(state, phase, "balatro_play_hand")
            argument = _array_argument(tools[name], "card_ids")
            return name, {argument: card_ids[:5]}

        if phase == "round_eval":
            name = _first_tool(tools, "balatro_cash_out")
            if name is None:
                return self._missing_tools(state, phase, "balatro_cash_out")
            return name, {}

        if phase == "shop":
            name = _first_tool(tools, "balatro_next_round")
            if name is None:
                return self._missing_tools(state, phase, "balatro_next_round")
            return name, {}

        if phase == "pack_opening":
            name = _first_tool(tools, "balatro_skip_pack")
            if name is None:
                return self._missing_tools(state, phase, "balatro_skip_pack")
            return name, {}

        state.error = f"no scripted policy for phase {phase!r}"
        state.final_text = f"scripted client stopped: no policy for phase {phase!r}"
        return None

    def _missing_tools(
        self, state: _State, phase: str, required: str
    ) -> None:
        state.error = f"phase {phase!r} requires {required}, which the server does not expose"
        state.final_text = f"scripted client stopped: missing tool {required}"
        return None

    async def _call(
        self,
        client: Client,
        name: str,
        arguments: dict[str, Any],
        state: _State,
    ) -> bool:
        try:
            result = await client.call_tool(name, arguments)
            ok = not bool(getattr(result, "is_error", False))
            output = _tool_output(result)
        except Exception as exc:
            ok = False
            output = f"{type(exc).__name__}: {exc}"
        state.tool_calls.append(
            {
                "name": name,
                "arguments": arguments,
                "ok": ok,
                "output": _truncate(output),
            }
        )
        return ok


register_adapter("scripted", ScriptedClient)
