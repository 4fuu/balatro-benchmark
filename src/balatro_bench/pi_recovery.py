"""Decide whether pi can safely resume the same game after a crash.

The container harness calls this while the game server is still alive. On
success it prints exactly one pi session id; on any unsafe or uncertain state
it prints a generic reason to stderr and exits nonzero. It never prints the
provider error text or any other log content.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path
from typing import Sequence

from .pi_segments import RecoveryError, recovery_session


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m balatro_bench.pi_recovery",
        description="Print the pi session id when a crashed game can resume safely.",
    )
    parser.add_argument("--run-dir", type=Path, required=True)
    parser.add_argument(
        "--run-token",
        default=os.environ.get("BALATRO_BENCH_RUN_TOKEN", ""),
        help="The per-run nonce the game server wrote into its start frame.",
    )
    args = parser.parse_args(argv)

    try:
        session = recovery_session(args.run_dir, args.run_token)
    except RecoveryError as exc:
        print(f"pi-recovery: not safe to resume: {exc}", file=sys.stderr)
        return 1
    print(session)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
