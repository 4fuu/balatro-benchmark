"""Rebuild a run's transcript from the agent's captured stdout.

Container runs keep the agent's event stream in compose.log but never write
transcript.json, which the export reads. This module replays that log through
the client's own parser so a container run exports the same shape as a local
one.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Sequence

from . import uat_client


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m balatro_bench.agent_transcript",
        description="Write transcript.json from a container run's compose.log.",
    )
    parser.add_argument("--log", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--client", default="uat")
    args = parser.parse_args(argv)

    if args.client != "uat":
        parser.error(f"no log parser for client {args.client!r}")
    events = uat_client._events(args.log.read_text(encoding="utf-8", errors="replace"))
    final_text, tool_calls, usage = uat_client._collect(events)
    args.out.write_text(
        json.dumps(
            {
                "final_text": final_text,
                "tool_calls": tool_calls,
                "error": None,
                "usage": usage,
                "raw_events": events,
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    print(args.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
