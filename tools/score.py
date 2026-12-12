"""Score recorded runs with the v2 standard (default) or the v1 standard.

v2 reads public run records: each carries an ``outcome`` and a compact
``timeline``. Local runs are projected to that shape with the publishing code,
and the same replay-verification gate decides which runs are scored. Token
usage is reported separately; its total is
``input + output + cache_read + cache_write``, and ``reasoning`` is already
included in ``output`` so it is never added again.
"""

from __future__ import annotations

import argparse
import fnmatch
import json
import sys
from collections.abc import Mapping
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Sequence

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from balatro_bench.events import verified_events  # noqa: E402
from balatro_bench.publish import (  # noqa: E402
    build_run_record,
    discover_runs,
    resolve_model_meta,
)
from balatro_bench.scoring import (  # noqa: E402
    RADAR_KEYS,
    STANDARD as STANDARD_V1,
    evaluate_run,
    read_result,
    score_model,
)
from balatro_bench.scoring_v2 import (  # noqa: E402
    STANDARD as STANDARD_V2,
    STANDARD_NAME as STANDARD_NAME_V2,
    summarize,
)

USAGE_KEYS = ("input", "output", "reasoning", "cache_read", "cache_write")


def _split(value: str | None) -> list[str]:
    return [item.strip() for item in (value or "").split(",") if item.strip()]


def _int(value: Any) -> int:
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


def _usage_totals(records: Sequence[Mapping[str, Any]]) -> dict[str, int]:
    usage = {key: 0 for key in USAGE_KEYS}
    for record in records:
        source = record.get("usage")
        if not isinstance(source, Mapping):
            continue
        for key in USAGE_KEYS:
            usage[key] += _int(source.get(key))
    usage["total"] = (
        usage["input"]
        + usage["output"]
        + usage["cache_read"]
        + usage["cache_write"]
    )
    return usage


def _is_scored(record: Mapping[str, Any]) -> bool:
    return bool(record.get("scored")) and bool(record.get("replay_verified"))


def _wall_time(records: Sequence[Mapping[str, Any]]) -> float:
    total = 0.0
    for record in records:
        outcome = record.get("outcome")
        if isinstance(outcome, Mapping):
            value = outcome.get("wall_time_seconds")
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                total += float(value)
    return round(total, 3)


def _run_summaries(
    records: Sequence[Mapping[str, Any]],
) -> list[dict[str, Any]]:
    summaries: list[dict[str, Any]] = []
    for record in records:
        outcome = record.get("outcome")
        if not isinstance(outcome, Mapping):
            continue
        scored = _is_scored(record)
        summaries.append(
            {
                "run_id": str(record.get("run_id") or ""),
                "seed": str(record.get("seed") or ""),
                "score": summarize([record])["score"] if scored else None,
                "depth": _int(outcome.get("depth")),
                "max_ante": _int(outcome.get("max_ante")),
                "won": bool(outcome.get("won")),
                "scored": scored,
                "replay_verified": scored,
            }
        )
    return summaries


def _score_v1(refs: Sequence[Any]) -> dict[str, dict[str, Any]]:
    groups: dict[str, list[Any]] = {}
    for ref in refs:
        groups.setdefault(ref.label, []).append(ref)

    models: dict[str, dict[str, Any]] = {}
    for label in sorted(groups):
        meta = resolve_model_meta(label)
        evaluated: list[tuple[Any, dict[str, Any]]] = []
        skipped: list[str] = []
        summaries: list[dict[str, Any]] = []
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
                        "depth": 9 if result.get("won") else _int(result.get("max_ante")),
                        "won": bool(result.get("won")),
                        "scored": False,
                        "replay_verified": False,
                    }
                )
            else:
                evaluated.append((ref, run))

        entry: dict[str, Any] = {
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
                        key: round(value, 4)
                        for key, value in aggregate["radar"].items()
                    },
                    "wins": sum(1 for run in aggregate["runs"] if run["won"]),
                    "mean_ante": round(
                        sum(run["max_ante"] for _, run in evaluated) / len(evaluated),
                        3,
                    ),
                    "worst_depth": min(run["depth"] for _, run in evaluated),
                }
            )
            entry["radar"] = {
                key: entry["radar"].get(key, 0.0) for key in RADAR_KEYS
            }
        entry["runs"] = sorted(summaries, key=lambda item: item["run_id"])
        models[label] = entry
    return models


def _local_record(ref: Any, key: str) -> dict[str, Any]:
    verified = verified_events(ref.run_dir) is not None
    record = build_run_record(ref, key, None, None)
    if verified:
        record["scored"] = True
        record["replay_verified"] = True
    return record


