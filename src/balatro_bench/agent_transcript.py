"""Rebuild a run's transcript from the agent's captured stdout.

Container runs keep the agent's event stream in compose.log but never write
transcript.json, which the export reads. This module replays that log through
the client's own parser so a container run exports the same shape as a local
one. When pi was restarted on the same session, it discovers the segment logs
next to ``agent.log`` and requires every earlier segment to end at a safe
boundary before the final transcript can pass ``--require-agent-exit``.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Sequence

from . import pi_client, pi_segments


def _write(
    path: Path,
    *,
    final_text: str,
    tool_calls: list[dict[str, Any]],
    error: str | None,
    usage: dict[str, Any],
    raw_events: list[dict[str, Any]],
    **extra: Any,
) -> None:
    path.write_text(
        json.dumps(
            {
                "schema": "balatro-bench/transcript/1",
                "client": "pi",
                "final_text": final_text,
                "tool_calls": tool_calls,
                "error": error,
                "usage": usage,
                "raw_events": raw_events,
                **extra,
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )


def _recovered_error(archive: pi_segments.Archive) -> str | None:
    if any(not segment.recoverable for segment in archive.segments[:-1]):
        return "a pi continuation did not end at a safe boundary"
    if not archive.segments[-1].voluntary:
        return archive.segments[-1].ending.reason
    return None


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

    try:
        logs = pi_segments.segment_paths(args.log)
        if len(logs) == 1 and pi_segments.has_recovery_evidence(args.log.parent):
            raise pi_segments.RecoveryError(
                "the archive is missing a resume segment"
            )
    except pi_segments.RecoveryError as exc:
        print(f"agent transcript: {exc}", file=sys.stderr)
        return 2

    if len(logs) > 1:
        try:
            archive = pi_segments.load_archive(
                args.log, fallback_exit=args.exit_code
            )
        except pi_segments.RecoveryError as exc:
            print(f"agent transcript: {exc}", file=sys.stderr)
            return 2
        combined = [event for segment in archive.segments for event in segment.events]
        final_text, tool_calls, usage = pi_client._collect(combined)
        error = _recovered_error(archive)
        _write(
            args.out,
            final_text=final_text,
            tool_calls=tool_calls,
            error=error,
            usage=usage,
            raw_events=combined,
            session_id=archive.session_id,
            segments=[segment.summary for segment in archive.segments],
        )
        print(args.out)
        if args.require_agent_exit and error is not None:
            print("agent transcript: recovery did not end cleanly", file=sys.stderr)
            return 1
        return 0

    exit_path = pi_segments.exit_path(args.log)
    exit_code = args.exit_code
    if exit_path.is_file():
        try:
            recorded = pi_segments.read_exit_code(exit_path, None)
        except pi_segments.RecoveryError as exc:
            print(f"agent transcript: {exc}", file=sys.stderr)
            return 2
        if exit_code is not None and exit_code != recorded:
            print("agent transcript: the exit code does not match the log", file=sys.stderr)
            return 2
        exit_code = recorded

    events = pi_client._events(args.log.read_text(encoding="utf-8", errors="replace"))
    final_text, tool_calls, usage = pi_client._collect(events)
    if args.require_agent_exit and exit_code is None:
        error = "the agent exit code is missing"
    elif exit_code is not None or args.require_agent_exit:
        exit_state = pi_client.classify_exit(events, exit_code or 0)
        error = exit_state.reason if not exit_state.voluntary else None
    else:
        error = None
    _write(
        args.out,
        final_text=final_text,
        tool_calls=tool_calls,
        error=error,
        usage=usage,
        raw_events=events,
    )
    print(args.out)
    if args.require_agent_exit and error is not None:
        print("agent transcript: the agent did not stop voluntarily", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
