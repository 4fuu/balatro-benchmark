"""Command-line entry point for the benchmark."""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path
from typing import Sequence

from .clients import adapter_names, list_adapters
from .export import export_runs
from .runner import RunArtifact, RunConfig, RunError, run_once


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="balatro-bench",
        description="Run a Balatro agent benchmark through an MCP server.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    run = subparsers.add_parser("run", help="play one or more seeds")
    run.add_argument(
        "--client",
        required=True,
        choices=adapter_names(),
        help="client adapter name; see list-clients",
    )
    run.add_argument(
        "--client-config",
        type=Path,
        help=(
            "the client's own configuration, passed through untouched: "
            "for pi, a directory holding models.json; the adapter adds "
            "the MCP server entry itself"
        ),
    )
    seeds = run.add_mutually_exclusive_group(required=True)
    seeds.add_argument("--seed", type=_seed, help="seed for a single run")
    seeds.add_argument(
        "--seeds",
        type=_seed_list,
        help="comma-separated seeds; runs each seed and prints one summary table",
    )
    run.add_argument("--deck", default="b_red", help="deck key (default: b_red)")
    run.add_argument("--stake", type=_positive_int, default=1, help="stake number (default: 1)")
    run.add_argument("--max-steps", type=_positive_int, help="tool-call budget for the run")
    run.add_argument("--wiki-dir", type=Path, help="directory holding the offline wiki")
    run.add_argument("--runs-dir", type=Path, default=Path("runs"), help="output directory")
    run.set_defaults(handler=_cmd_run)

    listing = subparsers.add_parser("list-clients", help="list registered client adapters")
    listing.set_defaults(handler=_cmd_list_clients)

    exporting = subparsers.add_parser(
        "export",
        help="export recorded runs as JSONL and CSV, with no aggregation",
    )
    exporting.add_argument(
        "--runs-dir", type=Path, default=Path("runs"), help="directory holding recorded runs"
    )
    exporting.add_argument(
        "--out", type=Path, required=True, help="directory to write the export into"
    )
    exporting.set_defaults(handler=_cmd_export)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.handler(args))
    except (RunError, OSError) as exc:
        print(f"balatro-bench: error: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("balatro-bench: interrupted", file=sys.stderr)
        return 130


def _cmd_run(args: argparse.Namespace) -> int:
    seeds = [args.seed] if args.seed is not None else list(args.seeds)
    artifacts: list[RunArtifact] = []
    for seed in seeds:
        print(f"running seed {seed} with client {args.client}...", file=sys.stderr)
        try:
            artifact = run_once(
                RunConfig(
                    client=args.client,
                    seed=seed,
                    deck=args.deck,
                    stake=args.stake,
                    max_steps=args.max_steps,
                    wiki_dir=args.wiki_dir,
                    runs_dir=args.runs_dir,
                    client_config=args.client_config,
                )
            )
        except RunError as exc:
            raise RunError(f"seed {seed}: {exc}") from exc
        artifacts.append(artifact)
    print(format_summary(artifacts))
    for artifact in artifacts:
        print(f"result: {artifact.result_path}")
    return 0


def _cmd_list_clients(args: argparse.Namespace) -> int:
    adapters = list_adapters()
    if not adapters:
        print("no clients registered")
        return 0
    width = max(len(name) for name, _ in adapters)
    for name, description in adapters:
        print(f"{name.ljust(width)}  {description}".rstrip())
    return 0


def _cmd_export(args: argparse.Namespace) -> int:
    summary = export_runs(args.runs_dir, args.out)
    print(f"exported to {summary.out_dir}")
    for name, count in summary.counts.items():
        print(f"  {name}: {count}")
    return 0


def format_summary(artifacts: Sequence[RunArtifact]) -> str:
    """Render the per-seed table used by ``run``."""
    headers = [
        "seed",
        "ended",
        "max ante",
        "rounds",
        "best hand",
        "tool calls",
        "invalid calls",
        "wall time",
    ]
    rows: list[list[str]] = []
    for artifact in artifacts:
        result = artifact.result
        best_hand = str(result["best_hand"])
        if result.get("best_hand_name"):
            best_hand = f"{best_hand} ({result['best_hand_name']})"
        rows.append(
            [
                str(result["seed"]),
                str(result["ended"]),
                str(result["max_ante"]),
                str(result["rounds_played"]),
                best_hand,
                str(result["tool_calls"]),
                str(result["invalid_tool_calls"]),
                f"{artifact.wall_time_seconds:.2f}s",
            ]
        )

    widths = [len(header) for header in headers]
    for row in rows:
        for index, cell in enumerate(row):
            widths[index] = max(widths[index], len(cell))

    right_aligned = {2, 3, 5, 6, 7}

    def render(cells: list[str]) -> str:
        padded = [
            cell.rjust(widths[index]) if index in right_aligned else cell.ljust(widths[index])
            for index, cell in enumerate(cells)
        ]
        return "  ".join(padded).rstrip()

    lines = [render(headers), "  ".join("-" * width for width in widths).rstrip()]
    lines.extend(render(row) for row in rows)
    return "\n".join(lines)


def _seed(value: str) -> str:
    seed = value.strip()
    if not seed:
        raise argparse.ArgumentTypeError("seed must not be empty")
    return seed


def _seed_list(value: str) -> list[str]:
    seeds = [part.strip() for part in value.split(",") if part.strip()]
    if not seeds:
        raise argparse.ArgumentTypeError("expected at least one seed")
    return seeds


def _positive_int(value: str) -> int:
    try:
        number = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"expected an integer, got {value!r}") from exc
    if number < 1:
        raise argparse.ArgumentTypeError("value must be at least 1")
    return number


if __name__ == "__main__":
    raise SystemExit(main())