def _local_groups(refs: Sequence[Any]) -> dict[str, list[dict[str, Any]]]:
    groups: dict[str, list[dict[str, Any]]] = {}
    for ref in refs:
        key = resolve_model_meta(ref.label)["key"]
        groups.setdefault(ref.label, []).append(_local_record(ref, key))
    return groups


def _v2_manifest_seeds(root: Path) -> list[str] | None:
    path = root / "manifest.json"
    if not path.is_file():
        return None
    manifest = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(manifest, dict):
        raise ValueError(f"{path}: manifest must be a JSON object")
    if str(manifest.get("standard") or "") != STANDARD_V2:
        return None
    seeds = manifest.get("seeds")
    if (
        not isinstance(seeds, list)
        or not seeds
        or not all(isinstance(seed, str) and seed for seed in seeds)
    ):
        raise ValueError(f"{path}: standard v2 manifest must list seeds")
    return seeds


def _published_model_meta(root: Path) -> dict[str, dict[str, str]]:
    models_dir = root / "models"
    if not models_dir.is_dir():
        return {}
    meta: dict[str, dict[str, str]] = {}
    for path in sorted(models_dir.glob("*.json")):
        record = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(record, dict):
            raise ValueError(f"{path}: model record must be a JSON object")
        key = str(record.get("key") or path.stem)
        meta[key] = {
            field: str(record[field])
            for field in ("key", "name", "provider", "model_id")
            if record.get(field)
        }
        meta[key]["key"] = key
    return meta


def _read_public_groups(
    results_dir: Path,
    *,
    labels: Sequence[str] = (),
    since: str | None = None,
    pattern: str | None = None,
    seeds: Sequence[str] = (),
) -> tuple[dict[str, list[dict[str, Any]]], dict[str, dict[str, str]]]:
    root = Path(results_dir)
    runs_dir = root / "runs" if (root / "runs").is_dir() else root
    if not runs_dir.is_dir():
        raise NotADirectoryError(f"results directory does not exist: {results_dir}")

    seed_order = _v2_manifest_seeds(root)
    model_meta = _published_model_meta(root) if seed_order is not None else {}
    wanted_labels = {label for label in labels if label}
    wanted_seeds = {seed for seed in seeds if seed}
    groups: dict[str, list[dict[str, Any]]] = {}
    for path in sorted(runs_dir.glob("*.json")):
        record = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(record, dict):
            raise ValueError(f"{path}: run record must be a JSON object")
        label = str(record.get("model_key") or "")
        if not label:
            raise ValueError(f"{path}: run record is missing model_key")
        if wanted_labels and label not in wanted_labels:
            continue
        run_id = str(record.get("run_id") or path.stem)
        if since and run_id < since:
            continue
        if pattern and not fnmatch.fnmatch(run_id, pattern):
            continue
        if wanted_seeds and str(record.get("seed") or "") not in wanted_seeds:
            continue
        groups.setdefault(label, []).append(record)

    if seed_order is None:
        for records in groups.values():
            records.sort(key=lambda record: str(record.get("run_id") or ""))
        return groups, model_meta

    positions: dict[str, int] = {}
    for position, seed in enumerate(seed_order):
        positions.setdefault(seed, position)
    for records in groups.values():
        for record in records:
            seed = str(record.get("seed") or "")
            if seed not in positions:
                run_id = str(record.get("run_id") or "")
                raise ValueError(
                    f"{run_id}: seed {seed!r} is not listed in manifest.seeds"
                )
        records.sort(key=lambda record: positions[str(record.get("seed") or "")])
    return groups, model_meta


def _common_seed_groups(
    groups: Mapping[str, list[dict[str, Any]]],
) -> dict[str, list[dict[str, Any]]]:
    if not groups:
        return {}
    scored_seeds = {
        label: {
            str(record.get("seed") or "")
            for record in records
            if _is_scored(record)
        }
        for label, records in groups.items()
    }
    common = set.intersection(*scored_seeds.values())
    if not common:
        return {}
    return {
        label: [
            record
            for record in records
            if str(record.get("seed") or "") in common
        ]
        for label, records in groups.items()
    }


