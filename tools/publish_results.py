"""Publish recorded runs as the canonical public results/v1 bundle."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Sequence

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from balatro_bench.publish import load_model_meta, publish_results  # noqa: E402


def _split(value: str | None) -> list[str]:
    return [item.strip() for item in (value or "").split(",") if item.strip()]


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="tools/publish_results.py",
        description="Publish local runs as the public results/v1 bundle.",
    )
    parser.add_argument("--runs-dir", type=Path, default=Path("runs"))
    parser.add_argument(
        "--labels",
        help="comma-separated model labels; default: discover from run directories",
    )
    parser.add_argument("--since", help="only run ids at or after this prefix")
    parser.add_argument("--pattern", help="only run ids matching this glob")
    parser.add_argument("--seeds", help="comma-separated seeds")
    parser.add_argument(
        "--model-meta",
        type=Path,
        help="JSON object mapping label to {name, provider, model_id}",
    )
    parser.add_argument("--batch-id", help="batch id; default: generated timestamp")
    parser.add_argument("--out", type=Path, default=Path("results/v1"))
    parser.add_argument(
        "--merge",
        action="store_true",
        help="append or update models without dropping the existing bundle",
    )
    parser.add_argument("--source-commit", help="commit recorded in the manifest")
    parser.add_argument("--client", help="client adapter recorded in the manifest")
    args = parser.parse_args(argv)

    try:
        meta = load_model_meta(args.model_meta)
        summary = publish_results(
            args.runs_dir,
            labels=_split(args.labels),
            since=args.since,
            pattern=args.pattern,
            seeds=_split(args.seeds),
            model_meta=meta,
            batch_id=args.batch_id,
            out=args.out,
            merge=args.merge,
            source_commit=args.source_commit,
            client=args.client,
        )
    except (OSError, ValueError) as exc:
        print(f"publish_results: error: {exc}", file=sys.stderr)
        return 1

    print(
        f"{summary['out']}: models {', '.join(summary['published_models'])}; "
        f"{summary['runs_total']} runs "
        f"({summary['runs_scored']} scored, {len(summary['skipped'])} skipped), "
        f"batch {summary['batch_id']}"
        + (" merged" if summary["merged"] else "")
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
