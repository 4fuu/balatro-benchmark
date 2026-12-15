"""Validate a published results/v1 bundle.

Checks schema and required fields, referential integrity, score and count
consistency, and the public airlock. Exits 0 for a valid bundle; a missing
manifest is accepted unless ``--require-data`` is passed.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from decimal import ROUND_HALF_UP, Decimal
from math import fsum
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from balatro_bench.scoring import (  # noqa: E402
    GROUPS,
    GROUP_WEIGHTS,
    RADAR_KEYS,
    STANDARD,
    WEIGHTS,
)
from balatro_bench.scoring_v2 import (  # noqa: E402
    STANDARD as STANDARD_V2,
    STANDARD_NAME as STANDARD_NAME_V2,
    run_score as v2_run_score,
    summarize as v2_summarize,
)

RESULTS_SCHEMA = "balatro-bench/results/v1"
LEADERBOARD_SCHEMA = "balatro-bench/leaderboard/v1"
MODEL_SCHEMA = "balatro-bench/model/v1"
RUN_SCHEMA = "balatro-bench/run/v1"

MAX_RUN_BYTES = 512 * 1024
SCORE_TOLERANCE = 0.2

V2_SEQUENCE_COUNT = 5
V2_SEQUENCE_LENGTH = 20
V2_PANEL_SIZE = V2_SEQUENCE_COUNT * V2_SEQUENCE_LENGTH
V2_PREFIX_RUN_COUNTS = tuple(
    V2_SEQUENCE_LENGTH * count for count in range(1, V2_SEQUENCE_COUNT)
)
V2_SEED_RE = re.compile(r"^[A-Z0-9]{6}$")
V2_PI_VERSION = "1.10.0"
V2_THINKING = "max"
V2_DECK = "b_red"
V2_STAKE = 1
V2_CLIENT = "pi"
V2_ENDINGS = frozenset({"won", "game_over", "step_budget", "agent_exit"})
V2_DIAGNOSTIC_KEYS = frozenset(
    {
        "reach_counts",
        "final_boss_count",
        "early_failure_rate",
        "late_conversion",
        "floor_score",
        "sequence_scores",
        "history_scores",
    }
)

FORBIDDEN_KEYS = frozenset({"raw_events", "notes", "compose_log"})
FORBIDDEN_STRINGS = (
    "PRIVATE KEY",
    "sk-",
    "API_KEY",
    "agent-sessions.sqlite",
)
FORBIDDEN_FILES = frozenset({"compose.log", "notes.jsonl", "raw_events.jsonl"})

USAGE_KEYS = frozenset({"input", "output", "reasoning", "cache_read", "total"})
OPTIONAL_USAGE_KEYS = frozenset({"cache_write"})
RUN_OUTCOME_KEYS = frozenset(
    {
        "won",
        "ending",
        "max_ante",
        "depth",
        "rounds_played",
        "best_hand",
        "best_hand_type",
        "dollars",
        "tool_calls",
        "invalid_tool_calls",
        "wall_time_seconds",
    }
)
SUMMARY_KEYS = frozenset(
    {"run_id", "seed", "score", "depth", "won", "scored", "replay_verified"}
)
FINAL_BOARD_KEYS = frozenset({"jokers", "hand_levels", "vouchers", "dollars"})
TIMELINE_KEYS = frozenset(
    {
        "seq",
        "name",
        "ok",
        "ante",
        "round",
        "phase",
        "dollars",
        "score_total",
        "hand_type",
    }
)
TIMELINE_OPTIONAL_KEYS = frozenset(
    {
        "blind_key",
        "blind_name",
        "blind_target",
        "round_chips",
        "score_chips",
        "score_mult",
        "played",
        "hand",
        "jokers",
        "consumables",
        "shop",
        "tags",
    }
)
TIMELINE_CARD_KEYS = frozenset({"r", "s", "e", "ed", "sl", "d", "f"})
TIMELINE_RANKS = frozenset(
    {"A", "K", "Q", "J", "10", "9", "8", "7", "6", "5", "4", "3", "2", "?"}
)
TIMELINE_SUITS = frozenset({"S", "H", "C", "D", "?"})
TIMELINE_SHOP_KEYS = frozenset({"cards", "boosters", "vouchers"})
TIMELINE_SHOP_ITEM_KEYS = frozenset({"k", "n", "cost", "ed"})
MODEL_FIELDS = (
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
LEARNING_KEYS = frozenset(
    {"scored_count", "early_mean", "late_mean", "delta", "run_scores"}
)
LEARNING_RUN_KEYS = frozenset({"run_id", "seed", "score", "max_ante", "won"})
V2_MODEL_FIELDS = MODEL_FIELDS + (
    "diagnostics",
    "skipped",
    "runs",
    "learning",
    "batch_ids",
)
V2_LEADERBOARD_FIELDS = MODEL_FIELDS + ("diagnostics",)
V2_SUMMARY_OPTIONAL_KEYS = frozenset({"max_ante"})


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _half_up(value: float, places: int) -> float:
    quantum = Decimal(1).scaleb(-places)
    return float(Decimal(str(value)).quantize(quantum, rounding=ROUND_HALF_UP))


def _check(errors: list[str], condition: Any, message: str) -> None:
    if not condition:
        errors.append(message)


def _load_json(path: Path, errors: list[str]) -> dict[str, Any] | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        errors.append(f"{path}: missing")
        return None
    except (OSError, ValueError) as exc:
        errors.append(f"{path}: invalid JSON: {exc}")
        return None
    if not isinstance(data, dict):
        errors.append(f"{path}: expected a JSON object")
        return None
    return data


def _scan_privacy(value: Any, path: str, errors: list[str]) -> None:
    if isinstance(value, dict):
        for key, item in value.items():
            name = str(key)
            if name in FORBIDDEN_KEYS:
                errors.append(f"{path}.{name}: forbidden key")
            for needle in FORBIDDEN_STRINGS:
                if needle in name:
                    errors.append(f"{path}.{name}: forbidden string in key")
            _scan_privacy(item, f"{path}.{name}", errors)
    elif isinstance(value, list):
        for index, item in enumerate(value):
            _scan_privacy(item, f"{path}[{index}]", errors)
    elif isinstance(value, str):
        for needle in FORBIDDEN_STRINGS:
            if needle in value:
                errors.append(f"{path}: forbidden string {needle!r}")


def _check_usage(
    value: Any,
    path: str,
    errors: list[str],
    *,
    require_total: bool = False,
    require_positive: bool = False,
) -> None:
    if not isinstance(value, dict):
        errors.append(f"{path}: usage must be an object")
        return
    keys = set(value)
    _check(
        errors,
        USAGE_KEYS <= keys <= (USAGE_KEYS | OPTIONAL_USAGE_KEYS),
        f"{path}: usage keys must be {sorted(USAGE_KEYS)} plus optional {sorted(OPTIONAL_USAGE_KEYS)}",
    )
    for key, item in value.items():
        _check(
            errors,
            _is_int(item) and item >= 0,
            f"{path}.{key}: token count must be a non-negative integer",
        )
    if all(_is_int(value.get(key)) for key in USAGE_KEYS):
        cache_write = value.get("cache_write", 0)
        if _is_int(cache_write):
            expected = (
                value["input"]
                + value["output"]
                + value["cache_read"]
                + cache_write
            )
            if require_total:
                _check(
                    errors,
                    value["total"] == expected,
                    f"{path}.total must be input + output + cache_read + cache_write ({expected})",
                )
            if require_positive:
                _check(
                    errors,
                    value["total"] > 0,
                    f"{path}.total must be positive",
                )


def _check_manifest(
    manifest: Mapping[str, Any], errors: list[str], allow_empty: bool = False
) -> None:
    _check(errors, manifest.get("schema_version") == RESULTS_SCHEMA, "manifest: wrong schema_version")
    _check(errors, manifest.get("standard") == STANDARD, "manifest: wrong standard")
    _check(errors, isinstance(manifest.get("generated_at"), str), "manifest: generated_at missing")
    _check(errors, isinstance(manifest.get("source_commit"), str), "manifest: source_commit missing")
    _check(errors, isinstance(manifest.get("deck"), str), "manifest: deck missing")
    _check(errors, _is_int(manifest.get("stake")), "manifest: stake must be an integer")
    _check(errors, isinstance(manifest.get("client"), str), "manifest: client missing")
    seeds = manifest.get("seeds")
    _check(
        errors,
        isinstance(seeds, list) and all(isinstance(seed, str) for seed in seeds),
        "manifest: seeds must be a list of strings",
    )

    groups = manifest.get("groups")
    if not isinstance(groups, dict):
        errors.append("manifest: groups must be an object")
    else:
        _check(errors, set(groups) == set(GROUPS), "manifest: groups must match the v1 groups")
        for group, axes in GROUPS.items():
            entry = groups.get(group)
            if not isinstance(entry, dict):
                errors.append(f"manifest.groups.{group}: missing")
                continue
            _check(
                errors,
                _is_number(entry.get("weight"))
                and abs(float(entry["weight"]) - GROUP_WEIGHTS[group]) <= 1e-9,
                f"manifest.groups.{group}: wrong weight",
            )
            _check(
                errors,
                set(entry.get("axes") or []) == set(axes),
                f"manifest.groups.{group}: wrong axes",
            )
        total = sum(
            float(entry["weight"])
            for entry in groups.values()
            if isinstance(entry, dict) and _is_number(entry.get("weight"))
        )
        _check(errors, abs(total - 1.0) <= 1e-6, "manifest: group weights must sum to 1.00")

    axes = manifest.get("axes")
    if not isinstance(axes, dict):
        errors.append("manifest: axes must be an object")
    else:
        _check(errors, set(axes) == set(WEIGHTS), "manifest: axes must match the v1 axes")
        for axis, weight in WEIGHTS.items():
            entry = axes.get(axis)
            if not isinstance(entry, dict):
                errors.append(f"manifest.axes.{axis}: missing")
                continue
            _check(
                errors,
                _is_number(entry.get("weight")) and abs(float(entry["weight"]) - weight) <= 1e-9,
                f"manifest.axes.{axis}: wrong weight",
            )
            _check(errors, entry.get("group") in GROUPS, f"manifest.axes.{axis}: bad group")
            _check(errors, isinstance(entry.get("name"), str), f"manifest.axes.{axis}: name missing")
        total = sum(
            float(entry["weight"])
            for entry in axes.values()
            if isinstance(entry, dict) and _is_number(entry.get("weight"))
        )
        _check(errors, abs(total - 1.0) <= 1e-6, "manifest: axis weights must sum to 1.00")

    batches = manifest.get("batches")
    if not isinstance(batches, list) or (not batches and not allow_empty):
        errors.append("manifest: batches must be a non-empty list")
    elif batches:
        ids: set[str] = set()
        for index, batch in enumerate(batches):
            if not isinstance(batch, dict):
                errors.append(f"manifest.batches[{index}]: must be an object")
                continue
            batch_id = batch.get("id")
            _check(
                errors,
                isinstance(batch_id, str) and bool(batch_id),
                f"manifest.batches[{index}]: id missing",
            )
            if isinstance(batch_id, str):
                _check(errors, batch_id not in ids, f"manifest.batches[{index}]: duplicate id")
                ids.add(batch_id)
            _check(
                errors,
                isinstance(batch.get("generated_at"), str),
                f"manifest.batches[{index}]: generated_at missing",
            )
            _check(
                errors,
                isinstance(batch.get("models"), list)
                and all(isinstance(model, str) for model in batch["models"]),
                f"manifest.batches[{index}]: models must be a list of keys",
            )
            _check(
                errors,
                isinstance(batch.get("runs"), list)
                and all(isinstance(run, str) for run in batch["runs"]),
                f"manifest.batches[{index}]: runs must be a list of run ids",
            )


def _is_text(value: Any) -> bool:
    return isinstance(value, str) and bool(value)


def _check_timeline_optional(
    event: Mapping[str, Any], path: str, errors: list[str]
) -> None:
    for key in ("blind_key", "blind_name"):
        if key in event:
            _check(errors, _is_text(event[key]), f"{path}.{key} must be a non-empty string")
    for key in ("blind_target", "round_chips"):
        if key in event:
            _check(errors, _is_int(event[key]), f"{path}.{key} must be an integer")
    for key in ("score_chips", "score_mult"):
        if key in event:
            _check(errors, _is_number(event[key]), f"{path}.{key} must be a number")

    if "played" in event:
        played = event["played"]
        _check(
            errors,
            isinstance(played, list)
            and bool(played)
            and all(_is_text(label) for label in played),
            f"{path}.played must be a non-empty list of non-empty strings",
        )

    if "hand" in event:
        hand = event["hand"]
        if not isinstance(hand, list) or not hand:
            errors.append(f"{path}.hand must be a non-empty list of cards")
        else:
            for index, card in enumerate(hand):
                card_path = f"{path}.hand[{index}]"
                if not isinstance(card, dict):
                    errors.append(f"{card_path} must be an object")
                    continue
                _check(
                    errors,
                    set(card) <= TIMELINE_CARD_KEYS and {"r", "s"} <= set(card),
                    f"{card_path} has wrong keys",
                )
                _check(errors, card.get("r") in TIMELINE_RANKS, f"{card_path}.r is invalid")
                _check(errors, card.get("s") in TIMELINE_SUITS, f"{card_path}.s is invalid")
                for key in ("e", "ed", "sl"):
                    if key in card:
                        _check(errors, _is_text(card[key]), f"{card_path}.{key} is invalid")
                if "e" in card:
                    _check(errors, card["e"] != "c_base", f"{card_path}.e must not be c_base")
                for key in ("d", "f"):
                    if key in card:
                        _check(errors, card[key] is True, f"{card_path}.{key} must be true")

    if "jokers" in event:
        jokers = event["jokers"]
        if not isinstance(jokers, list) or not jokers:
            errors.append(f"{path}.jokers must be a non-empty list")
        else:
            for index, joker in enumerate(jokers):
                joker_path = f"{path}.jokers[{index}]"
                if not isinstance(joker, dict):
                    errors.append(f"{joker_path} must be an object")
                    continue
                _check(
                    errors,
                    set(joker) in ({"k", "n"}, {"k", "n", "ed"})
                    and _is_text(joker.get("k"))
                    and _is_text(joker.get("n")),
                    f"{joker_path} must carry k and n",
                )
                if "ed" in joker:
                    _check(errors, _is_text(joker["ed"]), f"{joker_path}.ed is invalid")

    if "consumables" in event:
        consumables = event["consumables"]
        if not isinstance(consumables, list) or not consumables:
            errors.append(f"{path}.consumables must be a non-empty list")
        else:
            for index, consumable in enumerate(consumables):
                item_path = f"{path}.consumables[{index}]"
                if not isinstance(consumable, dict):
                    errors.append(f"{item_path} must be an object")
                    continue
                _check(
                    errors,
                    set(consumable) == {"k", "n"}
                    and _is_text(consumable.get("k"))
                    and _is_text(consumable.get("n")),
                    f"{item_path} must carry k and n",
                )

    if "shop" in event:
        _check(
            errors,
            event.get("phase") == "shop",
            f"{path}.shop is only valid in the shop phase",
        )
        shop = event["shop"]
        if not isinstance(shop, dict) or not shop:
            errors.append(f"{path}.shop must be a non-empty object")
        else:
            _check(
                errors,
                set(shop) <= TIMELINE_SHOP_KEYS,
                f"{path}.shop has unknown keys",
            )
            for key in sorted(TIMELINE_SHOP_KEYS):
                if key not in shop:
                    continue
                offers = shop[key]
                if not isinstance(offers, list) or not offers:
                    errors.append(f"{path}.shop.{key} must be a non-empty list")
                    continue
                for index, offer in enumerate(offers):
                    item_path = f"{path}.shop.{key}[{index}]"
                    if not isinstance(offer, dict):
                        errors.append(f"{item_path} must be an object")
                        continue
                    _check(
                        errors,
                        set(offer) <= TIMELINE_SHOP_ITEM_KEYS
                        and {"k", "n"} <= set(offer)
                        and _is_text(offer.get("k"))
                        and _is_text(offer.get("n")),
                        f"{item_path} must carry k and n",
                    )
                    if "cost" in offer:
                        _check(errors, _is_int(offer["cost"]), f"{item_path}.cost is invalid")
                    if "ed" in offer:
                        _check(errors, _is_text(offer["ed"]), f"{item_path}.ed is invalid")

    if "tags" in event:
        tags = event["tags"]
        _check(
            errors,
            isinstance(tags, list) and bool(tags) and all(_is_text(tag) for tag in tags),
            f"{path}.tags must be a non-empty list of non-empty strings",
        )


def _check_run(
    run: Mapping[str, Any],
    summary: Mapping[str, Any],
    key: str,
    path: Path,
    errors: list[str],
    *,
    standard: str = STANDARD,
    v2: bool = False,
) -> None:
    _check(errors, run.get("schema_version") == RUN_SCHEMA, f"{path}: wrong schema_version")
    _check(errors, run.get("standard") == standard, f"{path}: wrong standard")
    _check(errors, run.get("run_id") == summary.get("run_id"), f"{path}: run_id mismatch")
    _check(errors, path.stem == run.get("run_id"), f"{path}: filename must match run_id")
    _check(errors, run.get("model_key") == key, f"{path}: model_key mismatch")
    _check(errors, isinstance(run.get("seed"), str), f"{path}: seed missing")
    _check(errors, isinstance(run.get("scored"), bool), f"{path}: scored must be boolean")
    _check(
        errors,
        isinstance(run.get("replay_verified"), bool),
        f"{path}: replay_verified must be boolean",
    )
    if run.get("scored") and not run.get("replay_verified"):
        errors.append(f"{path}: a scored run must be replay verified")
    if v2:
        _check(errors, run.get("scored") is True, f"{path}: a v2 run must be scored")
        _check(
            errors,
            run.get("replay_verified") is True,
            f"{path}: a v2 run must be replay verified",
        )

    outcome = run.get("outcome")
    if not isinstance(outcome, dict):
        errors.append(f"{path}: outcome must be an object")
    else:
        _check(errors, set(outcome) == RUN_OUTCOME_KEYS, f"{path}: outcome keys are incomplete")
        _check(errors, isinstance(outcome.get("won"), bool), f"{path}: outcome.won must be boolean")
        _check(errors, _is_int(outcome.get("max_ante")), f"{path}: outcome.max_ante")
        _check(errors, _is_int(outcome.get("depth")), f"{path}: outcome.depth")
        _check(errors, _is_int(outcome.get("rounds_played")), f"{path}: outcome.rounds_played")
        _check(errors, _is_int(outcome.get("best_hand")), f"{path}: outcome.best_hand")
        _check(errors, _is_int(outcome.get("dollars")), f"{path}: outcome.dollars")
        _check(errors, _is_int(outcome.get("tool_calls")), f"{path}: outcome.tool_calls")
        _check(
            errors,
            _is_int(outcome.get("invalid_tool_calls")),
            f"{path}: outcome.invalid_tool_calls",
        )
        _check(errors, _is_number(outcome.get("wall_time_seconds")), f"{path}: outcome.wall_time_seconds")
        if v2:
            ending = outcome.get("ending")
            _check(
                errors,
                isinstance(ending, str) and ending in V2_ENDINGS,
                f"{path}: outcome.ending must be one of {sorted(V2_ENDINGS)}",
            )
            if isinstance(ending, str):
                if outcome.get("won") is True:
                    _check(
                        errors,
                        ending == "won",
                        f"{path}: a won run must end with 'won'",
                    )
                elif outcome.get("won") is False:
                    _check(
                        errors,
                        ending in (V2_ENDINGS - {"won"}),
                        f"{path}: a non-win must not end with 'won'",
                    )
            if isinstance(outcome.get("won"), bool) and _is_int(outcome.get("max_ante")):
                expected_depth = 9 if outcome["won"] else int(outcome["max_ante"])
                _check(
                    errors,
                    outcome.get("depth") == expected_depth,
                    f"{path}: outcome.depth must be {expected_depth} for this outcome",
                )
            best_hand = outcome.get("best_hand")
            best_type = outcome.get("best_hand_type")
            if _is_int(best_hand):
                _check(errors, best_hand >= 0, f"{path}: outcome.best_hand must be non-negative")
                if best_hand > 0:
                    _check(
                        errors,
                        _is_text(best_type),
                        f"{path}: a positive best hand needs a non-empty best_hand_type",
                    )
                else:
                    _check(
                        errors,
                        best_type is None or _is_text(best_type),
                        f"{path}: a zero best hand needs a null or non-empty best_hand_type",
                    )
        else:
            _check(errors, outcome.get("ending") is None or isinstance(outcome.get("ending"), str), f"{path}: outcome.ending")
        _check(
            errors,
            outcome.get("depth") == summary.get("depth"),
            f"{path}: outcome.depth does not match the model summary",
        )
        _check(
            errors,
            outcome.get("won") == summary.get("won"),
            f"{path}: outcome.won does not match the model summary",
        )
        if "max_ante" in summary:
            _check(
                errors,
                outcome.get("max_ante") == summary.get("max_ante"),
                f"{path}: outcome.max_ante does not match the model summary",
            )

    _check_usage(
        run.get("usage"),
        f"{path}.usage",
        errors,
        require_total=v2,
        require_positive=v2,
    )

    final_board = run.get("final_board")
    if not isinstance(final_board, dict):
        errors.append(f"{path}: final_board must be an object")
    else:
        _check(
            errors,
            set(final_board) == FINAL_BOARD_KEYS,
            f"{path}: final_board keys are incomplete",
        )
        _check(errors, isinstance(final_board.get("jokers"), list), f"{path}: final_board.jokers")
        _check(
            errors,
            isinstance(final_board.get("hand_levels"), dict),
            f"{path}: final_board.hand_levels",
        )
        _check(errors, isinstance(final_board.get("vouchers"), list), f"{path}: final_board.vouchers")
        _check(errors, _is_int(final_board.get("dollars")), f"{path}: final_board.dollars")

    _check(errors, isinstance(run.get("build_changes"), list), f"{path}: build_changes")
    counts = run.get("tool_counts")
    _check(
        errors,
        isinstance(counts, dict) and all(_is_int(value) for value in counts.values()),
        f"{path}: tool_counts must map names to integers",
    )
    timeline = run.get("timeline")
    last_phase = None
    if not isinstance(timeline, list):
        errors.append(f"{path}: timeline must be a list")
    else:
        for index, event in enumerate(timeline):
            if not isinstance(event, dict):
                errors.append(f"{path}: timeline[{index}] must be an object")
                continue
            _check(
                errors,
                TIMELINE_KEYS <= set(event) <= (TIMELINE_KEYS | TIMELINE_OPTIONAL_KEYS),
                f"{path}: timeline[{index}] keys are incomplete or unknown",
            )
            _check(errors, _is_int(event.get("seq")), f"{path}: timeline[{index}].seq")
            _check(errors, isinstance(event.get("name"), str), f"{path}: timeline[{index}].name")
            _check(errors, isinstance(event.get("ok"), bool), f"{path}: timeline[{index}].ok")
            _check(errors, _is_int(event.get("ante")), f"{path}: timeline[{index}].ante")
            _check(errors, _is_int(event.get("round")), f"{path}: timeline[{index}].round")
            _check(errors, _is_int(event.get("dollars")), f"{path}: timeline[{index}].dollars")
            _check(
                errors,
                event.get("phase") is None or isinstance(event.get("phase"), str),
                f"{path}: timeline[{index}].phase",
            )
            if _is_text(event.get("phase")):
                last_phase = event["phase"]
            _check(
                errors,
                event.get("score_total") is None or _is_number(event.get("score_total")),
                f"{path}: timeline[{index}].score_total",
            )
            _check(
                errors,
                event.get("hand_type") is None or isinstance(event.get("hand_type"), str),
                f"{path}: timeline[{index}].hand_type",
            )
            _check_timeline_optional(event, f"{path}: timeline[{index}]", errors)

    if v2:
        _check(
            errors,
            "axes" in run and run.get("axes") is None,
            f"{path}: a v2 run must have an axes key set to null",
        )
        won = outcome.get("won") if isinstance(outcome, dict) else None
        max_ante = outcome.get("max_ante") if isinstance(outcome, dict) else None
        if won is True and last_phase == "game_over":
            errors.append(f"{path}: a won run cannot end in a 'game_over' replay state")
        if isinstance(won, bool) and _is_int(max_ante):
            expected = _half_up(v2_run_score(int(max_ante), won), 1)
            score = run.get("score")
            _check(
                errors,
                _is_number(score) and score == expected,
                f"{path}: score {score!r} does not match the v2 run score ({expected})",
            )
        _check(
            errors,
            _is_number(summary.get("score"))
            and _is_number(run.get("score"))
            and summary["score"] == run["score"],
            f"{path}: score does not match the model summary",
        )
    elif run.get("scored"):
        axes = run.get("axes")
        if not isinstance(axes, dict):
            errors.append(f"{path}: a scored run needs axes")
        else:
            _check(errors, set(axes) == set(WEIGHTS), f"{path}: axes must be the nine v1 axes")
            valid = all(
                _is_number(axes.get(axis)) and 0.0 <= float(axes[axis]) <= 1.0
                for axis in WEIGHTS
            )
            _check(errors, valid, f"{path}: axes must be numbers in [0, 1]")
            if valid:
                expected = round(
                    100 * sum(WEIGHTS[axis] * float(axes[axis]) for axis in WEIGHTS), 1
                )
                score = run.get("score")
                _check(
                    errors,
                    _is_number(score) and abs(float(score) - expected) <= SCORE_TOLERANCE,
                    f"{path}: score {score!r} does not match the weighted axes ({expected})",
                )
        _check(
            errors,
            _is_number(summary.get("score"))
            and _is_number(run.get("score"))
            and abs(float(summary["score"]) - float(run["score"])) <= 1e-9,
            f"{path}: score does not match the model summary",
        )
    else:
        _check(errors, run.get("score") is None, f"{path}: an unscored run must have score null")
        _check(errors, run.get("axes") is None, f"{path}: an unscored run must have axes null")
        _check(
            errors,
            run.get("replay_verified") is False,
            f"{path}: an unscored run must not be replay verified",
        )
        _check(errors, summary.get("score") is None, f"{path}: summary score must be null")


def _check_learning(
    learning: Any,
    scored: Sequence[Mapping[str, Any]],
    path: str,
    errors: list[str],
) -> None:
    if not isinstance(learning, dict):
        errors.append(f"{path}: learning must be an object")
        return
    _check(errors, set(learning) == LEARNING_KEYS, f"{path}: learning has wrong keys")
    count = learning.get("scored_count")
    _check(errors, _is_int(count), f"{path}: learning.scored_count must be an integer")
    _check(
        errors,
        _is_int(count) and count == len(scored),
        f"{path}: learning.scored_count does not match the scored runs",
    )
    entries = learning.get("run_scores")
    if not isinstance(entries, list):
        errors.append(f"{path}: learning.run_scores must be a list")
        return
    _check(
        errors,
        len(entries) == len(scored),
        f"{path}: learning.run_scores does not match the scored runs",
    )
    ordered = sorted(scored, key=lambda item: str(item.get("run_id") or ""))
    scores: list[float] = []
    for index, (entry, summary) in enumerate(zip(entries, ordered)):
        if not isinstance(entry, dict):
            errors.append(f"{path}: learning.run_scores[{index}] must be an object")
            continue
        _check(
            errors,
            set(entry) == LEARNING_RUN_KEYS,
            f"{path}: learning.run_scores[{index}] has wrong keys",
        )
        _check(
            errors,
            entry.get("run_id") == summary.get("run_id"),
            f"{path}: learning.run_scores[{index}] is out of chronological order",
        )
        _check(
            errors,
            entry.get("seed") == summary.get("seed"),
            f"{path}: learning.run_scores[{index}].seed does not match the run summary",
        )
        _check(
            errors,
            isinstance(entry.get("won"), bool) and entry.get("won") == summary.get("won"),
            f"{path}: learning.run_scores[{index}].won does not match the run summary",
        )
        _check(
            errors,
            _is_int(entry.get("max_ante")) and int(entry["max_ante"]) >= 0,
            f"{path}: learning.run_scores[{index}].max_ante must be a non-negative integer",
        )
        summary_score = summary.get("score")
        entry_score = entry.get("score")
        if _is_number(summary_score) and _is_number(entry_score):
            _check(
                errors,
                abs(float(entry_score) - float(summary_score)) <= 1e-9,
                f"{path}: learning.run_scores[{index}].score does not match the run summary",
            )
            scores.append(float(entry_score))
    if len(scores) != len(scored):
        return
    if not scores:
        early = late = 0.0
    elif len(scores) == 1:
        early = late = round(scores[0], 1)
    else:
        mid = len(scores) // 2
        early = round(sum(scores[:mid]) / mid, 1)
        late = round(sum(scores[mid:]) / (len(scores) - mid), 1)
    for name, expected in (
        ("early_mean", early),
        ("late_mean", late),
        ("delta", round(late - early, 1)),
    ):
        actual = learning.get(name)
        _check(
            errors,
            _is_number(actual) and abs(float(actual) - expected) <= 0.05,
            f"{path}: learning.{name} {actual!r} does not match the run scores ({expected})",
        )


def _check_model(
    entry: Mapping[str, Any],
    bundle: Path,
    errors: list[str],
) -> tuple[dict[str, Any] | None, set[str]]:
    key = entry.get("key")
    if not isinstance(key, str) or not key:
        errors.append("leaderboard: model key missing")
        return None, set()
    if "/" in key or "\\" in key or key in (".", ".."):
        errors.append(f"leaderboard: unsafe model key {key!r}")
        return None, set()
    for field in MODEL_FIELDS:
        _check(errors, field in entry, f"leaderboard.{key}: missing {field}")
    _check(errors, isinstance(entry.get("name"), str), f"leaderboard.{key}: name")
    _check(errors, isinstance(entry.get("provider"), str), f"leaderboard.{key}: provider")
    _check(errors, isinstance(entry.get("model_id"), str), f"leaderboard.{key}: model_id")
    _check(errors, _is_number(entry.get("score")), f"leaderboard.{key}: score")
    _check_usage(entry.get("usage"), f"leaderboard.{key}.usage", errors)
    group_scores = entry.get("group_scores")
    _check(
        errors,
        isinstance(group_scores, dict) and set(group_scores) == set(GROUPS),
        f"leaderboard.{key}: group_scores must cover outcome, strategy, execution",
    )

    path = bundle / "models" / f"{key}.json"
    model = _load_json(path, errors)
    if model is None:
        return None, set()
    _check(errors, model.get("schema_version") == MODEL_SCHEMA, f"{path}: wrong schema_version")
    _check(errors, model.get("standard") == STANDARD, f"{path}: wrong standard")
    _check(errors, model.get("key") == key, f"{path}: key mismatch")
    for field in MODEL_FIELDS:
        if field in entry:
            _check(
                errors,
                model.get(field) == entry.get(field),
                f"{path}: {field} does not match the leaderboard",
            )

    axes_mean = model.get("axes_mean")
    if not isinstance(axes_mean, dict):
        errors.append(f"{path}: axes_mean must be an object")
    else:
        _check(errors, set(axes_mean) == set(WEIGHTS), f"{path}: axes_mean must have nine v1 axes")
        valid = all(
            _is_number(axes_mean.get(axis)) and 0.0 <= float(axes_mean[axis]) <= 1.0
            for axis in WEIGHTS
        )
        _check(errors, valid, f"{path}: axes_mean must be numbers in [0, 1]")
        if valid and isinstance(group_scores, dict):
            for group, axes in GROUPS.items():
                expected = round(
                    100
                    * sum(WEIGHTS[axis] * float(axes_mean[axis]) for axis in axes),
                    1,
                )
                actual = group_scores.get(group)
                _check(
                    errors,
                    _is_number(actual) and abs(float(actual) - expected) <= SCORE_TOLERANCE,
                    f"{path}: group_scores.{group} {actual!r} does not match axes_mean ({expected})",
                )

    radar = model.get("radar")
    if not isinstance(radar, dict):
        errors.append(f"{path}: radar must be an object")
    else:
        _check(errors, set(radar) == set(RADAR_KEYS), f"{path}: radar must have six v1 keys")
        _check(
            errors,
            all(_is_number(value) and 0.0 <= float(value) <= 1.0 for value in radar.values()),
            f"{path}: radar values must be numbers in [0, 1]",
        )

    summaries = model.get("runs")
    if not isinstance(summaries, list):
        errors.append(f"{path}: runs must be a list")
        return model, set()
    run_ids: set[str] = set()
    for index, summary in enumerate(summaries):
        if not isinstance(summary, dict):
            errors.append(f"{path}: runs[{index}] must be an object")
            continue
        _check(errors, set(summary) == SUMMARY_KEYS, f"{path}: runs[{index}] has wrong keys")
        run_id = summary.get("run_id")
        if not isinstance(run_id, str) or not run_id:
            errors.append(f"{path}: runs[{index}] has no run_id")
            continue
        if "/" in run_id or "\\" in run_id or run_id in (".", ".."):
            errors.append(f"{path}: unsafe run id {run_id!r}")
            continue
        _check(errors, run_id not in run_ids, f"{path}: duplicate run {run_id}")
        run_ids.add(run_id)
        _check(errors, isinstance(summary.get("seed"), str), f"{path}: runs[{index}].seed")
        _check(errors, isinstance(summary.get("scored"), bool), f"{path}: runs[{index}].scored")
        _check(
            errors,
            isinstance(summary.get("replay_verified"), bool),
            f"{path}: runs[{index}].replay_verified",
        )
        _check(errors, _is_int(summary.get("depth")), f"{path}: runs[{index}].depth")
        _check(errors, isinstance(summary.get("won"), bool), f"{path}: runs[{index}].won")
        if summary.get("scored"):
            _check(errors, _is_number(summary.get("score")), f"{path}: runs[{index}].score")
        else:
            _check(errors, summary.get("score") is None, f"{path}: unscored runs need null score")

        run_path = bundle / "runs" / f"{run_id}.json"
        run = _load_json(run_path, errors)
        if run is not None:
            _scan_privacy(run, f"runs/{run_id}.json", errors)
            _check_run(run, summary, key, run_path, errors)
            try:
                size = run_path.stat().st_size
            except OSError:
                size = 0
            _check(
                errors,
                size <= MAX_RUN_BYTES,
                f"{run_path}: run record is {size} bytes (limit {MAX_RUN_BYTES})",
            )

    _check(
        errors,
        model.get("runs_total") == len(summaries),
        f"{path}: runs_total does not match the run list",
    )
    scored = [summary for summary in summaries if summary.get("scored") is True]
    _check(
        errors,
        model.get("runs_scored") == len(scored),
        f"{path}: runs_scored does not match the run list",
    )
    _check(
        errors,
        model.get("wins") == sum(1 for summary in scored if summary.get("won") is True),
        f"{path}: wins does not match the scored runs",
    )
    skipped = sorted(
        str(summary.get("run_id")) for summary in summaries if not summary.get("scored")
    )
    _check(errors, model.get("skipped") == skipped, f"{path}: skipped does not match unscored runs")

    learning = model.get("learning")
    if learning is None:
        _check(
            errors,
            not scored,
            f"{path}: a model with scored runs needs a learning block",
        )
    else:
        _check_learning(learning, scored, path, errors)

    if scored:
        complete = all(
            _is_number(summary.get("score")) and _is_int(summary.get("depth"))
            for summary in scored
        )
        if complete:
            scores = [float(summary["score"]) for summary in scored]
            expected = round(sum(scores) / len(scores), 1)
            actual = model.get("score")
            _check(
                errors,
                _is_number(actual) and abs(float(actual) - expected) <= SCORE_TOLERANCE,
                f"{path}: model score {actual!r} does not match run scores ({expected})",
            )
    return model, run_ids


def _check_bundle_layout(
    bundle: Path,
    leaderboard_keys: set[str],
    referenced_runs: set[str],
    allow_empty: bool,
    errors: list[str],
    *,
    allow_batches: bool = False,
) -> None:
    models_dir = bundle / "models"
    model_files: set[str] = set()
    if models_dir.is_dir():
        for path in models_dir.iterdir():
            if not path.is_file() or path.suffix != ".json":
                errors.append(f"{path}: unexpected file in models/")
                continue
            model_files.add(path.stem)
    elif leaderboard_keys or not allow_empty:
        errors.append(f"{models_dir}: missing directory")
    for key in sorted(leaderboard_keys - model_files):
        errors.append(f"{models_dir / (key + '.json')}: missing model record")
    for key in sorted(model_files - leaderboard_keys):
        errors.append(f"{models_dir / (key + '.json')}: orphan model record")

    runs_dir = bundle / "runs"
    run_files: set[str] = set()
    if runs_dir.is_dir():
        for path in runs_dir.iterdir():
            if not path.is_file() or path.suffix != ".json":
                errors.append(f"{path}: unexpected file in runs/")
                continue
            run_files.add(path.stem)
    elif referenced_runs or not allow_empty:
        errors.append(f"{runs_dir}: missing directory")
    for run_id in sorted(referenced_runs - run_files):
        errors.append(f"{runs_dir / (run_id + '.json')}: missing run record")
    for run_id in sorted(run_files - referenced_runs):
        errors.append(f"{runs_dir / (run_id + '.json')}: orphan run record")

    for path in bundle.rglob("*"):
        relative = path.relative_to(bundle)
        parts = relative.parts
        if allow_batches and parts[0] == "batches":
            continue
        if "workspace" in parts:
            errors.append(f"{bundle}: workspace contents must not be published")
            continue
        if path.is_dir():
            if len(parts) == 1 and parts[0] in {"models", "runs"}:
                continue
            errors.append(f"{path}: unexpected directory in bundle")
            continue
        if path.name == "compose.log" or path.name in FORBIDDEN_FILES:
            errors.append(f"{path}: forbidden file")
            continue
        if path.suffix.lower() in (".sqlite", ".db"):
            errors.append(f"{path}: forbidden database file")
            continue
        if len(parts) >= 2 and parts[0] in {"models", "runs"}:
            continue
        if len(parts) == 1 and parts[0] in {"manifest.json", "leaderboard.json"}:
            continue
        errors.append(f"{path}: unexpected file in bundle")


def _check_diagnostics(
    value: Any,
    path: str,
    errors: list[str],
    *,
    run_count: int = V2_PANEL_SIZE,
) -> None:
    if not isinstance(value, dict):
        errors.append(f"{path}: diagnostics must be an object")
        return
    _check(errors, set(value) == V2_DIAGNOSTIC_KEYS, f"{path}: diagnostics has wrong keys")
    reach = value.get("reach_counts")
    _check(
        errors,
        isinstance(reach, list) and len(reach) == 8 and all(_is_int(item) for item in reach),
        f"{path}.reach_counts must be eight integers",
    )
    _check(errors, _is_int(value.get("final_boss_count")), f"{path}.final_boss_count must be an integer")
    _check(
        errors,
        _is_number(value.get("early_failure_rate")),
        f"{path}.early_failure_rate must be a number",
    )
    _check(
        errors,
        value.get("late_conversion") is None or _is_number(value.get("late_conversion")),
        f"{path}.late_conversion must be null or a number",
    )
    _check(errors, _is_number(value.get("floor_score")), f"{path}.floor_score must be a number")
    for key, length in (
        ("sequence_scores", run_count // V2_SEQUENCE_LENGTH),
        ("history_scores", 4),
    ):
        items = value.get(key)
        _check(
            errors,
            isinstance(items, list) and len(items) == length and all(_is_number(item) for item in items),
            f"{path}.{key} must be {length} numbers",
        )


def _check_learning_v2(
    learning: Any,
    summaries: Sequence[Any],
    records: Sequence[Mapping[str, Any] | None],
    path: str,
    errors: list[str],
) -> None:
    if not isinstance(learning, dict):
        errors.append(f"{path}: learning must be an object")
        return
    _check(errors, set(learning) == LEARNING_KEYS, f"{path}: learning has wrong keys")
    panel_count = len(summaries)
    count = learning.get("scored_count")
    _check(
        errors,
        _is_int(count) and panel_count > 0 and count == panel_count,
        f"{path}: learning.scored_count must be {panel_count}",
    )
    entries = learning.get("run_scores")
    if not isinstance(entries, list):
        errors.append(f"{path}: learning.run_scores must be a list")
        return
    _check(
        errors,
        len(entries) == panel_count,
        f"{path}: learning.run_scores does not match the run list",
    )

    raw_scores: list[float] = []
    complete = panel_count > 0 and len(records) == panel_count and len(summaries) == panel_count
    for index, entry in enumerate(entries):
        if not isinstance(entry, dict):
            errors.append(f"{path}: learning.run_scores[{index}] must be an object")
            complete = False
            continue
        _check(
            errors,
            set(entry) == LEARNING_RUN_KEYS,
            f"{path}: learning.run_scores[{index}] has wrong keys",
        )
        if index >= len(summaries):
            continue
        summary = summaries[index]
        if not isinstance(summary, dict):
            errors.append(f"{path}: learning.run_scores[{index}] summary must be an object")
            complete = False
            continue
        record = records[index] if index < len(records) else None
        if not isinstance(record, dict):
            complete = False
        _check(
            errors,
            entry.get("run_id") == summary.get("run_id"),
            f"{path}: learning.run_scores[{index}] is out of panel order",
        )
        _check(
            errors,
            entry.get("seed") == summary.get("seed"),
            f"{path}: learning.run_scores[{index}].seed does not match the run summary",
        )
        _check(
            errors,
            isinstance(entry.get("won"), bool) and entry.get("won") == summary.get("won"),
            f"{path}: learning.run_scores[{index}].won does not match the run summary",
        )
        _check(
            errors,
            _is_int(entry.get("max_ante")),
            f"{path}: learning.run_scores[{index}].max_ante must be an integer",
        )
        if "max_ante" in summary:
            _check(
                errors,
                entry.get("max_ante") == summary.get("max_ante"),
                f"{path}: learning.run_scores[{index}].max_ante does not match the run summary",
            )
        outcome = record.get("outcome") if isinstance(record, dict) else None
        if isinstance(outcome, dict):
            _check(
                errors,
                entry.get("max_ante") == outcome.get("max_ante")
                and entry.get("won") == outcome.get("won"),
                f"{path}: learning.run_scores[{index}] does not match the run outcome",
            )
            if isinstance(outcome.get("won"), bool) and _is_int(outcome.get("max_ante")):
                raw_scores.append(
                    v2_run_score(int(outcome["max_ante"]), outcome["won"])
                )
            else:
                complete = False
        else:
            complete = False
        summary_score = summary.get("score")
        entry_score = entry.get("score")
        _check(
            errors,
            _is_number(summary_score)
            and _is_number(entry_score)
            and entry_score == summary_score,
            f"{path}: learning.run_scores[{index}].score does not match the run summary",
        )

    if not complete or len(raw_scores) != panel_count:
        return
    mid = panel_count // 2
    if mid == 0:
        early_raw = late_raw = raw_scores[0]
    else:
        early_raw = fsum(raw_scores[:mid]) / mid
        late_raw = fsum(raw_scores[mid:]) / (panel_count - mid)
    expected_means = {
        "early_mean": _half_up(early_raw, 1),
        "late_mean": _half_up(late_raw, 1),
        "delta": _half_up(late_raw - early_raw, 1),
    }
    for name, expected in expected_means.items():
        actual = learning.get(name)
        _check(
            errors,
            _is_number(actual) and actual == expected,
            f"{path}: learning.{name} {actual!r} does not match the unrounded run scores ({expected})",
        )


def _sum_usage(records: Sequence[Mapping[str, Any] | None]) -> dict[str, int] | None:
    totals = {
        "input": 0,
        "output": 0,
        "reasoning": 0,
        "cache_read": 0,
        "cache_write": 0,
    }
    for record in records:
        if not isinstance(record, dict):
            return None
        usage = record.get("usage")
        if not isinstance(usage, dict):
            return None
        for key in totals:
            value = usage.get(key, 0)
            if not _is_int(value):
                return None
            totals[key] += value
    totals["total"] = (
        totals["input"] + totals["output"] + totals["cache_read"] + totals["cache_write"]
    )
    return totals


def _check_v2_panel_count(
    entry: Mapping[str, Any],
    model: Mapping[str, Any],
    run_count: int,
    path: str,
    errors: list[str],
) -> None:
    if run_count == V2_PANEL_SIZE:
        _check(
            errors,
            "provisional" not in entry and "provisional" not in model,
            f"{path}: a full {V2_PANEL_SIZE}-run panel must omit provisional",
        )
        return
    if run_count in V2_PREFIX_RUN_COUNTS:
        _check(
            errors,
            entry.get("provisional") is True and model.get("provisional") is True,
            f"{path}: a {run_count}-run partial panel must be explicitly marked provisional: true in the model and leaderboard",
        )
        return
    prefix_text = ", ".join(str(count) for count in V2_PREFIX_RUN_COUNTS)
    errors.append(
        f"{path}: runs must carry all {V2_PANEL_SIZE} panel runs or a complete-sequence prefix of {prefix_text} runs"
    )


def _check_model_v2(
    entry: Mapping[str, Any],
    bundle: Path,
    batch_id: str | None,
    panel_seeds: Sequence[str] | None,
    errors: list[str],
) -> tuple[dict[str, Any] | None, set[str]]:
    key = entry.get("key")
    if not isinstance(key, str) or not key:
        errors.append("leaderboard: model key missing")
        return None, set()
    if "/" in key or "\\" in key or key in (".", ".."):
        errors.append(f"leaderboard: unsafe model key {key!r}")
        return None, set()
    for field in V2_LEADERBOARD_FIELDS:
        _check(errors, field in entry, f"leaderboard.{key}: missing {field}")
    for field in ("name", "provider", "model_id"):
        _check(errors, isinstance(entry.get(field), str), f"leaderboard.{key}: {field}")
    _check(errors, _is_number(entry.get("score")), f"leaderboard.{key}: score")
    _check_usage(entry.get("usage"), f"leaderboard.{key}.usage", errors, require_total=True, require_positive=True)
    _check(errors, entry.get("group_scores") == {}, f"leaderboard.{key}: group_scores must be empty for v2")

    path = bundle / "models" / f"{key}.json"
    model = _load_json(path, errors)
    if model is None:
        return None, set()
    _check(errors, model.get("schema_version") == MODEL_SCHEMA, f"{path}: wrong schema_version")
    _check(errors, model.get("standard") == STANDARD_V2, f"{path}: wrong standard")
    _check(errors, model.get("key") == key, f"{path}: key mismatch")
    for field in V2_MODEL_FIELDS:
        _check(errors, field in model, f"{path}: missing {field}")
    for field in V2_LEADERBOARD_FIELDS:
        _check(errors, model.get(field) == entry.get(field), f"{path}: {field} does not match the leaderboard")
    _check_usage(model.get("usage"), f"{path}.usage", errors, require_total=True, require_positive=True)
    _check(errors, model.get("group_scores") == {}, f"{path}: group_scores must be empty for v2")
    _check(errors, model.get("axes_mean") == {}, f"{path}: axes_mean must be empty for v2")
    radar = model.get("radar")
    if not isinstance(radar, dict):
        errors.append(f"{path}: radar must be an object")
    else:
        _check(errors, set(radar) == set(RADAR_KEYS), f"{path}: radar must have six v1 keys")
        _check(errors, all(_is_number(value) and 0.0 <= float(value) <= 1.0 for value in radar.values()), f"{path}: radar values must be numbers in [0, 1]")
    _check(errors, model.get("skipped") == [], f"{path}: skipped must be empty")
    batch_ids = model.get("batch_ids")
    _check(errors, isinstance(batch_ids, list) and all(isinstance(item, str) for item in batch_ids), f"{path}: batch_ids must be a list of strings")
    if batch_id is not None:
        _check(errors, batch_ids == [batch_id], f"{path}: batch_ids must be [{batch_id!r}]")

    summaries = model.get("runs")
    if not isinstance(summaries, list):
        errors.append(f"{path}: runs must be a list")
        return model, set()
    run_count = len(summaries)
    _check_v2_panel_count(entry, model, run_count, str(path), errors)
    _check_diagnostics(
        entry.get("diagnostics"),
        f"leaderboard.{key}.diagnostics",
        errors,
        run_count=run_count,
    )
    _check_diagnostics(
        model.get("diagnostics"),
        f"{path}.diagnostics",
        errors,
        run_count=run_count,
    )
    run_ids: set[str] = set()
    records: list[dict[str, Any] | None] = []
    for index, summary in enumerate(summaries):
        if not isinstance(summary, dict):
            errors.append(f"{path}: runs[{index}] must be an object")
            records.append(None)
            continue
        _check(errors, SUMMARY_KEYS <= set(summary) <= (SUMMARY_KEYS | V2_SUMMARY_OPTIONAL_KEYS), f"{path}: runs[{index}] keys are incomplete or unknown")
        run_id = summary.get("run_id")
        if not isinstance(run_id, str) or not run_id or "/" in run_id or "\\" in run_id or run_id in (".", ".."):
            errors.append(f"{path}: runs[{index}] has an unsafe run_id")
            records.append(None)
            continue
        _check(errors, run_id not in run_ids, f"{path}: duplicate run {run_id}")
        run_ids.add(run_id)
        seed = summary.get("seed")
        _check(errors, isinstance(seed, str), f"{path}: runs[{index}].seed")
        if panel_seeds is not None and index < len(panel_seeds):
            _check(errors, seed == panel_seeds[index], f"{path}: runs[{index}] is out of panel order")
        _check(errors, summary.get("scored") is True, f"{path}: runs[{index}] is not scored")
        _check(errors, summary.get("replay_verified") is True, f"{path}: runs[{index}] is not replay verified")
        _check(errors, _is_number(summary.get("score")), f"{path}: runs[{index}].score")
        _check(errors, _is_int(summary.get("depth")), f"{path}: runs[{index}].depth")
        _check(errors, isinstance(summary.get("won"), bool), f"{path}: runs[{index}].won")
        if "max_ante" in summary:
            _check(errors, _is_int(summary.get("max_ante")), f"{path}: runs[{index}].max_ante")

        run_path = bundle / "runs" / f"{run_id}.json"
        run = _load_json(run_path, errors)
        records.append(run)
        if run is None:
            continue
        _scan_privacy(run, f"runs/{run_id}.json", errors)
        _check_run(run, summary, key, run_path, errors, standard=STANDARD_V2, v2=True)
        _check(errors, run.get("seed") == seed, f"{path}: runs[{index}].seed does not match the run record")
        try:
            size = run_path.stat().st_size
        except OSError:
            size = 0
        _check(errors, size <= MAX_RUN_BYTES, f"{run_path}: run record is {size} bytes (limit {MAX_RUN_BYTES})")

    _check_learning_v2(model.get("learning"), summaries, records, path, errors)
    _check(errors, _is_int(model.get("runs_total")) and model.get("runs_total") == run_count, f"{path}: runs_total must be {run_count}")
    _check(errors, _is_int(model.get("runs_scored")) and model.get("runs_scored") == run_count, f"{path}: runs_scored must be {run_count}")

    complete = run_count > 0 and len(records) == run_count and all(
        isinstance(record, dict)
        and isinstance(record.get("outcome"), dict)
        and isinstance(record["outcome"].get("won"), bool)
        and _is_int(record["outcome"].get("max_ante"))
        and _is_int(record["outcome"].get("depth"))
        and _is_int(record["outcome"].get("best_hand"))
        and _is_int(record["outcome"].get("tool_calls"))
        and _is_int(record["outcome"].get("invalid_tool_calls"))
        and _is_number(record["outcome"].get("wall_time_seconds"))
        for record in records
    )
    usage_total = _sum_usage(records)
    if usage_total is not None:
        for name, expected in usage_total.items():
            actual = model.get("usage", {}).get(name) if isinstance(model.get("usage"), dict) else None
            _check(errors, actual == expected, f"{path}: usage.{name} does not match the run usage ({expected})")
    if not complete:
        errors.append(f"{path}: cannot recompute counts from incomplete run records")
        return model, run_ids

    outcomes = [record["outcome"] for record in records if isinstance(record, dict)]
    wins = sum(1 for outcome in outcomes if outcome["won"])
    mean_ante = round(sum(8 if outcome["won"] else min(8, int(outcome["max_ante"])) for outcome in outcomes) / run_count, 3)
    tool_calls = sum(int(outcome["tool_calls"]) for outcome in outcomes)
    invalid_calls = sum(int(outcome["invalid_tool_calls"]) for outcome in outcomes)
    expected_counts = {
        "wins": wins,
        "win_rate": round(wins / run_count, 4),
        "max_ante": max(int(outcome["max_ante"]) for outcome in outcomes),
        "worst_depth": min(int(outcome["depth"]) for outcome in outcomes),
        "best_hand": max(int(outcome["best_hand"]) for outcome in outcomes),
        "invalid_rate": round(invalid_calls / tool_calls, 4) if tool_calls else 0.0,
        "wall_time_seconds": round(sum(float(outcome["wall_time_seconds"]) for outcome in outcomes), 3),
    }
    int_counts = {"wins", "max_ante", "worst_depth", "best_hand"}
    for field, expected in expected_counts.items():
        actual = model.get(field)
        valid_type = _is_int(actual) if field in int_counts else _is_number(actual)
        _check(errors, valid_type and actual == expected, f"{path}: {field} does not match the runs")
    _check(
        errors,
        _is_number(model.get("mean_ante")) and model.get("mean_ante") == mean_ante,
        f"{path}: mean_ante {model.get('mean_ante')!r} does not match the capped runs ({mean_ante})",
    )
    best_hand = expected_counts["best_hand"]
    best_types = sorted({outcome.get("best_hand_type") for outcome in outcomes if outcome["best_hand"] == best_hand and isinstance(outcome.get("best_hand_type"), str)})
    aggregate_type = model.get("best_hand_type")
    if best_hand > 0:
        _check(errors, _is_text(aggregate_type) and aggregate_type in best_types, f"{path}: best_hand_type does not match the best run")
    else:
        _check(
            errors,
            aggregate_type is None or (_is_text(aggregate_type) and aggregate_type in best_types),
            f"{path}: best_hand_type must be null or match a zero-score run",
        )

    try:
        aggregate = v2_summarize([record for record in records if isinstance(record, dict)], sequence_length=V2_SEQUENCE_LENGTH)
    except ValueError as exc:
        errors.append(f"{path}: cannot summarize the runs: {exc}")
        return model, run_ids
    _check(errors, model.get("score") == aggregate["score"], f"{path}: score does not match scoring_v2.summarize ({aggregate['score']})")
    _check(errors, model.get("diagnostics") == aggregate["diagnostics"], f"{path}: diagnostics do not match scoring_v2.summarize")
    return model, run_ids


def _check_manifest_v2(
    manifest: Mapping[str, Any], errors: list[str], allow_empty: bool = False
) -> list[str] | None:
    for field, expected, message in (
        ("schema_version", RESULTS_SCHEMA, "wrong schema_version"),
        ("standard", STANDARD_V2, "wrong standard"),
        ("standard_name", STANDARD_NAME_V2, "wrong standard_name"),
        ("deck", V2_DECK, f"deck must be {V2_DECK!r}"),
        ("stake", V2_STAKE, f"stake must be {V2_STAKE}"),
        ("client", V2_CLIENT, f"client must be {V2_CLIENT!r}"),
        ("clients", [V2_CLIENT], f"clients must be [{V2_CLIENT!r}]"),
        ("pi_version", V2_PI_VERSION, f"pi_version must be {V2_PI_VERSION!r}"),
        ("thinking", V2_THINKING, f"thinking must be {V2_THINKING!r}"),
        ("groups", {}, "groups must be empty for v2"),
        ("axes", {}, "axes must be empty for v2"),
    ):
        _check(errors, manifest.get(field) == expected, f"manifest: {message}")
    _check(errors, _is_int(manifest.get("stake")), "manifest: stake must be an integer")
    _check(errors, isinstance(manifest.get("generated_at"), str), "manifest: generated_at missing")
    _check(errors, isinstance(manifest.get("source_commit"), str), "manifest: source_commit missing")
    _check(errors, "max_steps" in manifest and manifest.get("max_steps") is None, "manifest: max_steps must be null")
    _check(errors, manifest.get("history") is True, "manifest: history must be true")

    sequences = manifest.get("sequences")
    shaped = (
        isinstance(sequences, list)
        and len(sequences) == V2_SEQUENCE_COUNT
        and all(
            isinstance(sequence, list) and len(sequence) == V2_SEQUENCE_LENGTH
            for sequence in sequences
        )
    )
    _check(
        errors,
        shaped,
        f"manifest: sequences must be {V2_SEQUENCE_COUNT} arrays of {V2_SEQUENCE_LENGTH} seeds",
    )
    panel: list[str] | None = None
    if shaped:
        candidate = [seed for sequence in sequences for seed in sequence]
        valid_seeds = all(
            isinstance(seed, str) and bool(V2_SEED_RE.fullmatch(seed)) for seed in candidate
        )
        _check(
            errors,
            valid_seeds,
            "manifest.sequences: seeds must be six uppercase alphanumeric characters",
        )
        if valid_seeds:
            panel = candidate
            _check(
                errors,
                len(set(panel)) == V2_PANEL_SIZE,
                "manifest: panel seeds must be distinct",
            )
    _check(
        errors,
        panel is not None and manifest.get("seeds") == panel,
        "manifest: seeds must be the flattened sequences in panel order",
    )

    batches = manifest.get("batches")
    if not isinstance(batches, list) or len(batches) != 1:
        errors.append("manifest: v2 batches must contain exactly one batch")
        return panel
    batch = batches[0]
    if not isinstance(batch, dict):
        errors.append("manifest.batches[0]: must be an object")
        return panel
    for field in (
        "id",
        "generated_at",
        "source_commit",
        "models",
        "runs",
        "runs_total",
        "runs_scored",
    ):
        _check(errors, field in batch, f"manifest.batches[0]: missing {field}")
    _check(
        errors,
        isinstance(batch.get("id"), str) and bool(batch.get("id")),
        "manifest.batches[0]: id missing",
    )
    _check(errors, isinstance(batch.get("generated_at"), str), "manifest.batches[0]: generated_at")
    _check(errors, isinstance(batch.get("source_commit"), str), "manifest.batches[0]: source_commit")
    _check(
        errors,
        batch.get("source_commit") == manifest.get("source_commit"),
        "manifest.batches[0]: source_commit does not match the manifest",
    )
    for field in ("models", "runs"):
        items = batch.get(field)
        valid = isinstance(items, list) and all(isinstance(item, str) for item in items)
        _check(
            errors,
            valid,
            f"manifest.batches[0]: {field} must be a list of strings",
        )
        if valid:
            _check(
                errors,
                len(set(items)) == len(items),
                f"manifest.batches[0]: {field} must not repeat entries",
            )
    models = batch.get("models")
    if isinstance(models, list):
        _check(
            errors,
            bool(models) or allow_empty,
            "manifest.batches[0]: no models (pass --allow-empty to permit an empty batch)",
        )
    runs = batch.get("runs")
    if isinstance(runs, list):
        _check(errors, _is_int(batch.get("runs_total")), "manifest.batches[0]: runs_total must be an integer")
        _check(errors, _is_int(batch.get("runs_scored")), "manifest.batches[0]: runs_scored must be an integer")
        _check(
            errors,
            batch.get("runs_total") == len(runs),
            "manifest.batches[0]: runs_total does not match runs",
        )
        _check(
            errors,
            batch.get("runs_scored") == len(runs),
            "manifest.batches[0]: every v2 run must be scored",
        )
    return panel


def _expected_batch_id(bundle: Path) -> str | None:
    """A directory name is authoritative only inside a published batches/ tree."""
    parent = bundle.parent
    if parent.name == "batches" and (parent.parent / "manifest.json").is_file():
        return bundle.name
    return None


def _check_leaderboard(
    bundle: Path,
    *,
    standard: str,
    allow_empty: bool,
    errors: list[str],
    check_model: Callable[[Mapping[str, Any]], tuple[dict[str, Any] | None, set[str]]],
) -> tuple[set[str], set[str], bool]:
    """Validate the leaderboard and every model it names.

    Returns the model keys, referenced run ids, and whether the leaderboard was
    loadable. A ``False`` third value lets the caller stop before layout checks.
    """
    path = bundle / "leaderboard.json"
    leaderboard = _load_json(path, errors)
    if leaderboard is None:
        return set(), set(), False
    _check(
        errors,
        leaderboard.get("schema_version") == LEADERBOARD_SCHEMA,
        "leaderboard: wrong schema_version",
    )
    _check(errors, leaderboard.get("standard") == standard, "leaderboard: wrong standard")
    _check(errors, isinstance(leaderboard.get("generated_at"), str), "leaderboard: generated_at")
    _scan_privacy(leaderboard, "leaderboard", errors)
    entries = leaderboard.get("models")
    if not isinstance(entries, list):
        errors.append("leaderboard: models must be a list")
        return set(), set(), False
    if not entries and not allow_empty:
        errors.append("leaderboard: no models (pass --allow-empty to permit an empty bundle)")
    scores = [
        float(entry["score"])
        for entry in entries
        if isinstance(entry, dict) and _is_number(entry.get("score"))
    ]
    _check(
        errors,
        scores == sorted(scores, reverse=True),
        "leaderboard: models must be sorted by score descending",
    )

    keys: set[str] = set()
    runs: set[str] = set()
    for entry in entries:
        if not isinstance(entry, dict):
            errors.append("leaderboard: every model entry must be an object")
            continue
        key = entry.get("key")
        if isinstance(key, str):
            _check(errors, key not in keys, f"leaderboard: duplicate model {key}")
            keys.add(key)
        model, run_ids = check_model(entry)
        if model is not None:
            _scan_privacy(model, f"models/{key}.json", errors)
        for run_id in run_ids:
            _check(
                errors,
                run_id not in runs,
                f"leaderboard: run {run_id!r} is published by more than one model",
            )
        runs |= run_ids
    return keys, runs, True


def _validate_v2_bundle(
    bundle: Path,
    manifest: Mapping[str, Any],
    *,
    allow_empty: bool = False,
    expected_batch_id: str | None = None,
) -> tuple[list[str], list[str] | None]:
    errors: list[str] = []
    panel = _check_manifest_v2(manifest, errors, allow_empty)
    _scan_privacy(manifest, "manifest", errors)

    batches = manifest.get("batches")
    batch = batches[0] if isinstance(batches, list) and len(batches) == 1 else None
    batch_id = batch.get("id") if isinstance(batch, dict) and isinstance(batch.get("id"), str) else None
    if expected_batch_id is not None:
        _check(
            errors,
            batch_id == expected_batch_id,
            f"manifest: batch id {batch_id!r} must match its directory {expected_batch_id!r}",
        )

    leaderboard_keys, referenced_runs, loaded = _check_leaderboard(
        bundle,
        standard=STANDARD_V2,
        allow_empty=allow_empty,
        errors=errors,
        check_model=lambda entry: _check_model_v2(
            entry, bundle, batch_id, panel, errors
        ),
    )
    if not loaded:
        return errors, panel

    if isinstance(batch, dict):
        models = batch.get("models")
        if isinstance(models, list) and all(isinstance(item, str) for item in models):
            _check(
                errors,
                set(models) == leaderboard_keys,
                "manifest.batches[0]: models do not match the leaderboard",
            )
        runs = batch.get("runs")
        if isinstance(runs, list) and all(isinstance(item, str) for item in runs):
            _check(
                errors,
                set(runs) == referenced_runs,
                "manifest.batches[0]: runs do not match the published run records",
            )
            _check(
                errors,
                batch.get("runs_total") == len(referenced_runs),
                "manifest.batches[0]: runs_total does not match the published runs",
            )
            _check(
                errors,
                batch.get("runs_scored") == len(referenced_runs),
                "manifest.batches[0]: every published v2 run must be scored",
            )

    _check_bundle_layout(bundle, leaderboard_keys, referenced_runs, allow_empty, errors)
    return errors, panel


def _check_published_batches(
    bundle: Path,
    errors: list[str],
    allow_empty: bool,
    legacy_seeds: set[str],
) -> None:
    batches_dir = bundle / "batches"
    if not batches_dir.exists():
        return
    if not batches_dir.is_dir():
        errors.append(f"{batches_dir}: must be a directory")
        return

    seen: dict[str, set[str]] = {}
    for child in sorted(batches_dir.iterdir()):
        if not child.is_dir():
            errors.append(f"{child}: unexpected file in batches/")
            continue
        manifest = _load_json(child / "manifest.json", errors)
        if manifest is None:
            continue
        if manifest.get("standard") != STANDARD_V2:
            errors.append(f"{child}: a published batch must declare standard 'v2'")
            continue
        batch_errors, seeds = _validate_v2_bundle(
            child,
            manifest,
            allow_empty=allow_empty,
            expected_batch_id=child.name,
        )
        errors.extend(batch_errors)
        if seeds is None:
            continue
        panel = set(seeds)
        for other_id, other_seeds in seen.items():
            overlap = sorted(panel & other_seeds)
            if overlap:
                errors.append(
                    f"{child}: seeds also published in batch {other_id!r}: {overlap[:3]}"
                )
        overlap = sorted(panel & legacy_seeds)
        if overlap:
            errors.append(f"{child}: seeds overlap the legacy v1 panel: {overlap[:3]}")
        seen[child.name] = panel


def _validate_v1(
    bundle: Path,
    manifest: Mapping[str, Any],
    *,
    allow_empty: bool = False,
) -> list[str]:
    """Return validation errors; an empty list means the v1 bundle is valid."""
    bundle = Path(bundle)
    errors: list[str] = []
    _check_manifest(manifest, errors, allow_empty)
    _scan_privacy(manifest, "manifest", errors)

    legacy_seeds = {
        seed
        for seed in (manifest.get("seeds") if isinstance(manifest.get("seeds"), list) else [])
        if isinstance(seed, str)
    }

    def check_model(
        entry: Mapping[str, Any],
    ) -> tuple[dict[str, Any] | None, set[str]]:
        model, run_ids = _check_model(entry, bundle, errors)
        if isinstance(model, dict) and isinstance(model.get("runs"), list):
            for summary in model["runs"]:
                if isinstance(summary, dict) and isinstance(summary.get("seed"), str):
                    legacy_seeds.add(summary["seed"])
        return model, run_ids

    leaderboard_keys, referenced_runs, loaded = _check_leaderboard(
        bundle,
        standard=STANDARD,
        allow_empty=allow_empty,
        errors=errors,
        check_model=check_model,
    )
    if not loaded:
        return errors

    _check_bundle_layout(
        bundle,
        leaderboard_keys,
        referenced_runs,
        allow_empty,
        errors,
        allow_batches=True,
    )

    if isinstance(manifest.get("batches"), list):
        for batch in manifest["batches"]:
            if isinstance(batch, dict):
                for key in batch.get("models") or []:
                    if isinstance(key, str):
                        _check(
                            errors,
                            key in leaderboard_keys,
                            f"manifest: batch {batch.get('id')!r} references unknown model {key}",
                        )

    _check_published_batches(bundle, errors, allow_empty, legacy_seeds)
    return errors


def validate(
    bundle: Path,
    *,
    allow_empty: bool = False,
    require_data: bool = False,
) -> list[str]:
    """Return validation errors; an empty list means the bundle is valid.

    The v1 root and every published ``batches/<id>/`` sub-bundle are validated
    automatically. A standalone directory is classified by its manifest
    ``standard`` field, so a v2 staging bundle can be checked before it is
    published.
    """
    bundle = Path(bundle)
    errors: list[str] = []
    manifest_path = bundle / "manifest.json"
    if not manifest_path.is_file():
        if require_data:
            errors.append(f"{manifest_path}: missing")
        return errors

    manifest = _load_json(manifest_path, errors)
    if manifest is None:
        return errors
    if manifest.get("standard") == STANDARD_V2:
        v2_errors, _ = _validate_v2_bundle(
            bundle,
            manifest,
            allow_empty=allow_empty,
            expected_batch_id=_expected_batch_id(bundle),
        )
        return v2_errors
    return _validate_v1(
        bundle,
        manifest,
        allow_empty=allow_empty,
    )


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="tools/validate_results.py",
        description=(
            "Validate the v1 results root, every published v2 batch under "
            "batches/<id>/, or one standalone v2 staging directory."
        ),
    )
    parser.add_argument("--results-dir", type=Path, default=Path("results/v1"))
    parser.add_argument(
        "--allow-empty",
        action="store_true",
        help="accept a published bundle with no models",
    )
    parser.add_argument(
        "--require-data",
        action="store_true",
        help="fail when results/v1/manifest.json does not exist yet",
    )
    args = parser.parse_args(argv)

    manifest_path = args.results_dir / "manifest.json"
    if not manifest_path.is_file() and not args.require_data:
        print(
            f"{args.results_dir}: no manifest.json yet; nothing to validate "
            "(pass --require-data to require a published bundle)"
        )
        return 0

    errors = validate(
        args.results_dir,
        allow_empty=args.allow_empty,
        require_data=args.require_data,
    )
    if errors:
        for error in errors:
            print(f"FAIL: {error}", file=sys.stderr)
        print(f"{args.results_dir}: {len(errors)} validation error(s)", file=sys.stderr)
        return 1
    print(f"{args.results_dir}: OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
