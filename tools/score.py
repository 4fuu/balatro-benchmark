"""Score recorded runs with the Balatro Benchmark Scoring Standard v1.

Runs are discovered from actual run directories, never from a hardcoded model
list or a fixed date. Only runs with an authoritative event stream are scored:
live ``replay`` snapshots in ``events.jsonl`` or a legacy
``events.enriched.jsonl``.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Sequence

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from balatro_bench.publish import discover_runs, resolve_model_meta  # noqa: E402
from balatro_bench.scoring import (  # noqa: E402
    RADAR_KEYS,
    STANDARD,
    evaluate_run,
    read_result,
    score_model,
)


def _split(value: str | None) -> list[str]:
    return [item.strip() for item in (value or "").split(",") if item.strip()]


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="tools/score.py",
        description="Score replay-verified runs with the v1 standard.",
    )
    parser.add_argument("--runs-dir", type=Path, default=Path("runs"))
    parser.add_argument(
        "--labels",
        help="comma-separated model labels; default: discover from run directories",
    )
    parser.add_argument("--since", help="only run ids at or after this prefix")
    parser.add_argument("--pattern", help="only run ids matching this glob")
    parser.add_argument("--seeds", help="comma-separated seeds")
    parser.add_argument("--out", type=Path, help="write the score summary as JSON")
    args = parser.parse_args(argv)

    try:
        refs = discover_runs(
            args.runs_dir,
            labels=_split(args.labels),
            since=args.since,
            pattern=args.pattern,
            seeds=_split(args.seeds),
        )
    except (OSError, ValueError) as exc:
        print(f"score: error: {exc}", file=sys.stderr)
        return 1
    if not refs:
        print(f"score: no recorded runs matched under {args.runs_dir}", file=sys.stderr)
        return 1

    groups: dict[str, list] = {}
    for ref in refs:
        groups.setdefault(ref.label, []).append(ref)
    missing = sorted(set(_split(args.labels)) - set(groups))
    if missing:
        print(f"score: no runs found for labels: {', '.join(missing)}", file=sys.stderr)
        return 1

    now = datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
    models: dict[str, dict] = {}
    for label in sorted(groups):
        meta = resolve_model_meta(label)
        evaluated: list[tuple] = []
        skipped: list[str] = []
        summaries: list[dict] = []
        for ref in groups[label]:
            run = evaluate_run(ref.run_dir)
            if run is None:
                skipped.append(ref.run_id)
                result = read_result(ref.run_dir)
                summaries.append(
                    {
                        "run_id": ref.run_id,
                        "seed": ref.seed,
                        "score": None,
                        "depth": 9 if result.get("won") else int(result.get("max_ante") or 0),
                        "won": bool(result.get("won")),
                        "scored": False,
                        "replay_verified": False,
                    }
                )
            else:
                evaluated.append((ref, run))

        entry: dict = {
            "key": meta["key"],
            "runs_total": len(groups[label]),
            "runs_scored": len(evaluated),
            "skipped": sorted(skipped),
        }
        if evaluated:
            aggregate = score_model([run for _, run in evaluated])
            for (ref, run), scored_run in zip(evaluated, aggregate["runs"]):
                summaries.append(
                    {
                        "run_id": ref.run_id,
                        "seed": ref.seed,
                        "score": scored_run["score"],
                        "depth": scored_run["depth"],
                        "won": scored_run["won"],
                        "scored": True,
                        "replay_verified": True,
                    }
                )
            entry.update(
                {
                    "score": aggregate["score"],
                    "group_scores": aggregate["group_scores"],
                    "axes_mean": {
                        key: round(value, 4)
                        for key, value in aggregate["axes_mean"].items()
                    },
                    "radar": {
                        key: round(value, 4) for key, value in aggregate["radar"].items()
                    },
                    "wins": sum(1 for run in aggregate["runs"] if run["won"]),
                    "mean_ante": round(
                        sum(run["max_ante"] for _, run in evaluated) / len(evaluated), 3
                    ),
                    "worst_depth": min(run["depth"] for _, run in evaluated),
                }
            )
            entry["radar"] = {key: entry["radar"].get(key, 0.0) for key in RADAR_KEYS}
        entry["runs"] = sorted(summaries, key=lambda item: item["run_id"])
        models[label] = entry

    payload = {"standard": STANDARD, "generated_at": now, "models": models}
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(
            json.dumps(payload, ensure_ascii=False, indent=1) + "\n", encoding="utf-8"
        )
    for label, entry in models.items():
        print(
            label,
            "v1",
            "score=" + str(entry.get("score")),
            f"n={entry['runs_scored']}/{entry['runs_total']}",
            "skipped=" + str(len(entry["skipped"])),
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