def _score_v2(
    groups: Mapping[str, list[dict[str, Any]]],
    sequence_length: int,
    model_meta: Mapping[str, Mapping[str, str]] | None = None,
) -> dict[str, dict[str, Any]]:
    models: dict[str, dict[str, Any]] = {}
    for label in sorted(groups):
        records = groups[label]
        scored = [record for record in records if _is_scored(record)]
        skipped = [record for record in records if not _is_scored(record)]
        meta = resolve_model_meta(label, model_meta)
        entry: dict[str, Any] = {
            "key": meta["key"],
            "name": meta["name"],
            "provider": meta["provider"],
            "model_id": meta["model_id"],
            "runs_total": len(records),
            "runs_scored": len(scored),
            "skipped": sorted(
                str(record.get("run_id") or "") for record in skipped
            ),
            "usage": _usage_totals(records),
            "wall_time_seconds": _wall_time(records),
            "runs": _run_summaries(records),
        }
        if scored:
            summary = summarize(scored, sequence_length=sequence_length)
            entry.update(
                {
                    "score": summary["score"],
                    "diagnostics": summary["diagnostics"],
                    "wins": sum(
                        1
                        for record in scored
                        if bool((record.get("outcome") or {}).get("won"))
                    ),
                    "mean_ante": round(
                        sum(
                            min(
                                _int(
                                    (record.get("outcome") or {}).get("max_ante")
                                ),
                                8,
                            )
                            for record in scored
                        )
                        / len(scored),
                        3,
                    ),
                }
            )
        models[label] = entry
    return models


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="tools/score.py",
        description="Score verified runs with the v2 standard (or v1).",
    )
    parser.add_argument(
        "--standard",
        choices=("v2", "v1"),
        default="v2",
        help="scoring standard; default: v2",
    )
    parser.add_argument("--runs-dir", type=Path, default=Path("runs"))
    parser.add_argument(
        "--results-dir",
        type=Path,
        help="score published run records instead of local run directories (v2 only)",
    )
    parser.add_argument(
        "--labels",
        help="comma-separated model labels; default: discover from the input",
    )
    parser.add_argument("--since", help="only run ids at or after this prefix")
    parser.add_argument("--pattern", help="only run ids matching this glob")
    parser.add_argument("--seeds", help="comma-separated seeds")
    parser.add_argument(
        "--common-seeds",
        action="store_true",
        help="keep only seeds scored by every selected model",
    )
    parser.add_argument(
        "--sequence-length",
        type=int,
        default=20,
        help="games per sequence for v2 diagnostics; default: 20",
    )
    parser.add_argument("--out", type=Path, help="write the score summary as JSON")
    args = parser.parse_args(argv)

    if args.standard == "v1" and args.results_dir is not None:
        parser.error("--results-dir requires --standard v2")

    wanted_labels = _split(args.labels)
    now = (
        datetime.now(timezone.utc)
        .isoformat(timespec="seconds")
        .replace("+00:00", "Z")
    )

    try:
        if args.standard == "v1":
            refs = discover_runs(
                args.runs_dir,
                labels=wanted_labels,
                since=args.since,
                pattern=args.pattern,
                seeds=_split(args.seeds),
            )
            if not refs:
                print(
                    f"score: no recorded runs matched under {args.runs_dir}",
                    file=sys.stderr,
                )
                return 1
            missing = sorted(set(wanted_labels) - {ref.label for ref in refs})
            if missing:
                print(
                    f"score: no runs found for labels: {', '.join(missing)}",
                    file=sys.stderr,
                )
                return 1
            models = _score_v1(refs)
            payload: dict[str, Any] = {
                "standard": STANDARD_V1,
                "generated_at": now,
                "models": models,
            }
        else:
            if args.results_dir is not None:
                groups, model_meta = _read_public_groups(
                    args.results_dir,
                    labels=wanted_labels,
                    since=args.since,
                    pattern=args.pattern,
                    seeds=_split(args.seeds),
                )
            else:
                refs = discover_runs(
                    args.runs_dir,
                    labels=wanted_labels,
                    since=args.since,
                    pattern=args.pattern,
                    seeds=_split(args.seeds),
                )
                if not refs:
                    print(
                        f"score: no recorded runs matched under {args.runs_dir}",
                        file=sys.stderr,
                    )
                    return 1
                groups = _local_groups(refs)
                model_meta = {}

            if not groups:
                print("score: no run records matched the selection", file=sys.stderr)
                return 1
            missing = sorted(set(wanted_labels) - set(groups))
            if missing:
                print(
                    f"score: no runs found for labels: {', '.join(missing)}",
                    file=sys.stderr,
                )
                return 1
            if args.common_seeds:
                groups = _common_seed_groups(groups)
                if not groups:
                    print(
                        "score: no seeds are scored by every selected model",
                        file=sys.stderr,
                    )
                    return 1

            models = _score_v2(groups, args.sequence_length, model_meta)
            payload = {
                "standard": STANDARD_V2,
                "standard_name": STANDARD_NAME_V2,
                "generated_at": now,
                "models": models,
            }
    except (OSError, ValueError) as exc:
        print(f"score: error: {exc}", file=sys.stderr)
        return 1

    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(
            json.dumps(payload, ensure_ascii=False, indent=1) + "\n",
            encoding="utf-8",
        )

    for label, entry in models.items():
        print(
            label,
            payload["standard"],
            "score=" + str(entry.get("score")),
            f"n={entry['runs_scored']}/{entry['runs_total']}",
            "skipped=" + str(len(entry["skipped"])),
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
