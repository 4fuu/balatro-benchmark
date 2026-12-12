"""Validate a published results/v1 bundle.

Checks schema and required fields, referential integrity, score and count
consistency, and the public airlock. Exits 0 for a valid bundle; a missing
manifest is accepted unless ``--require-data`` is passed.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Mapping, Sequence

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from balatro_bench.scoring import (  # noqa: E402
    GROUPS,
    GROUP_WEIGHTS,
    RADAR_KEYS,
    STANDARD,
    WEIGHTS,
)

RESULTS_SCHEMA = "balatro-bench/results/v1"
LEADERBOARD_SCHEMA = "balatro-bench/leaderboard/v1"
MODEL_SCHEMA = "balatro-bench/model/v1"
RUN_SCHEMA = "balatro-bench/run/v1"

MAX_RUN_BYTES = 512 * 1024
SCORE_TOLERANCE = 0.2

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


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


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


def _check_usage(value: Any, path: str, errors: list[str]) -> None:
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
) -> None:
    _check(errors, run.get("schema_version") == RUN_SCHEMA, f"{path}: wrong schema_version")
    _check(errors, run.get("standard") == STANDARD, f"{path}: wrong standard")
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

    _check_usage(run.get("usage"), f"{path}.usage", errors)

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

    if run.get("scored"):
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


def validate(
    bundle: Path,
    *,
    allow_empty: bool = False,
    require_data: bool = False,
) -> list[str]:
    """Return validation errors; an empty list means the bundle is valid."""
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
    _check_manifest(manifest, errors, allow_empty)
    _scan_privacy(manifest, "manifest", errors)

    leaderboard_path = bundle / "leaderboard.json"
    leaderboard = _load_json(leaderboard_path, errors)
    if leaderboard is None:
        return errors
    _check(
        errors,
        leaderboard.get("schema_version") == LEADERBOARD_SCHEMA,
        "leaderboard: wrong schema_version",
    )
    _check(errors, leaderboard.get("standard") == STANDARD, "leaderboard: wrong standard")
    _check(errors, isinstance(leaderboard.get("generated_at"), str), "leaderboard: generated_at")
    _scan_privacy(leaderboard, "leaderboard", errors)
    entries = leaderboard.get("models")
    if not isinstance(entries, list):
        errors.append("leaderboard: models must be a list")
        return errors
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

    leaderboard_keys: set[str] = set()
    referenced_runs: set[str] = set()
    for entry in entries:
        if not isinstance(entry, dict):
            errors.append("leaderboard: every model entry must be an object")
            continue
        key = entry.get("key")
        if isinstance(key, str):
            _check(errors, key not in leaderboard_keys, f"leaderboard: duplicate model {key}")
            leaderboard_keys.add(key)
        model, run_ids = _check_model(entry, bundle, errors)
        if model is not None:
            _scan_privacy(model, f"models/{key}.json", errors)
        referenced_runs |= run_ids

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

    for path in bundle.rglob("*"):
        if not path.is_file():
            continue
        if path.name == "compose.log" or path.name in FORBIDDEN_FILES:
            errors.append(f"{path}: forbidden file")
        if path.suffix.lower() in (".sqlite", ".db"):
            errors.append(f"{path}: forbidden database file")
    if any(
        part == "workspace"
        for path in bundle.rglob("*")
        for part in path.relative_to(bundle).parts
    ):
        errors.append(f"{bundle}: workspace contents must not be published")
    return errors


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="tools/validate_results.py",
        description="Validate a published results/v1 bundle.",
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
