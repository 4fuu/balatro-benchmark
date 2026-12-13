"""Record and verify a run at the agent boundary.

The container harness calls :func:`request_agent_exit` only after pi's own
transcript proves a voluntary stop. The game server owns the result; this module
never invents game state. :func:`verify_run` is the harness-side check that the
copied result belongs to this run and that its event stream is complete.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any, Mapping, Sequence
from urllib import error, request

from .events import (
    INITIAL_EVENT,
    RESULT_EVENT,
    is_lifecycle,
    live_captured,
    read_event_stream,
    verified_events,
)
from .pi_segments import RecoveryError, verify_recovered_archive
from .runner import ResultError, validate_server_result

DEFAULT_CONTROL_URL = "http://127.0.0.1:8000/control/agent-exit"


def request_agent_exit(url: str, token: str, timeout: float = 30.0) -> dict[str, Any]:
    """Ask the live server to write its current state as an agent exit."""
    if not token:
        raise RuntimeError("BALATRO_BENCH_CONTROL_TOKEN is not set")
    call = request.Request(
        url,
        data=b"{}",
        method="POST",
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        },
    )
    try:
        with request.urlopen(call, timeout=timeout) as response:
            body = response.read().decode("utf-8")
    except error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace").strip()
        raise RuntimeError(f"server refused the agent exit ({exc.code}): {detail}") from exc
    except error.URLError as exc:
        raise RuntimeError(f"could not reach the game server: {exc.reason}") from exc
    except OSError as exc:
        raise RuntimeError(f"could not reach the game server: {exc}") from exc
    try:
        payload = json.loads(body)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"the game server returned invalid JSON: {exc}") from exc
    if not isinstance(payload, dict):
        raise RuntimeError("the game server returned a non-object result")
    return payload


def _result_path(directory: Path, *, require_live: bool) -> Path:
    if require_live:
        path = directory / "server-result.json"
        if not path.is_file():
            raise RuntimeError("official runs must carry server-result.json")
        return path
    for name in ("server-result.json", "result.json"):
        path = directory / name
        if path.is_file():
            return path
    raise RuntimeError("no server result was copied out of the run")


def verify_run(
    directory: Path,
    *,
    run_token: str | None = None,
    require_live: bool = False,
) -> dict[str, Any]:
    """The verified result for a copied run, or raise when it is untrustworthy.

    ``require_live`` is the official v2 contract: ``events.jsonl`` must carry
    lifecycle frames, ``server-result.json`` must exist, and a legacy enriched
    log or harness ``result.json`` copy is never substituted. It works without a
    fresh run token; the lifecycle result frame is the proof.
    """
    directory = Path(directory)
    if require_live:
        events = read_event_stream(directory / "events.jsonl")
        if events is None or not live_captured(events):
            raise RuntimeError("the run has no verified lifecycle event stream")
        if not is_lifecycle(events[0], INITIAL_EVENT) or not is_lifecycle(
            events[-1], RESULT_EVENT
        ):
            raise RuntimeError("the run has no lifecycle frames")
    else:
        events = verified_events(directory)
        if events is None:
            raise RuntimeError("the run has no verified live event stream")

    if run_token:
        run = events[0].get("run")
        run = run if isinstance(run, Mapping) else {}
        if run.get("token") != run_token:
            raise RuntimeError("the event stream belongs to a different run")

    path = _result_path(directory, require_live=require_live)
    try:
        result = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"could not read {path.name}: {exc}") from exc
    try:
        validate_server_result(result)
    except ResultError as exc:
        raise RuntimeError(f"{path.name} is not a valid result: {exc}") from exc

    final_state = events[-1].get("state")
    if not isinstance(final_state, Mapping):
        raise RuntimeError("the final event has no state frame")
    if final_state.get("state_hash") != result.get("state_hash"):
        raise RuntimeError("the result state_hash does not match the final event")

    finish = events[-1]
    if run_token and not is_lifecycle(finish, RESULT_EVENT):
        raise RuntimeError("the run has no final result frame")
    if is_lifecycle(finish, RESULT_EVENT):
        embedded = finish.get("result")
        if not isinstance(embedded, Mapping):
            raise RuntimeError("the final event has no embedded result")
        if path.name == "server-result.json":
            if result != dict(embedded):
                raise RuntimeError("server-result.json does not match the final event")
        else:
            for key, value in embedded.items():
                if result.get(key) != value:
                    raise RuntimeError(f"result field {key!r} does not match the final event")
    try:
        verify_recovered_archive(directory)
    except RecoveryError as exc:
        raise RuntimeError(str(exc)) from exc
    return result


def _summary(result: Mapping[str, Any]) -> str:
    return (
        f"verified: ended={result.get('ended')} "
        f"steps={result.get('steps')} max_ante={result.get('max_ante')} "
        f"tool_calls={result.get('tool_calls')}"
    )


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m balatro_bench.agent_exit",
        description="Record a confirmed agent exit, or verify a copied run.",
    )
    parser.add_argument(
        "--run-dir",
        type=Path,
        help="Verify this copied run directory instead of contacting a server.",
    )
    parser.add_argument(
        "--require-live",
        action="store_true",
        help="Require official v2 lifecycle frames and server-result.json.",
    )
    parser.add_argument(
        "--run-token",
        default=os.environ.get("BALATRO_BENCH_RUN_TOKEN", ""),
        help="The per-run nonce the game server wrote into its start frame.",
    )
    parser.add_argument(
        "--url",
        default=os.environ.get("BALATRO_BENCH_CONTROL_URL", DEFAULT_CONTROL_URL),
    )
    parser.add_argument(
        "--token",
        default=os.environ.get("BALATRO_BENCH_CONTROL_TOKEN", ""),
    )
    parser.add_argument("--timeout", type=float, default=30.0)
    args = parser.parse_args(argv)

    try:
        if args.run_dir is not None:
            result = verify_run(
                args.run_dir,
                run_token=args.run_token or None,
                require_live=args.require_live,
            )
            print(_summary(result))
            return 0
        result = request_agent_exit(args.url, args.token, args.timeout)
    except RuntimeError as exc:
        print(f"agent-exit: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(result, indent=2) + "\n", end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
