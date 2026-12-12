"""Publish recorded runs as the public ``results/v1`` bundle.

The bundle is a sanitized projection of local runs: leaderboard, full model
records, and compact per-run records. Raw client events, agent notes, compose
logs, workspace files, and session databases never cross into it. Token usage
is reported next to the score, never folded into it.

Batches can be merged so later runs append or update individual models without
discarding the rest of a published bundle.
"""

from __future__ import annotations

import fnmatch
import json
import re
import shutil
import sqlite3
import subprocess
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

from .events import verified_events
from .scoring import (
    STANDARD,
    STANDARD_NAME,
    axis_definitions,
    evaluate_run,
    group_definitions,
    read_result,
    score_model,
)

RESULTS_SCHEMA = "balatro-bench/results/v1"
LEADERBOARD_SCHEMA = "balatro-bench/leaderboard/v1"
MODEL_SCHEMA = "balatro-bench/model/v1"
RUN_SCHEMA = "balatro-bench/run/v1"

MAX_RUN_BYTES = 512 * 1024

FORBIDDEN_KEYS = frozenset({"raw_events", "notes", "compose_log"})
FORBIDDEN_STRINGS = (
    "PRIVATE KEY",
    "sk-",
    "API_KEY",
    "agent-sessions.sqlite",
)

MODEL_CATALOG: dict[str, dict[str, str]] = {
    "deepseek-flash": {
        "name": "DeepSeek V4.1 Flash 1017",
        "provider": "DeepSeek",
        "model_id": "deepseek/deepseek-v4.1-flash-1017",
    },
    "minimax-pro": {
        "name": "MiniMax-M4",
        "provider": "MiniMax",
        "model_id": "minimax/minimax-m4",
    },
    "qwen4-max": {
        "name": "Qwen4 Max",
        "provider": "Alibaba",
        "model_id": "qwen/qwen4-max",
    },
    "step-5": {
        "name": "Step 5",
        "provider": "StepFun",
        "model_id": "stepfun/step-5",
    },
    "hy-flash": {
        "name": "Hy4 Flash",
        "provider": "Tencent",
        "model_id": "tencent/hy4-flash",
    },
    "muse-ember": {
        "name": "Muse Ember 1.1",
        "provider": "Meta",
        "model_id": "meta/muse-ember-1.1",
    },
}

ROOT = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class RunRef:
    """One recorded run selected for publication."""

    run_id: str
    run_dir: Path
    label: str
    seed: str


def slug(value: str, limit: int = 60) -> str:
    slugged = re.sub(r"[^A-Za-z0-9._-]+", "-", value).strip("-._")
    return (slugged or "model")[:limit]


def model_key(label: str) -> str:
    return slug(label)


def infer_label(run_id: str, seed: str | None = None) -> str:
    """Infer a model label from a run directory name.

    Names look like ``<stamp>Z-<label>-<seed>`` for container runs and
    ``<stamp>Z-<client>-<seed>-<hex>`` for local runs. The seed is
    removed exactly when known; otherwise the last token is treated as the
    seed.
    """
    rest = re.sub(r"^\d{8}-\d{6}Z-", "", run_id)
    rest = re.sub(r"-[0-9a-f]{6}$", "", rest)
    if seed:
        suffix = "-" + slug(seed)
        if rest.lower().endswith(suffix.lower()):
            rest = rest[: -len(suffix)]
    elif "-" in rest:
        head, tail = rest.rsplit("-", 1)
        if tail:
            rest = head
    return rest or run_id


def _manifest_label_overrides(runs_dir: Path) -> dict[str, str]:
    path = runs_dir / "manifest.json"
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    runs = data.get("runs")
    overrides: dict[str, str] = {}
    if isinstance(runs, dict):
        for run_id, value in runs.items():
            if isinstance(value, dict):
                label = value.get("label") or value.get("model")
            else:
                label = value
            if label:
                overrides[str(run_id)] = str(label)
    elif isinstance(runs, list):
        for value in runs:
            if isinstance(value, dict) and (value.get("run_id") or value.get("id")):
                label = value.get("label") or value.get("model")
                if label:
                    overrides[str(value.get("run_id") or value.get("id"))] = str(label)
    return overrides


def _result_or_none(run_dir: Path) -> dict[str, Any] | None:
    try:
        return read_result(run_dir)
    except (FileNotFoundError, OSError, ValueError):
        return None


def _items(value: Iterable[str] | str | None) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        return [value]
    return list(value)


def discover_runs(
    runs_dir: Path,
    *,
    labels: Iterable[str] | str | None = None,
    since: str | None = None,
    pattern: str | None = None,
    seeds: Iterable[str] | str | None = None,
) -> list[RunRef]:
    """Select recorded runs by label, run-id prefix, glob, and seed."""
    runs_dir = Path(runs_dir)
    if not runs_dir.is_dir():
        raise NotADirectoryError(f"runs directory does not exist: {runs_dir}")
    wanted_labels = {label for label in _items(labels) if label}
    wanted_seeds = {seed for seed in _items(seeds) if seed}
    overrides = _manifest_label_overrides(runs_dir)

    selected: list[RunRef] = []
    for directory in sorted(runs_dir.iterdir()):
        if not directory.is_dir():
            continue
        result = _result_or_none(directory)
        if result is None:
            continue
        run_id = directory.name
        if since and run_id < since:
            continue
        if pattern and not fnmatch.fnmatch(run_id, pattern):
            continue
        seed = str(result.get("seed") or "")
        if wanted_seeds and seed not in wanted_seeds:
            continue
        label = overrides.get(run_id) or infer_label(run_id, seed)
        if wanted_labels and label not in wanted_labels:
            continue
        selected.append(RunRef(run_id=run_id, run_dir=directory, label=label, seed=seed))
    return selected


