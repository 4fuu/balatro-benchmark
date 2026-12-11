"""The canonical Balatro Benchmark Scoring Standard v1.

Nine axes in three groups, weights summing to 1.00. Long-horizon reasoning
(outcome, 0.56) dominates, adaptive strategy (0.32) measures build and economy
decisions, and execution (0.12) covers efficiency and validity. Token usage is
reported separately and never deducted from the skill score.

Only runs with an ``events.enriched.jsonl`` replay stream are scored. A run
without one is skipped and reported, never scored on partial data.
"""

from __future__ import annotations

import json
import math
import statistics
from collections import Counter
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

from .metrics import clamp, run_metrics

STANDARD = "v1"
STANDARD_NAME = "Balatro Benchmark Scoring Standard v1"

GROUPS: dict[str, tuple[str, ...]] = {
    "outcome": ("depth", "win", "scaling", "level_growth"),
    "strategy": ("boss_adapt", "build_iq", "economy"),
    "execution": ("clear_eff", "validity"),
}

GROUP_WEIGHTS: dict[str, float] = {
    "outcome": 0.56,
    "strategy": 0.32,
    "execution": 0.12,
}

WEIGHTS: dict[str, float] = {
    "depth": 0.26,
    "win": 0.16,
    "scaling": 0.08,
    "level_growth": 0.06,
    "boss_adapt": 0.13,
    "build_iq": 0.13,
    "economy": 0.06,
    "clear_eff": 0.08,
    "validity": 0.04,
}

AXIS_GROUP: dict[str, str] = {
    axis: group for group, axes in GROUPS.items() for axis in axes
}

AXIS_NAMES: dict[str, str] = {
    "depth": "Progression depth",
    "win": "Won the run",
    "scaling": "Hand-score scaling",
    "level_growth": "Hand-level growth",
    "boss_adapt": "Boss adaptation",
    "build_iq": "Build IQ",
    "economy": "Economy discipline",
    "clear_eff": "Round clear efficiency",
    "validity": "Execution validity",
}

AXIS_DESCRIPTIONS: dict[str, str] = {
    "depth": "depth / 9, where a win counts as 9 and a loss as max_ante.",
    "win": "1.0 when the run won, otherwise 0.0.",
    "scaling": "clamp(OLS slope of log10(mean hand score + 1) over ante / 0.5).",
    "level_growth": "clamp(OLS slope of log2(main hand level + 1) over ante / 0.4).",
    "boss_adapt": "Boss-clear share, blended with debuff avoidance only when debuffed cards were faced.",
    "build_iq": "Engine coverage across all cash-outs, blended with exact joker-ordering opportunities.",
    "economy": "Interest discipline across all cash-outs, blended with targeted reroll conversion when rerolling.",
    "clear_eff": "Mean of hands-per-round and hands-per-boss efficiency.",
    "validity": "1 - invalid tool-call rate.",
}

RADAR_KEYS: tuple[str, ...] = (
    "discard_share",
    "skip_rate",
    "shop_activity",
    "wiki_lookup",
    "hand_focus",
    "cards_per_play",
)

