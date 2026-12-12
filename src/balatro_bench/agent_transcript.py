"""Rebuild a run's transcript from the agent's captured stdout.

Container runs keep the agent's event stream in compose.log but never write
transcript.json, which the export reads. This module replays that log through
the client's own parser so a container run exports the same shape as a local
one.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Sequence

from . import pi_client


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m balatro_bench.agent_transcript",
        description="Write transcript.json from a container run's compose.log.",
    )
    parser.add_argument("--log", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument(
        "--exit-code",
        type=int,
        default=None,
        help="The agent container's exit code, used to classify how pi ended.",
    )
    parser.add_argument(
        "--require-agent-exit",
        action="store_true",
        help="Exit nonzero unless the log proves a confirmed voluntary exit.",
    )
    args = parser.parse_args(argv)

    events = pi_client._events(args.log.read_text(encoding="utf-8", errors="replace"))
    final_text, tool_calls, usage = pi_client._collect(events)
    exit_state = (
        pi_client.classify_exit(events, args.exit_code)
        if args.exit_code is not None or args.require_agent_exit
        else None
    )
    error = (
        exit_state.reason
        if exit_state is not None and not exit_state.voluntary
        else None
    )
    args.out.write_text(
        json.dumps(
            {
                "schema": "balatro-bench/transcript/1",
                "client": "pi",
                "final_text": final_text,
                "tool_calls": tool_calls,
                "error": error,
                "usage": usage,
                "raw_events": events,
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    print(args.out)
    if args.require_agent_exit and (exit_state is None or not exit_state.voluntary):
        category = exit_state.status if exit_state is not None else "unknown"
        print(f"agent transcript: {category}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