def resolve_model_meta(
    label: str, overrides: Mapping[str, Mapping[str, str]] | None = None
) -> dict[str, str]:
    override = overrides.get(label) if overrides else None
    key_source = str(override["key"]) if override and override.get("key") else label
    canonical_key = model_key(key_source)
    entry: dict[str, str] = dict(
        MODEL_CATALOG.get(canonical_key) or MODEL_CATALOG.get(label, {})
    )
    if override:
        entry.update(
            {
                key: str(value)
                for key, value in override.items()
                if key in ("name", "provider", "model_id") and value
            }
        )
    return {
        "key": canonical_key,
        "name": entry.get("name") or canonical_key,
        "provider": entry.get("provider") or "",
        "model_id": entry.get("model_id") or canonical_key,
    }


def load_model_meta(path: Path | None) -> dict[str, dict[str, str]]:
    if path is None:
        return {}
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"model metadata must be a JSON object: {path}")
    out: dict[str, dict[str, str]] = {}
    for label, entry in data.items():
        if not isinstance(entry, dict):
            raise ValueError(f"model metadata for {label!r} must be an object")
        out[str(label)] = {
            key: str(value) for key, value in entry.items()
            if key in ("key", "name", "provider", "model_id") and value is not None
        }
    return out


def _read_json(path: Path) -> dict[str, Any]:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not Path(path).is_file():
        return []
    with Path(path).open(encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def _events_for(run_dir: Path) -> list[dict[str, Any]]:
    """The authoritative event stream, falling back to raw events when unverified."""
    events = verified_events(run_dir)
    if events is not None:
        return events
    return _read_jsonl(run_dir / "events.jsonl")


def _transcript(run_dir: Path) -> dict[str, Any]:
    path = run_dir / "transcript.json"
    if not path.is_file():
        return {}
    try:
        return _read_json(path)
    except (OSError, ValueError):
        return {}


def _int(value: Any) -> int:
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


def _usage_from_transcript(run_dir: Path) -> dict[str, int]:
    usage = _transcript(run_dir).get("usage") or {}
    if not isinstance(usage, dict):
        usage = {}
    input_tokens = _int(usage.get("input") or usage.get("input_tokens"))
    output_tokens = _int(usage.get("output") or usage.get("output_tokens"))
    cache_read = _int(usage.get("cacheRead") or usage.get("cache_read"))
    cache_write = _int(usage.get("cacheWrite") or usage.get("cache_write"))
    total = input_tokens + output_tokens + cache_read + cache_write
    return {
        "input": input_tokens,
        "output": output_tokens,
        "cache_read": cache_read,
        "cache_write": cache_write,
        "total": total,
    }


def _reasoning_from_json(value: Any) -> int:
    total = 0
    if isinstance(value, dict):
        for key, item in value.items():
            name = str(key).lower()
            if isinstance(item, (int, float)) and name in {
                "reasoning",
                "reasoning_tokens",
                "reasoningtokens",
                "thinking_tokens",
                "thinkingtokens",
            }:
                total += int(item)
            elif isinstance(item, (dict, list)):
                total += _reasoning_from_json(item)
    elif isinstance(value, list):
        for item in value:
            total += _reasoning_from_json(item)
    return total


_REASONING_COLUMNS = (
    "reasoning_tokens",
    "reasoningTokens",
    "reasoning",
    "thinking_tokens",
    "thinkingTokens",
)


def _reasoning_from_transcript(run_dir: Path) -> int:
    transcript = _transcript(run_dir)
    usage = transcript.get("usage")
    if isinstance(usage, dict):
        for key in (
            "reasoning",
            "reasoning_tokens",
            "reasoningTokens",
            "thinking_tokens",
            "thinkingTokens",
        ):
            val = _int(usage.get(key))
            if val > 0:
                return val
    raw_events = transcript.get("raw_events")
    if isinstance(raw_events, list):
        total = _reasoning_from_json(raw_events)
        if total > 0:
            return total
    return 0


def _latest_session_id(connection: sqlite3.Connection, tables: Sequence[str]) -> Any:
    if "sessions" not in tables:
        return None
    try:
        cols = [
            str(row[1])
            for row in connection.execute('pragma table_info("sessions")')
        ]
        if "id" not in cols:
            return None
        order_col = '"updated_at" desc, rowid desc' if "updated_at" in cols else "rowid desc"
        row = connection.execute(
            f'select "id" from "sessions" order by {order_col} limit 1'
        ).fetchone()
        return row[0] if row else None
    except sqlite3.Error:
        return None


def reasoning_tokens(run_dir: Path) -> int:
    """Best-effort single-run reasoning-token total.

    Prefers per-run transcript usage, then falls back to reading only the
    latest session from ``agent-sessions.sqlite`` so ``HISTORY=1`` runs never
    double-count earlier seeds.
    """
    from_transcript = _reasoning_from_transcript(run_dir)
    if from_transcript > 0:
        return from_transcript
    path = Path(run_dir) / "agent-sessions.sqlite"
    if not path.is_file():
        return 0
    try:
        connection = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    except sqlite3.Error:
        return 0
    try:
        tables = [
            str(row[0])
            for row in connection.execute(
                "select name from sqlite_master where type = 'table'"
            )
        ]
        latest_sid = _latest_session_id(connection, tables)
        numeric_total = 0
        numeric_found = False
        for table in tables:
            info = [
                (str(row[1]), str(row[2] or ""))
                for row in connection.execute(f'pragma table_info("{table}")')
            ]
            lowered = {column.lower(): (column, kind) for column, kind in info}
            col_names = {column.lower() for column, _ in info}
            where_sql = ""
            params: tuple[Any, ...] = ()
            if latest_sid is not None and "session_id" in col_names:
                where_sql = ' where "session_id" = ?'
                params = (latest_sid,)
            elif latest_sid is not None and table == "sessions":
                where_sql = ' where "id" = ?'
                params = (latest_sid,)
            for candidate in _REASONING_COLUMNS:
                match = lowered.get(candidate.lower())
                if match is None:
                    continue
                column, kind = match
                if kind and not any(
                    marker in kind.upper() for marker in ("INT", "REAL", "NUM", "DEC")
                ):
                    continue
                try:
                    value = connection.execute(
                        f'select coalesce(sum("{column}"), 0) from "{table}"{where_sql}',
                        params,
                    ).fetchone()[0]
                    numeric_total += _int(value)
                    numeric_found = True
                except sqlite3.Error:
                    continue
                break
        if numeric_found:
            return numeric_total
        json_total = 0
        for table in tables:
            columns = [
                str(row[1])
                for row in connection.execute(f'pragma table_info("{table}")')
            ]
            col_names = {c.lower() for c in columns}
            where_parts = []
            params = ()
            if latest_sid is not None and "session_id" in col_names:
                where_parts.append('"session_id" = ?')
                params = (latest_sid,)
            elif latest_sid is not None and table == "sessions":
                where_parts.append('"id" = ?')
                params = (latest_sid,)
            for column in columns:
                if not any(
                    marker in column.lower()
                    for marker in (
                        "usage",
                        "meta",
                        "extra",
                        "payload",
                        "message",
                        "data",
                        "reasoning",
                        "thinking",
                    )
                ):
                    continue
                cond = " and ".join(where_parts + [f'"{column}" is not null'])
                try:
                    rows = connection.execute(
                        f'select "{column}" from "{table}" where {cond} limit 5000',
                        params,
                    )
                    for row in rows:
                        text = row[0]
                        if not isinstance(text, str) or "reasoning" not in text.lower():
                            continue
                        try:
                            json_total += _reasoning_from_json(json.loads(text))
                        except ValueError:
                            continue
                except sqlite3.Error:
                    continue
        return json_total
    except sqlite3.Error:
        return 0
    finally:
        connection.close()
    return 0


def extract_usage(run_dir: Path) -> dict[str, int]:
    usage = _usage_from_transcript(run_dir)
    usage["reasoning"] = reasoning_tokens(run_dir)
    return usage


def _wall_time(run_dir: Path, events: Sequence[Mapping[str, Any]]) -> float:
    path = run_dir / "result.json"
    if path.is_file():
        try:
            value = _read_json(path).get("wall_time_seconds")
            if isinstance(value, (int, float)):
                return round(float(value), 3)
        except (OSError, ValueError):
            pass
    stamps: list[datetime] = []
    for event in events:
        stamp = event.get("ts")
        if not isinstance(stamp, str):
            continue
        try:
            stamps.append(datetime.fromisoformat(stamp.replace("Z", "+00:00")))
        except ValueError:
            continue
    if len(stamps) >= 2:
        return round((max(stamps) - min(stamps)).total_seconds(), 3)
    return 0.0


def _depth_from_result(result: Mapping[str, Any]) -> int:
    if result.get("won"):
        return 9
    return max(0, _int(result.get("max_ante")))


def _final_board(
    events: Sequence[Mapping[str, Any]], result: Mapping[str, Any]
) -> dict[str, Any]:
    last_replay: dict[str, Any] | None = None
    for event in events:
        replay = event.get("replay")
        if isinstance(replay, dict):
            last_replay = replay
    if last_replay is None:
        return {"jokers": [], "hand_levels": {}, "vouchers": [], "dollars": _int(result.get("dollars"))}
    jokers = [
        str(joker.get("name") or joker.get("key"))
        for joker in last_replay.get("jokers") or []
        if isinstance(joker, dict) and (joker.get("name") or joker.get("key"))
    ]
    vouchers = [
        voucher
        if isinstance(voucher, str)
        else str(voucher.get("name") or voucher.get("key"))
        for voucher in last_replay.get("vouchers") or []
        if (isinstance(voucher, str) and voucher)
        or (isinstance(voucher, dict) and (voucher.get("name") or voucher.get("key")))
    ]
    levels = {
        str(hand): _int(level)
        for hand, level in (last_replay.get("hand_levels") or {}).items()
    }
    return {
        "jokers": jokers,
        "hand_levels": levels,
        "vouchers": vouchers,
        "dollars": _int(last_replay.get("dollars", result.get("dollars"))),
    }


def _build_changes(events: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    changes: list[dict[str, Any]] = []
    previous_jokers: dict[str, str] = {}
    previous_vouchers: set[str] = set()
    previous_levels: dict[str, int] = {}
    for event in events:
        replay = event.get("replay")
        if not isinstance(replay, dict):
            continue
        jokers = {
            str(joker.get("key") or joker.get("name")): str(joker.get("name") or joker.get("key"))
            for joker in replay.get("jokers") or []
            if isinstance(joker, dict) and (joker.get("key") or joker.get("name"))
        }
        vouchers = {
            str(voucher.get("key") or voucher.get("name")): str(
                voucher.get("name") or voucher.get("key")
            )
            for voucher in replay.get("vouchers") or []
            if isinstance(voucher, dict) and (voucher.get("key") or voucher.get("name"))
        }
        levels = {
            str(hand): _int(level)
            for hand, level in (replay.get("hand_levels") or {}).items()
        }
        added_jokers = [
            name for key, name in jokers.items() if key not in previous_jokers
        ]
        removed_jokers = [
            name for key, name in previous_jokers.items() if key not in jokers
        ]
        added_vouchers = [
            name for key, name in vouchers.items() if key not in previous_vouchers
        ]
        level_changes = {
            hand: level
            for hand, level in levels.items()
            if previous_levels.get(hand) != level
        }
        if added_jokers or removed_jokers or added_vouchers or level_changes:
            state = event.get("state") if isinstance(event.get("state"), dict) else {}
            changes.append(
                {
                    "seq": _int(event.get("seq")),
                    "ante": _int(state.get("ante")),
                    "round": _int(state.get("round")),
                    "added_jokers": added_jokers,
                    "removed_jokers": removed_jokers,
                    "added_vouchers": added_vouchers,
                    "hand_levels": level_changes,
                }
            )
        previous_jokers = jokers
        previous_vouchers = set(vouchers)
        previous_levels = levels
    return changes


_RANK_LABELS = {
    "a": "A",
    "ace": "A",
    "k": "K",
    "king": "K",
    "q": "Q",
    "queen": "Q",
    "j": "J",
    "jack": "J",
    "10": "10",
    "t": "10",
    **{str(rank): str(rank) for rank in range(2, 10)},
}
_SUIT_LABELS = {
    "s": "S",
    "spade": "S",
    "spades": "S",
    "h": "H",
    "heart": "H",
    "hearts": "H",
    "c": "C",
    "club": "C",
    "clubs": "C",
    "d": "D",
    "diamond": "D",
    "diamonds": "D",
}


def _text(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _number(value: Any) -> int | float | None:
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return value
    return None


def _whole(value: Any) -> int | None:
    number = _number(value)
    return int(number) if number is not None else None


def _compact_card(card: Mapping[str, Any]) -> dict[str, Any]:
    """One playing card, stripped of its non-deterministic view id."""
    face_down = bool(card.get("face_down"))
    rank = None if face_down else _RANK_LABELS.get(str(card.get("rank") or "").strip().lower())
    suit = _SUIT_LABELS.get(str(card.get("suit") or "").strip().lower())
    entry: dict[str, Any] = {"r": rank or "?", "s": suit or "?"}
    key = _text(card.get("key"))
    if key and key != "c_base":
        entry["e"] = key
    for source, target in (("edition", "ed"), ("seal", "sl")):
        value = _text(card.get(source))
        if value:
            entry[target] = value
    if card.get("debuff"):
        entry["d"] = True
    if face_down:
        entry["f"] = True
    return entry


def _compact_named(item: Any, *, cost: bool = False) -> dict[str, Any] | None:
    """One joker, consumable, or shop offer as key/name plus optional extras."""
    if isinstance(item, str):
        label = _text(item)
        return {"k": label, "n": label} if label else None
    if not isinstance(item, Mapping):
        return None
    key = _text(item.get("key"))
    name = _text(item.get("name"))
    if not key and not name:
        return None
    entry: dict[str, Any] = {"k": key or name, "n": name or key}
    if cost:
        amount = _whole(item.get("cost"))
        if amount is not None:
            entry["cost"] = amount
    edition = _text(item.get("edition"))
    if edition:
        entry["ed"] = edition
    return entry


def _compact_shop(replay: Mapping[str, Any], phase: Any) -> dict[str, list[dict[str, Any]]] | None:
    shop = replay.get("shop")
    if phase != "shop" or not isinstance(shop, Mapping):
        return None
    cards = shop.get("jokers")
    if not isinstance(cards, list) or not cards:
        cards = shop.get("cards")
    compact: dict[str, list[dict[str, Any]]] = {}
    for key, offers in (
        ("cards", cards),
        ("boosters", shop.get("boosters")),
        ("vouchers", shop.get("vouchers")),
    ):
        if not isinstance(offers, list):
            continue
        items = [
            item
            for item in (_compact_named(offer, cost=True) for offer in offers)
            if item is not None
        ]
        if items:
            compact[key] = items
    return compact or None


def _compact_tags(value: Any) -> list[str] | None:
    if not isinstance(value, list):
        return None
    tags: list[str] = []
    for tag in value:
        if isinstance(tag, Mapping):
            label = _text(tag.get("name")) or _text(tag.get("key"))
        else:
            label = _text(tag)
        if label:
            tags.append(label)
    return tags or None


def _timeline(events: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    timeline: list[dict[str, Any]] = []
    for event in events:
        if event.get("kind") != "tool":
            continue
        state = event.get("state") if isinstance(event.get("state"), dict) else {}
        replay = event.get("replay") if isinstance(event.get("replay"), dict) else {}
        score = state.get("last_score")
        if not isinstance(score, dict):
            score = {}
        replay_score = replay.get("last_score")
        if not isinstance(replay_score, dict):
            replay_score = {}
        blind = replay.get("blind")
        if not isinstance(blind, dict):
            blind = {}
        replay_hand = replay.get("hand")
        hand = [
            _compact_card(card)
            for card in (replay_hand if isinstance(replay_hand, list) else [])
            if isinstance(card, dict)
        ]
        replay_jokers = replay.get("jokers")
        jokers = [
            item
            for item in (
                _compact_named(joker)
                for joker in (replay_jokers if isinstance(replay_jokers, list) else [])
            )
            if item is not None
        ]
        replay_consumables = replay.get("consumables")
        consumables = [
            item
            for item in (
                _compact_named(consumable)
                for consumable in (
                    replay_consumables if isinstance(replay_consumables, list) else []
                )
            )
            if item is not None
        ]
        pre = replay.get("pre")
        played: list[str] = []
        if isinstance(pre, dict) and isinstance(pre.get("played_labels"), list):
            played = [
                label.strip()
                for label in pre["played_labels"]
                if isinstance(label, str) and label.strip()
            ]
        entry: dict[str, Any] = {
            "seq": _int(event.get("seq")),
            "name": str(event.get("name") or ""),
            "ok": bool(event.get("ok")),
            "ante": _int(state.get("ante")),
            "round": _int(state.get("round")),
            "phase": state.get("phase"),
            "dollars": _int(state.get("dollars")),
            "score_total": score.get("total"),
            "hand_type": score.get("hand_type"),
        }
        blind_target = _whole(blind.get("chips"))
        if blind_target is None:
            blind_target = _whole(state.get("blind_target"))
        score_chips = _number(replay_score.get("chips"))
        if score_chips is None:
            score_chips = _number(score.get("chips"))
        score_mult = _number(replay_score.get("mult"))
        if score_mult is None:
            score_mult = _number(score.get("mult"))
        optional = {
            "blind_key": _text(blind.get("key")) or _text(state.get("blind")),
            "blind_name": _text(blind.get("name")),
            "blind_target": blind_target,
            "round_chips": _whole(state.get("chips")),
            "score_chips": score_chips,
            "score_mult": score_mult,
            "played": played,
            "hand": hand,
            "jokers": jokers,
            "consumables": consumables,
            "shop": _compact_shop(replay, state.get("phase")),
            "tags": _compact_tags(replay.get("tags")),
        }
        for key, value in optional.items():
            if value is not None and value != [] and value != {}:
                entry[key] = value
        timeline.append(entry)
    return timeline


def _tool_counts(events: Sequence[Mapping[str, Any]]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for event in events:
        if event.get("kind") != "tool":
            continue
        name = str(event.get("name") or "")
        counts[name] = counts.get(name, 0) + 1
    return counts


def build_run_record(
    ref: RunRef,
    key: str,
    evaluated: Mapping[str, Any] | None,
    scored_run: Mapping[str, Any] | None,
) -> dict[str, Any]:
    result = read_result(ref.run_dir)
    events = _events_for(ref.run_dir)
    depth = (
        int(scored_run["depth"])
        if scored_run is not None
        else _depth_from_result(result)
    )
    record = {
        "schema_version": RUN_SCHEMA,
        "standard": STANDARD,
        "run_id": ref.run_id,
        "model_key": key,
        "seed": str(result.get("seed") or ref.seed),
        "scored": evaluated is not None,
        "replay_verified": evaluated is not None,
        "outcome": {
            "won": bool(result.get("won")),
            "ending": result.get("ended") or result.get("phase"),
            "max_ante": _int(result.get("max_ante")),
            "depth": depth,
            "rounds_played": _int(result.get("rounds_played")),
            "best_hand": _int(result.get("best_hand")),
            "best_hand_type": result.get("best_hand_name"),
            "dollars": _int(result.get("dollars")),
            "tool_calls": _int(result.get("tool_calls")),
            "invalid_tool_calls": _int(result.get("invalid_tool_calls")),
            "wall_time_seconds": _wall_time(ref.run_dir, events),
        },
        "usage": extract_usage(ref.run_dir),
        "score": float(scored_run["score"]) if scored_run is not None else None,
        "axes": (
            {axis: round(float(value), 4) for axis, value in scored_run["axes"].items()}
            if scored_run is not None
            else None
        ),
        "final_board": _final_board(events, result),
        "build_changes": _build_changes(events),
        "tool_counts": _tool_counts(events),
        "timeline": _timeline(events),
    }
    return record


def _serialize(record: Mapping[str, Any]) -> str:
    return json.dumps(record, ensure_ascii=False, indent=1) + "\n"


def _drop_timeline_fields(record: dict[str, Any], fields: Sequence[str]) -> bool:
    removed = False
    for event in record["timeline"]:
        if not isinstance(event, dict):
            continue
        for field in fields:
            if field in event:
                del event[field]
                removed = True
    return removed


def _fit_run_record(record: dict[str, Any]) -> str:
    text = _serialize(record)
    for fields in (("shop",), ("hand",), ("jokers", "consumables")):
        if len(text.encode("utf-8")) <= MAX_RUN_BYTES:
            break
        if _drop_timeline_fields(record, fields):
            text = _serialize(record)
    while len(text.encode("utf-8")) > MAX_RUN_BYTES and record["timeline"]:
        if len(record["timeline"]) <= 50:
            record["timeline"] = []
        else:
            keep = max(50, len(record["timeline"]) // 2)
            record["timeline"] = record["timeline"][-keep:]
        text = _serialize(record)
    while len(text.encode("utf-8")) > MAX_RUN_BYTES and record["build_changes"]:
        record["build_changes"] = record["build_changes"][len(record["build_changes"]) // 2:]
        text = _serialize(record)
    if len(text.encode("utf-8")) > MAX_RUN_BYTES:
        raise ValueError(f"run record for {record['run_id']} exceeds {MAX_RUN_BYTES} bytes")
    return text


def _privacy_violations(value: Any, path: str = "$") -> list[str]:
    violations: list[str] = []
    if isinstance(value, dict):
        for key, item in value.items():
            if str(key) in FORBIDDEN_KEYS:
                violations.append(f"{path}.{key}: forbidden key")
            for needle in FORBIDDEN_STRINGS:
                if needle in str(key):
                    violations.append(f"{path}.{key}: forbidden string in key")
            violations.extend(_privacy_violations(item, f"{path}.{key}"))
    elif isinstance(value, list):
        for index, item in enumerate(value):
            violations.extend(_privacy_violations(item, f"{path}[{index}]"))
    elif isinstance(value, str):
        for needle in FORBIDDEN_STRINGS:
            if needle in value:
                violations.append(f"{path}: forbidden string {needle!r}")
    return violations


def assert_public(record: Mapping[str, Any], where: str) -> None:
    violations = _privacy_violations(record)
    if violations:
        raise ValueError(f"refusing to publish {where}: {violations[0]}")


def _write_json(path: Path, data: Mapping[str, Any], where: str) -> None:
    assert_public(data, where)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def learning_diagnostic(runs: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """Cross-run learning signal for one model, ordered by run id.

    Runs are scored chronologically by ``run_id``. The early half and late half
    are averaged separately, so a model that accumulates useful notes across a
    sequential seed panel shows a positive delta and one that degrades shows a
    negative delta.
    """
    scored = sorted(
        (run for run in runs if run.get("score") is not None),
        key=lambda run: str(run.get("run_id") or ""),
    )
    scores = [float(run["score"]) for run in scored]
    if not scores:
        early = late = 0.0
    elif len(scores) == 1:
        early = late = round(scores[0], 1)
    else:
        mid = len(scores) // 2
        early = round(sum(scores[:mid]) / mid, 1)
        late = round(sum(scores[mid:]) / (len(scores) - mid), 1)
    delta = round(late - early, 1)
    if delta == 0:
        delta = 0.0
    return {
        "scored_count": len(scores),
        "early_mean": early,
        "late_mean": late,
        "delta": delta,
        "run_scores": [
            {
                "run_id": str(run["run_id"]),
                "seed": str(run.get("seed") or ""),
                "score": round(float(run["score"]), 1),
                "max_ante": int(run.get("max_ante") or 0),
                "won": bool(run.get("won")),
            }
            for run in scored
        ],
    }


def _build_model(
    refs: Sequence[RunRef],
    meta: Mapping[str, str],
    batch_id: str,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    evaluated: list[tuple[RunRef, dict[str, Any]]] = []
    skipped: list[RunRef] = []
    for ref in refs:
        evaluated_run = evaluate_run(ref.run_dir)
        if evaluated_run is None:
            skipped.append(ref)
        else:
            evaluated.append((ref, evaluated_run))

    if not evaluated:
        names = ", ".join(ref.run_id for ref in skipped[:3])
        raise ValueError(
            f"model {meta['key']!r} has no replay-verified runs ({names}); "
            "enrich them with balatro_bench.replay before publishing"
        )

    aggregate = score_model([run for _, run in evaluated])
    run_records: list[dict[str, Any]] = []
    summaries: list[dict[str, Any]] = []
    learning_runs: list[dict[str, Any]] = []
    usage = {
        "input": 0,
        "output": 0,
        "reasoning": 0,
        "cache_read": 0,
        "cache_write": 0,
        "total": 0,
    }
    wall_time = 0.0

    for (ref, _), scored_run in zip(evaluated, aggregate["runs"]):
        record = build_run_record(ref, meta["key"], True, scored_run)
        run_records.append(record)
        summaries.append(
            {
                "run_id": ref.run_id,
                "seed": record["seed"],
                "score": record["score"],
                "depth": record["outcome"]["depth"],
                "won": record["outcome"]["won"],
                "scored": True,
                "replay_verified": True,
            }
        )
        learning_runs.append(
            {
                "run_id": ref.run_id,
                "seed": record["seed"],
                "score": scored_run["score"],
                "max_ante": scored_run["max_ante"],
                "won": scored_run["won"],
            }
        )
    for ref in skipped:
        record = build_run_record(ref, meta["key"], None, None)
        run_records.append(record)
        summaries.append(
            {
                "run_id": ref.run_id,
                "seed": record["seed"],
                "score": None,
                "depth": record["outcome"]["depth"],
                "won": record["outcome"]["won"],
                "scored": False,
                "replay_verified": False,
            }
        )

    for record in run_records:
        for key, value in record["usage"].items():
            usage[key] = usage.get(key, 0) + int(value)
        wall_time += float(record["outcome"]["wall_time_seconds"])

    summaries.sort(key=lambda item: item["run_id"])
    scored_values = [run for _, run in evaluated]
    wins = sum(1 for run in scored_values if run["won"])
    best_run = max(scored_values, key=lambda run: run["best_hand"])
    tool_calls = sum(run["tool_calls"] for run in scored_values)
    invalid_calls = sum(run["invalid_tool_calls"] for run in scored_values)
    model = {
        "schema_version": MODEL_SCHEMA,
        "standard": STANDARD,
        "key": meta["key"],
        "name": meta["name"],
        "provider": meta["provider"],
        "model_id": meta["model_id"],
        "score": aggregate["score"],
        "group_scores": aggregate["group_scores"],
        "axes_mean": {
            axis: round(value, 4) for axis, value in aggregate["axes_mean"].items()
        },
        "radar": {key: round(value, 4) for key, value in aggregate["radar"].items()},
        "runs_total": len(refs),
        "runs_scored": len(evaluated),
        "wins": wins,
        "win_rate": round(wins / len(evaluated), 4),
        "mean_ante": round(
            sum(run["max_ante"] for run in scored_values) / len(scored_values), 3
        ),
        "max_ante": max(run["max_ante"] for run in scored_values),
        "worst_depth": min(run["depth"] for run in scored_values),
        "best_hand": best_run["best_hand"],
        "best_hand_type": best_run["best_hand_type"],
        "invalid_rate": round(invalid_calls / tool_calls, 4) if tool_calls else 0.0,
        "usage": usage,
        "wall_time_seconds": round(wall_time, 3),
        "skipped": sorted(ref.run_id for ref in skipped),
        "runs": summaries,
        "learning": learning_diagnostic(learning_runs),
        "batch_ids": [batch_id],
    }
    return model, run_records


def _leaderboard_entry(model: Mapping[str, Any]) -> dict[str, Any]:
    fields = (
        "key",
        "name",
        "provider",
        "model_id",
        "score",
        "group_scores",
        "runs_total",
        "runs_scored",
        "wins",
        "win_rate",
        "mean_ante",
        "max_ante",
        "worst_depth",
        "best_hand",
        "best_hand_type",
        "invalid_rate",
        "usage",
        "wall_time_seconds",
    )
    return {field: model[field] for field in fields}


def _load_bundle(out_dir: Path) -> tuple[dict[str, Any] | None, dict[str, dict[str, Any]], list[dict[str, Any]]]:
    manifest: dict[str, Any] | None = None
    manifest_path = out_dir / "manifest.json"
    if manifest_path.is_file():
        manifest = _read_json(manifest_path)
    models: dict[str, dict[str, Any]] = {}
    models_dir = out_dir / "models"
    if models_dir.is_dir():
        for path in sorted(models_dir.glob("*.json")):
            data = _read_json(path)
            key = str(data.get("key") or path.stem)
            models[key] = data
    batches = manifest.get("batches") if isinstance(manifest, dict) else None
    return manifest, models, list(batches or [])


def _git_commit() -> str:
    try:
        completed = subprocess.run(
            ["git", "-C", str(ROOT), "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            check=True,
        )
    except (OSError, subprocess.CalledProcessError):
        return ""
    return completed.stdout.strip()


def _common_value(refs: Sequence[RunRef], field: str) -> Any:
    values = sorted({str(read_result(ref.run_dir).get(field) or "") for ref in refs})
    if len(values) > 1:
        raise ValueError(f"selected runs mix {field} values: {values}")
    return values[0] if values else ""


def _clients(refs: Sequence[RunRef]) -> list[str]:
    clients: set[str] = set()
    for ref in refs:
        transcript = _transcript(ref.run_dir)
        client = transcript.get("client") or read_result(ref.run_dir).get("client")
        if client:
            clients.add(str(client))
    return sorted(clients)


def publish_results(
    runs_dir: Path,
    *,
    labels: Iterable[str] | str | None = None,
    since: str | None = None,
    pattern: str | None = None,
    seeds: Iterable[str] | str | None = None,
    model_meta: Mapping[str, Mapping[str, str]] | None = None,
    batch_id: str | None = None,
    out: Path = Path("results/v1"),
    merge: bool = False,
    source_commit: str | None = None,
    client: str | None = None,
    generated_at: datetime | None = None,
) -> dict[str, Any]:
    """Write a public results/v1 bundle from the selected local runs.

    With ``merge``, models already in the bundle stay untouched unless the new
    selection includes them. A selected model is rebuilt from the runs chosen
    for this batch; that is how a later batch updates one model without
    rewriting the rest of the leaderboard.
    """
    runs_dir = Path(runs_dir)
    out = Path(out)
    refs = discover_runs(
        runs_dir, labels=labels, since=since, pattern=pattern, seeds=seeds
    )
    if not refs:
        raise ValueError("no recorded runs matched the selection")

    wanted = [label for label in _items(labels) if label]
    present = {ref.label for ref in refs}
    missing = [label for label in wanted if label not in present]
    if missing:
        raise ValueError(f"no runs found for labels: {', '.join(sorted(missing))}")

    metas: dict[str, dict[str, str]] = {}
    keys: set[str] = set()
    for label in sorted(present):
        meta = resolve_model_meta(label, model_meta)
        if meta["key"] in keys:
            raise ValueError(f"labels collide on model key {meta['key']!r}")
        keys.add(meta["key"])
        metas[label] = meta

    grouped: dict[str, list[RunRef]] = {}
    for ref in refs:
        grouped.setdefault(ref.label, []).append(ref)

    now = generated_at or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    stamp = now.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
    resolved_batch = batch_id or now.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%S.%fZ")
    commit = source_commit if source_commit is not None else _git_commit()

    old_manifest, models, old_batches = (
        _load_bundle(out) if merge else (None, {}, [])
    )

    deck = _common_value(refs, "deck")
    stake_value = _common_value(refs, "stake")
    try:
        stake = int(stake_value) if stake_value else 1
    except ValueError as exc:
        raise ValueError(f"selected runs have an invalid stake: {stake_value!r}") from exc
    clients = [client] if client else _clients(refs)

    new_models: dict[str, dict[str, Any]] = {}
    new_runs: dict[str, dict[str, Any]] = {}
    new_keys: set[str] = set()
    for label in sorted(grouped):
        meta = metas[label]
        model, run_records = _build_model(grouped[label], meta, resolved_batch)
        new_models[meta["key"]] = model
        new_keys.add(meta["key"])
        for record in run_records:
            if record["run_id"] in new_runs:
                raise ValueError(f"duplicate run id across models: {record['run_id']}")
            new_runs[record["run_id"]] = record

    if old_manifest is not None:
        old_deck = old_manifest.get("deck")
        old_stake = old_manifest.get("stake")
        if old_deck and deck and str(old_deck) != deck:
            raise ValueError(
                f"cannot merge runs on deck {deck!r} into a bundle on deck {old_deck!r}"
            )
        if old_stake is not None and stake != int(old_stake):
            raise ValueError(
                f"cannot merge runs on stake {stake} into a bundle on stake {old_stake}"
            )
        deck = deck or str(old_deck or "")
        stake = int(old_stake) if old_stake is not None else stake

    out.mkdir(parents=True, exist_ok=True)
    models_dir = out / "models"
    runs_dir_out = out / "runs"
    if merge:
        new_run_ids = set(new_runs)
        for key, old_model in models.items():
            if key in new_keys:
                continue
            overlap = {
                str(run.get("run_id"))
                for run in old_model.get("runs") or []
                if isinstance(run, dict) and run.get("run_id") in new_run_ids
            }
            if overlap:
                raise ValueError(
                    f"run ids already published under model {key!r}: {sorted(overlap)[0]}"
                )
        models = {
            key: value for key, value in models.items() if key not in new_keys
        }
        for path in sorted(runs_dir_out.glob("*.json")) if runs_dir_out.is_dir() else []:
            try:
                data = _read_json(path)
            except (OSError, ValueError):
                continue
            if str(data.get("model_key")) in new_keys:
                path.unlink()
    else:
        models = {}
        for directory in (models_dir, runs_dir_out):
            if directory.is_dir():
                shutil.rmtree(directory)
        old_batches = []
    models.update(new_models)

    for run_id, record in sorted(new_runs.items()):
        text = _fit_run_record(record)
        assert_public(record, f"run {run_id}")
        path = runs_dir_out / f"{run_id}.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    for key, model in sorted(new_models.items()):
        _write_json(models_dir / f"{key}.json", model, f"model {key}")

    referenced: set[str] = set()
    for model in models.values():
        for run in model.get("runs") or []:
            if isinstance(run, dict) and run.get("run_id"):
                referenced.add(str(run["run_id"]))
    if runs_dir_out.is_dir():
        for path in sorted(runs_dir_out.glob("*.json")):
            if path.stem not in referenced:
                path.unlink()
    for run_id in referenced:
        if not (runs_dir_out / f"{run_id}.json").is_file():
            raise ValueError(f"model references a missing run record: {run_id}")

    ordered_models = sorted(
        models.values(), key=lambda item: (-float(item.get("score") or 0), str(item["key"]))
    )
    leaderboard = {
        "schema_version": LEADERBOARD_SCHEMA,
        "standard": STANDARD,
        "generated_at": stamp,
        "models": [_leaderboard_entry(model) for model in ordered_models],
    }
    batch = {
        "id": resolved_batch,
        "generated_at": stamp,
        "source_commit": commit,
        "models": sorted(new_keys),
        "runs": sorted(new_runs),
        "runs_total": len(new_runs),
        "runs_scored": sum(1 for record in new_runs.values() if record["scored"]),
    }
    batches = [
        old for old in old_batches
        if isinstance(old, dict) and old.get("id") != resolved_batch
    ]
    batches.append(batch)

    old_seeds = old_manifest.get("seeds") if isinstance(old_manifest, dict) else []
    old_clients = old_manifest.get("clients") if isinstance(old_manifest, dict) else []
    if not isinstance(old_seeds, list):
        old_seeds = []
    if not isinstance(old_clients, list):
        old_clients = []
    seeds = sorted(
        {str(seed) for seed in old_seeds}
        | {ref.seed for ref in refs if ref.seed}
    )
    all_clients = sorted({str(value) for value in old_clients} | set(clients))
    client = all_clients[0] if len(all_clients) == 1 else ("mixed" if all_clients else "unknown")
    manifest = {
        "schema_version": RESULTS_SCHEMA,
        "standard": STANDARD,
        "standard_name": STANDARD_NAME,
        "generated_at": stamp,
        "source_commit": commit,
        "seeds": seeds,
        "deck": deck,
        "stake": stake,
        "client": client,
        "clients": all_clients or [client],
        "groups": group_definitions(),
        "axes": axis_definitions(),
        "batches": batches,
    }
    _write_json(out / "leaderboard.json", leaderboard, "leaderboard")
    _write_json(out / "manifest.json", manifest, "manifest")

    return {
        "out": str(out),
        "batch_id": resolved_batch,
        "models": sorted(models),
        "published_models": sorted(new_keys),
        "runs_total": len(new_runs),
        "runs_scored": sum(1 for record in new_runs.values() if record["scored"]),
        "skipped": sorted(
            run_id for run_id, record in new_runs.items() if not record["scored"]
        ),
        "merged": merge,
        "generated_at": stamp,
    }