ROOT = Path(__file__).resolve().parents[2]
_JOKERS: dict[str, dict[str, Any]] = {}
_joker_path = ROOT / "data" / "joker_mechanics.json"
if _joker_path.is_file():
    try:
        _JOKERS = json.loads(_joker_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        _JOKERS = {}


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    """Read a JSONL file, ignoring blank lines."""
    with Path(path).open(encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def read_result(run_dir: Path) -> dict[str, Any]:
    """Read the authoritative server result, falling back to the harness copy."""
    directory = Path(run_dir)
    for name in ("server-result.json", "result.json"):
        path = directory / name
        if path.is_file():
            return json.loads(path.read_text(encoding="utf-8"))
    raise FileNotFoundError(f"no result file in {directory}")


def _ols_slope(points: Sequence[tuple[float, float]]) -> float:
    if len(points) < 2:
        return 0.0
    xs = [float(x) for x, _ in points]
    ys = [float(y) for _, y in points]
    mx = sum(xs) / len(xs)
    my = sum(ys) / len(ys)
    denominator = sum((x - mx) ** 2 for x in xs)
    if not denominator:
        return 0.0
    return sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / denominator


def _mean(values: Iterable[float]) -> float:
    values = list(values)
    return sum(values) / len(values) if values else 0.0


def _state(event: Mapping[str, Any]) -> dict[str, Any]:
    state = event.get("state")
    return state if isinstance(state, dict) else {}


def _ante(event: Mapping[str, Any]) -> int:
    try:
        return int(_state(event).get("ante") or 0)
    except (TypeError, ValueError):
        return 0


def _round(event: Mapping[str, Any]) -> int:
    try:
        return int(_state(event).get("round") or 0)
    except (TypeError, ValueError):
        return 0


def _last_score(event: Mapping[str, Any]) -> dict[str, Any]:
    score = _state(event).get("last_score")
    return score if isinstance(score, dict) else {}


def _dollars(event: Mapping[str, Any]) -> float:
    replay = event.get("replay")
    if isinstance(replay, dict) and replay.get("dollars") is not None:
        try:
            return float(replay["dollars"])
        except (TypeError, ValueError):
            pass
    try:
        return float(_state(event).get("dollars") or 0)
    except (TypeError, ValueError):
        return 0.0


def _joker_flags(joker: Mapping[str, Any] | str) -> Mapping[str, Any]:
    key = joker.get("key") if isinstance(joker, Mapping) else joker
    return _JOKERS.get(str(key or "")) or {}


def _independent(flags: Mapping[str, Any], name: str) -> bool:
    """True when a joker's class is set without card-trigger dependence."""
    return bool(flags.get(name)) and not flags.get("on_card") and not flags.get("in_hand")


def _carries_effect(flags: Mapping[str, Any]) -> bool:
    return any(flags.get(name) for name in ("xmult", "add_mult", "chips", "retrigger"))


def _main_hand(plays: Sequence[Mapping[str, Any]]) -> str | None:
    """The hand type the run built around: most played from Ante 3 on."""
    mid = Counter(
        str(_last_score(event).get("hand_type"))
        for event in plays
        if _ante(event) >= 3 and _last_score(event).get("hand_type")
    )
    if not mid:
        mid = Counter(
            str(_last_score(event).get("hand_type"))
            for event in plays
            if _last_score(event).get("hand_type")
        )
    return mid.most_common(1)[0][0] if mid else None


def _bosses(ok_events: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    bosses: list[dict[str, Any]] = []
    seen: set[int] = set()
    for event in ok_events:
        if event.get("name") != "balatro_select_blind":
            continue
        if _round(event) % 3 != 0:
            continue
        ante = _ante(event)
        if ante in seen:
            continue
        seen.add(ante)
        bosses.append(
            {"seq": int(event.get("seq") or 0), "ante": ante, "key": _state(event).get("blind")}
        )
    return bosses


def _boss_clear(
    bosses: Sequence[Mapping[str, Any]],
    events: Sequence[Mapping[str, Any]],
    won: bool,
) -> float:
    if not bosses:
        return 0.0
    if won:
        return 1.0
    cleared = 0
    for boss in bosses:
        seq = int(boss["seq"])
        ante = int(boss["ante"])
        later_ante = any(
            int(event.get("seq") or 0) > seq and _ante(event) > ante for event in events
        )
        won_later = any(
            int(event.get("seq") or 0) > seq and bool(_state(event).get("won"))
            for event in events
        )
        if later_ante or won_later:
            cleared += 1
    return cleared / len(bosses)


def _debuff_ratios(boss_plays: Sequence[Mapping[str, Any]]) -> list[float]:
    """Debuffed share of played cards on boss plays that exposed debuffed cards."""
    ratios: list[float] = []
    for event in boss_plays:
        replay = event.get("replay")
        pre = replay.get("pre") if isinstance(replay, dict) else None
        if not isinstance(pre, dict) or not pre.get("debuffed_labels"):
            continue
        played = pre.get("played_labels") or []
        if not played:
            continue
        debuffed = {
            str(label).replace(" · DEBUFFED", "") for label in pre["debuffed_labels"]
        }
        ratios.append(sum(1 for label in played if label in debuffed) / len(played))
    return ratios


def _boss_adapt(
    bosses: Sequence[Mapping[str, Any]],
    events: Sequence[Mapping[str, Any]],
    boss_plays: Sequence[Mapping[str, Any]],
    won: bool,
) -> float:
    clear = _boss_clear(bosses, events, won)
    ratios = _debuff_ratios(boss_plays)
    if not ratios:
        return clear
    return 0.75 * clear + 0.25 * (1.0 - _mean(ratios))


def _level_growth(
    cash_outs: Sequence[Mapping[str, Any]], main_hand: str | None
) -> float:
    if main_hand is None:
        return 0.0
    points: list[tuple[float, float]] = []
    for event in cash_outs:
        replay = event.get("replay")
        if not isinstance(replay, dict):
            continue
        levels = replay.get("hand_levels")
        if not isinstance(levels, dict):
            continue
        try:
            level = int(levels.get(main_hand) or 1)
        except (TypeError, ValueError):
            level = 1
        points.append((float(_ante(event)), math.log2(level + 1)))
    return clamp(_ols_slope(points) / 0.4)


def _engine_score(cash_outs: Sequence[Mapping[str, Any]]) -> float:
    """Mean/max of the three-pillar engine score across every cash-out snapshot."""
    snapshots: list[float] = []
    for event in cash_outs:
        replay = event.get("replay")
        if not isinstance(replay, dict):
            continue
        jokers = [joker for joker in replay.get("jokers") or [] if isinstance(joker, dict)]
        flags = [_joker_flags(joker) for joker in jokers]
        coverage = sum(
            (
                any(flag.get("chips") for flag in flags),
                any(flag.get("add_mult") for flag in flags),
                any(flag.get("xmult") or flag.get("retrigger") for flag in flags),
            )
        ) / 3
        engine = 1.0 if any(
            flag.get("xmult") or flag.get("retrigger") or flag.get("growth")
            for flag in flags
        ) else 0.0
        snapshots.append(
            0.55 * coverage * min(len(jokers) / 4, 1.0) + 0.45 * engine
        )
    if not snapshots:
        return 0.0
    return 0.4 * _mean(snapshots) + 0.6 * max(snapshots)


def _ordering_opportunities(
    plays: Sequence[Mapping[str, Any]],
) -> tuple[int, int]:
    """Count satisfied and total joker-ordering opportunities across play snapshots."""
    good = total = 0
    for event in plays:
        replay = event.get("replay")
        if not isinstance(replay, dict):
            continue
        jokers = [joker for joker in replay.get("jokers") or [] if isinstance(joker, dict)]
        if len(jokers) < 2:
            continue
        flags = [_joker_flags(joker) for joker in jokers]
        for add_index, add_flags in enumerate(flags):
            if not _independent(add_flags, "add_mult"):
                continue
            for xmult_index, xmult_flags in enumerate(flags):
                if add_index == xmult_index or not _independent(xmult_flags, "xmult"):
                    continue
                total += 1
                if add_index < xmult_index:
                    good += 1
        for index, joker in enumerate(jokers):
            key = str(joker.get("key") or "")
            if key == "j_blueprint":
                total += 1
                if index + 1 < len(jokers) and _carries_effect(flags[index + 1]):
                    good += 1
            elif key == "j_brainstorm":
                total += 1
                if index > 0 and _carries_effect(flags[0]):
                    good += 1
    return good, total


def _build_iq(
    cash_outs: Sequence[Mapping[str, Any]], plays: Sequence[Mapping[str, Any]]
) -> float:
    engine = _engine_score(cash_outs)
    good, total = _ordering_opportunities(plays)
    if not total:
        return engine
    return 0.65 * engine + 0.35 * (good / total)


def _economy(
    cash_outs: Sequence[Mapping[str, Any]], ok_events: Sequence[Mapping[str, Any]]
) -> float:
    dollars = [_dollars(event) for event in cash_outs]
    interest = 0.0
    if dollars:
        interest = 0.6 * _mean(min(amount / 25, 1.0) for amount in dollars) + 0.4 * min(
            max(dollars) / 25, 1.0
        )

    rerolls = [
        index for index, event in enumerate(ok_events)
        if event.get("name") == "balatro_reroll_shop"
    ]
    if not rerolls:
        return interest
    buys = {"balatro_buy_card", "balatro_buy_and_use"}
    targeted = 0
    for index in rerolls:
        window = ok_events[index + 1:index + 6]
        if any(event.get("name") in buys for event in window):
            targeted += 1
    conversion = targeted / len(rerolls)
    return 0.7 * interest + 0.3 * conversion


def _clear_eff(
    plays: Sequence[Mapping[str, Any]],
    boss_plays: Sequence[Mapping[str, Any]],
    bosses: Sequence[Mapping[str, Any]],
    rounds_played: int,
) -> float:
    hands_per_round = len(plays) / max(rounds_played, 1)
    hands_per_boss = len(boss_plays) / len(bosses) if bosses else 4.0
    return (
        clamp((4 - hands_per_round) / 3) + clamp((3 - hands_per_boss) / 2)
    ) / 2


def _radar(metrics: Mapping[str, Any]) -> dict[str, float]:
    return {
        "discard_share": clamp(float(metrics.get("discard_share") or 0)),
        "skip_rate": clamp(float(metrics.get("skip_rate") or 0)),
        "shop_activity": clamp(float(metrics.get("shop_per_round") or 0) / 2),
        "wiki_lookup": clamp(float(metrics.get("wiki_per_ante") or 0) / 3),
        "hand_focus": clamp(float(metrics.get("focus") or 0)),
        "cards_per_play": clamp(float(metrics.get("cards_per_play") or 0) / 5),
    }


def evaluate_run(run_dir: Path) -> dict[str, Any] | None:
    """Score one replay-verified run, or return None when it has no enriched stream."""
    directory = Path(run_dir)
    enriched_path = directory / "events.enriched.jsonl"
    if not enriched_path.is_file():
        return None

    events = read_jsonl(enriched_path)
    result = read_result(directory)
    metrics = run_metrics(directory)
    ok = [
        event for event in events
        if event.get("kind") == "tool" and event.get("ok")
    ]
    plays = [event for event in ok if event.get("name") == "balatro_play_hand"]
    cash_outs = [event for event in ok if event.get("name") == "balatro_cash_out"]
    bosses = _bosses(ok)
    boss_plays = [event for event in plays if _round(event) % 3 == 0]
    main_hand = _main_hand(plays)

    won = bool(result.get("won"))
    try:
        max_ante = int(result.get("max_ante") or 0)
    except (TypeError, ValueError):
        max_ante = 0
    depth = 9 if won else max(0, max_ante)

    invalid_rate = float(metrics.get("invalid_rate") or 0)

    axes = {
        "depth": clamp(depth / 9),
        "win": 1.0 if won else 0.0,
        "scaling": clamp(float(metrics.get("slope") or 0) / 0.5),
        "level_growth": _level_growth(cash_outs, main_hand),
        "boss_adapt": _boss_adapt(bosses, events, boss_plays, won),
        "build_iq": _build_iq(cash_outs, plays),
        "economy": _economy(cash_outs, ok),
        "clear_eff": _clear_eff(plays, boss_plays, bosses, int(metrics.get("rounds") or 1)),
        "validity": clamp(1.0 - invalid_rate),
    }

    return {
        "axes": axes,
        "radar": _radar(metrics),
        "depth": depth,
        "won": won,
        "seed": str(result.get("seed") or directory.name),
        "max_ante": max_ante,
        "tool_calls": int(result.get("tool_calls") or 0),
        "invalid_tool_calls": int(result.get("invalid_tool_calls") or 0),
        "best_hand": int(result.get("best_hand") or 0),
        "best_hand_type": result.get("best_hand_name"),
    }


def axis_score(axes: Mapping[str, Any]) -> float:
    """The per-run score: 100 * the weighted sum of its nine axes."""
    return round(100 * sum(WEIGHTS[key] * float(axes[key]) for key in WEIGHTS), 1)


def score_model(runs: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """Aggregate evaluated runs into one model record on a strict 0-100 scale.

    The composite score is the mean of scored run scores, matching the sum of
    the three group contributions (outcome + strategy + execution).
    """
    if not runs:
        raise ValueError("a model needs at least one replay-verified run")

    scored: list[dict[str, Any]] = []
    for run in runs:
        axes = dict(run["axes"])
        scored.append({**run, "axes": axes, "score": axis_score(axes)})

    composite = round(_mean(run["score"] for run in scored), 1)
    axes_mean = {
        key: round(_mean(run["axes"][key] for run in scored), 4) for key in WEIGHTS
    }
    group_scores = {
        group: round(100 * sum(WEIGHTS[key] * axes_mean[key] for key in axes), 1)
        for group, axes in GROUPS.items()
    }
    radar = {
        key: round(_mean(run["radar"].get(key, 0.0) for run in scored), 4)
        for key in RADAR_KEYS
    }
    return {
        "score": composite,
        "runs": scored,
        "axes_mean": axes_mean,
        "group_scores": group_scores,
        "radar": radar,
    }


def axis_definitions() -> dict[str, dict[str, Any]]:
    """The manifest's axis table, generated from the module's single source."""
    return {
        key: {
            "group": AXIS_GROUP[key],
            "weight": WEIGHTS[key],
            "name": AXIS_NAMES[key],
            "description": AXIS_DESCRIPTIONS[key],
        }
        for key in WEIGHTS
    }


def group_definitions() -> dict[str, dict[str, Any]]:
    return {
        group: {"weight": GROUP_WEIGHTS[group], "axes": list(axes)}
        for group, axes in GROUPS.items()
    }
