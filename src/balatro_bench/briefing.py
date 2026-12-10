"""Write the agent's briefing into a run directory without starting a run.

The container setup needs the same AGENTS.md the runner writes, but the runner
owns the game server too, which does not belong in the agent's container. This
module writes the briefing on its own so a harness can prepare a workspace.
"""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Sequence

from .runner import render_agents_md


def write_briefing(
    workspace: Path,
    *,
    seed: str,
    deck: str = "b_red",
    stake: int = 1,
    wiki: bool = False,
    max_steps: int | None = None,
    client: str = "pi",
) -> Path:
    workspace.mkdir(parents=True, exist_ok=True)
    path = workspace / "AGENTS.md"
    path.write_text(
        render_agents_md(
            seed=seed,
            deck=deck,
            stake=stake,
            wiki=wiki,
            max_steps=max_steps,
            client=client,
        ),
        encoding="utf-8",
    )
    return path


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m balatro_bench.briefing",
        description="Write AGENTS.md into a run directory.",
    )
    parser.add_argument("--workspace", type=Path, required=True)
    parser.add_argument("--seed", required=True)
    parser.add_argument("--deck", default="b_red")
    parser.add_argument("--stake", type=int, default=1)
    parser.add_argument("--wiki", action="store_true")
    parser.add_argument("--max-steps", type=int)
    parser.add_argument("--client", default="pi")
    args = parser.parse_args(argv)

    path = write_briefing(
        args.workspace,
        seed=args.seed,
        deck=args.deck,
        stake=args.stake,
        wiki=args.wiki,
        max_steps=args.max_steps,
        client=args.client,
    )
    print(path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
