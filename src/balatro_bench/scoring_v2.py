"""The Balatro Benchmark Scoring Standard v2.

A run earns ``100 * (B / 8) ** (4 / 3)``, where ``B`` is the number of Antes
completed: 8 for a verified victory, otherwise ``clamp(max_ante - 1, 0, 7)``.
Scores are computed unrounded per run and averaged over the panel; only the
final displayed values are rounded, half-up.

:func:`summarize` reads public run records shaped like ``results/v1/runs``:
each record carries ``outcome`` (``won`` and ``max_ante``) and ``timeline``
(the compact tool event list). Records must already be replay-verified and
must arrive in panel order, because the sequence and history diagnostics
depend on that order.

This module deliberately imports only the standard library so the scoring
standard can be validated in environments without the engine dependencies.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from decimal import ROUND_HALF_UP, Decimal
from math import fsum
from typing import Any

STANDARD = "v2"
STANDARD_NAME = "Balatro Benchmark Scoring Standard v2"

_HISTORY_BLOCK = 5


def _clamp(value: int, low: int, high: int) -> int:
    return max(low, min(high, value))


def _half_up(value: float, places: int) -> float:
    """Round a finite float half-up to ``places`` decimal places."""
    quantum = Decimal(1).scaleb(-places)
    return float(Decimal(str(value)).quantize(quantum, rounding=ROUND_HALF_UP))


def _outcome(record: Mapping[str, Any]) -> tuple[bool, int]:
    outcome = record.get("outcome")
    if not isinstance(outcome, Mapping):
        raise ValueError("record is missing an outcome object")
    won = bool(outcome.get("won"))
    try:
        max_ante = int(outcome.get("max_ante") or 0)
    except (TypeError, ValueError) as exc:
        raise ValueError("outcome.max_ante must be an integer") from exc
    return won, max_ante


def _reached_ante(won: bool, max_ante: int) -> int:
    return 8 if won else _clamp(max_ante, 0, 8)


def _selects_final_boss(record: Mapping[str, Any]) -> bool:
    """True when the timeline shows a successful Ante 8 boss selection."""
    timeline = record.get("timeline")
    if not isinstance(timeline, Iterable) or isinstance(timeline, (str, bytes)):
        return False
    for event in timeline:
        if not isinstance(event, Mapping):
            continue
        if event.get("name") != "balatro_select_blind":
            continue
        if event.get("ok") is False:
            continue
        try:
            ante = int(event.get("ante") or 0)
        except (TypeError, ValueError):
            continue
        if ante != 8:
            continue
        key = event.get("blind_key") or event.get("blind")
        if isinstance(key, str) and key.strip():
            if key.strip().lower() in {"bl_small", "bl_big"}:
                continue
            return True
        name = event.get("blind_name")
        if (
            isinstance(name, str)
            and name.strip()
            and name.strip().lower() not in {"small blind", "big blind"}
        ):
            return True
    return False


def _bottom_fifth_mean(scores: list[float]) -> float:
    """Mean of the lowest fifth, with a fractional boundary run."""
    if not scores:
        return 0.0
    ordered = sorted(scores)
    share = len(ordered) / 5
    whole = int(share)
    fraction = share - whole
    total = fsum(ordered[:whole])
    if fraction > 0 and whole < len(ordered):
        total += fraction * ordered[whole]
    return total / share


def run_score(max_ante: int, won: bool) -> float:
    """The unrounded v2 score for one verified outcome."""
    completed = 8 if won else _clamp(int(max_ante or 0) - 1, 0, 7)
    return 100.0 * (completed / 8.0) ** (4.0 / 3.0)


def summarize(
    records: Iterable[Mapping[str, Any]],
    sequence_length: int = 20,
) -> dict[str, Any]:
    """Score a panel and return its display score plus diagnostics.

    ``records`` are public run records in panel order. The score is the mean of
    unrounded run scores, rounded half-up to one decimal only at the end.
    Score-valued diagnostics use the same one-decimal display rounding;
    ``early_failure_rate`` and ``late_conversion`` keep four decimal places.
    """
    panel = list(records)
    if not panel:
        raise ValueError("cannot summarize an empty panel")
    if (
        isinstance(sequence_length, bool)
        or not isinstance(sequence_length, int)
        or sequence_length < 1
    ):
        raise ValueError("sequence_length must be a positive integer")

    outcomes = [_outcome(record) for record in panel]
    scores = [run_score(max_ante, won) for won, max_ante in outcomes]
    count = len(panel)

    reach_counts = [0] * 8
    for won, max_ante in outcomes:
        for index in range(_reached_ante(won, max_ante)):
            reach_counts[index] += 1

    wins = sum(1 for won, _ in outcomes if won)
    early_failures = sum(
        1 for won, max_ante in outcomes if not won and max_ante <= 2
    )
    reaching_seven = reach_counts[6]

    sequences = [
        scores[start:start + sequence_length]
        for start in range(0, count, sequence_length)
    ]
    block_count = max(
        (len(chunk) + _HISTORY_BLOCK - 1) // _HISTORY_BLOCK
        for chunk in sequences
    )
    history_blocks: list[list[float]] = [[] for _ in range(block_count)]
    for sequence in sequences:
        for index, value in enumerate(sequence):
            history_blocks[index // _HISTORY_BLOCK].append(value)

    return {
        "score": _half_up(fsum(scores) / count, 1),
        "diagnostics": {
            "reach_counts": reach_counts,
            "final_boss_count": sum(1 for record in panel if _selects_final_boss(record)),
            "early_failure_rate": _half_up(early_failures / count, 4),
            "late_conversion": (
                _half_up(wins / reaching_seven, 4) if reaching_seven else None
            ),
            "floor_score": _half_up(_bottom_fifth_mean(scores), 1),
            "sequence_scores": [
                _half_up(fsum(sequence) / len(sequence), 1) for sequence in sequences
            ],
            "history_scores": [
                _half_up(fsum(block) / len(block), 1) for block in history_blocks
            ],
        },
    }
