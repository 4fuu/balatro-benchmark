"""Replay a recorded run through the engine to enrich its events with state.

The recorded events carry the full ordered action log and a per-step state
hash, and the seed fixes every random draw, so a run can be replayed offline
with no model calls. Each replayed step is checked against the recorded hash;
only matching runs get an enriched event stream (card faces and debuff flags,
joker order, hand levels, shop offers, consumable names, tags). Runs whose
replay diverges are reported and left untouched.
"""

from __future__ import annotations

import argparse
import json
import re
from datetime import datetime, timezone
from collections import Counter
from itertools import combinations, permutations
import tempfile
from pathlib import Path
from typing import Any, Mapping, Sequence

from . import render
from .server import BenchServer, Config

GAME_TOOLS_SKIP = frozenset({"balatro_wiki_search"})

# Card ids are seeded per run by a view key that was never recorded, so recorded
# ids cannot be reproduced. The agent's own resource reads list every id next to
# its card label; those listings, in timestamp order, translate recorded ids to
# identities that the replay can locate in its own lists.
SECTION_AREAS = (
    ("## Hand", "hand"),
    ("# Hand", "hand"),
    ("## Jokers", "jokers"),
    ("## Consumables", "consumables"),
    ("## Cards for sale", "shop_jokers"),
    ("## Boosters", "shop_boosters"),
    ("## Vouchers", "shop_vouchers"),
    ("## Cards", "pack"),
)
LINE_RE = re.compile(r"^- `(\d+)` (.+)$")
ID_AREAS = {
    "hand": ("hand",),
    "jokers": ("jokers",),
    "consumables": ("consumables",),
    "shop_jokers": ("shop", "jokers"),
    "shop_boosters": ("shop", "boosters"),
    "shop_vouchers": ("shop", "vouchers"),
    "pack": ("pack", "cards"),
}


def parse_listings(text: str) -> dict[str, list[tuple[int, str]]]:
    areas: dict[str, list[tuple[int, str]]] = {}
    current = None
    for line in text.splitlines():
        if line.startswith("#"):
            current = next((a for h, a in SECTION_AREAS if line.startswith(h)), None)
            continue
        m = LINE_RE.match(line)
        if m and current:
            areas.setdefault(current, []).append((int(m.group(1)), m.group(2).strip()))
    return areas


READ_RESOURCES = frozenset({"turn", "hand", "shop", "pack", "consumables", "jokers", "deck"})


def _iso(ms: Any) -> str:
    """pi stamps tool results in epoch milliseconds; the server uses ISO."""
    try:
        return datetime.fromtimestamp(float(ms) / 1000, tz=timezone.utc).isoformat()
    except (TypeError, ValueError, OSError):
        return ""


def _client_listings(run_dir: Path) -> list[tuple[str, str]]:
    """(timestamp, text) of every tool result the agent saw, in any client format."""
    path = run_dir / "transcript.json"
    if not path.is_file():
        return []
    raw = json.loads(path.read_text(encoding="utf-8")).get("raw_events") or []
    out: list[tuple[str, str]] = []
    for e in raw:
        if e.get("kind") == "tool_result":  # uat
            out.append((str(e.get("at") or ""), str(e.get("output") or "")))
        elif e.get("type") == "message_end":  # pi
            message = e.get("message") or {}
            if message.get("role") != "toolResult":
                continue
            text = "\n".join(
                str(block.get("text") or "")
                for block in message.get("content") or []
                if block.get("type") == "text"
            )
            out.append((_iso(message.get("timestamp")), text))
    return out


def build_id_timeline(run_dir: Path, events: Sequence[Mapping[str, Any]]) -> list[tuple[str, dict[str, list[tuple[int, str]]]]]:
    """Anchor each parsed listing to the resource read that produced it.

    A result arrives after the move it describes, so its own timestamp lags the
    reads and moves inside it; anchoring to the last read before the output
    keeps the id map current at the moment each move was made.
    """
    reads = [e["ts"] for e in events if e["kind"] == "resource" and e.get("name") in READ_RESOURCES]
    timeline = []
    for at, text in _client_listings(run_dir):
        listings = parse_listings(text)
        if not listings:
            continue
        anchor = max((t for t in reads if t < at), default=at)
        timeline.append((anchor, listings))
    timeline.sort(key=lambda x: x[0])
    return timeline


def _replay_list(view: Mapping[str, Any], area: str) -> list[Mapping[str, Any]]:
    path = ID_AREAS[area]
    node: Any = view
    for key in path:
        node = (node or {}).get(key) if isinstance(node, Mapping) else None
    return node or []


def translate(args, view, ident_map, label_map):
    out = dict(args)
    taken: dict[str, set[int]] = {}

    def find(area, cid):
        lst = _replay_list(view, area)
        used = taken.setdefault(area, set())
        bound = bind_global.get(cid)
        if bound is not None:
            return next((i for i, c in enumerate(lst) if i not in used and c.get("id") == bound), None)
        if cid in ident_map:
            want = ident_map[cid]
            return next((i for i, c in enumerate(lst) if i not in used and ident(c) == want), None)
        if cid in label_map:
            _, label = label_map[cid]
            norm = lambda t: t.replace(" · DEBUFFED", "")
            hit = next((i for i, c in enumerate(lst) if i not in used
                        and norm(render.card_label(c, include_ability=True)) == norm(label)), None)
            if hit is None:
                hit = next((i for i, c in enumerate(lst) if i not in used
                            and render.card_label(c, include_ability=False).split(" · ")[0] == label.split(" · ")[0]), None)
            return hit
        return None

    field_areas = {
        "card_ids": ("hand",),
        "order": ("hand", "jokers"),
        "target_ids": ("hand", "jokers", "consumables"),
    }
    for field in ("card_ids", "order", "target_ids"):
        if not args.get(field):
            continue
        ids = []
        for cid in args[field]:
            hit = None
            for area in field_areas[field]:
                i = find(area, int(cid))
                if i is not None:
                    hit = (area, i)
                    break
            if hit is None:
                raise ValueError(f"card {cid} unmapped")
            area, i = hit
            taken[area].add(i)
            ids.append(_replay_list(view, area)[i]["id"])
        out[field] = ids
    if args.get("card_id") is not None:
        cid = int(args["card_id"])
        hit = None
        for area in ("consumables", "jokers", "shop_jokers", "shop_boosters", "shop_vouchers", "pack", "hand"):
            i = find(area, cid)
            if i is not None:
                hit = (area, i)
                break
        if hit is None:
            raise ValueError(f"card {cid} unmapped")
        area, i = hit
        out["card_id"] = _replay_list(view, area)[i]["id"]
    return out


NEEDS_IDS = frozenset({
    "balatro_play_hand", "balatro_discard_hand", "balatro_reorder_hand",
    "balatro_reorder_jokers", "balatro_sell_card", "balatro_use_consumable",
    "balatro_buy_card", "balatro_buy_and_use", "balatro_redeem_voucher",
    "balatro_open_booster", "balatro_pick_pack_card",
})


def ident(c: Mapping[str, Any]) -> tuple:
    return (c.get("suit"), c.get("rank"), c.get("key"), c.get("edition"), c.get("seal"))


PRIMARY_AREA = {
    "balatro_play_hand": ("hand",),
    "balatro_discard_hand": ("hand",),
    "balatro_buy_card": ("shop_jokers", "shop_boosters", "shop_vouchers"),
    "balatro_buy_and_use": ("shop_jokers", "shop_boosters", "shop_vouchers"),
    "balatro_redeem_voucher": ("shop_vouchers",),
    "balatro_open_booster": ("shop_boosters",),
    "balatro_use_consumable": ("consumables",),
    "balatro_pick_pack_card": ("pack",),
    "balatro_sell_card": ("jokers", "consumables"),
}


def _card(c: Mapping[str, Any]) -> dict[str, Any]:
    return {k: c.get(k) for k in ("id", "rank", "suit", "key", "debuff", "edition", "seal", "face_down")}


def _snapshot(server: BenchServer) -> dict[str, Any]:
    v = server.engine.view()
    game = v.get("game") or {}
    return {
        "phase": v.get("phase"),
        "ante": game.get("ante"),
        "round": (v.get("current_round") or {}).get("round"),
        "dollars": game.get("dollars"),
        "hand": [_card(c) for c in v.get("hand") or []],
        "jokers": [
            {k: j.get(k) for k in ("id", "key", "name", "edition", "stickers")}
            for j in v.get("jokers") or []
        ],
        "consumables": [
            {k: c.get(k) for k in ("id", "key", "name")} for c in v.get("consumables") or []
        ],
        "hand_levels": {t: h.get("level") for t, h in (v.get("hands") or {}).items()},
        "vouchers": [
            voucher if isinstance(voucher, str) else {k: voucher.get(k) for k in ("key", "name")}
            for voucher in v.get("vouchers") or []
        ],
        "shop": v.get("shop"),
        "tags": v.get("tags"),
        "last_score": v.get("last_score"),
        "blind": {k: (v.get("blind") or {}).get(k) for k in ("key", "name", "chips")},
    }


def _apply_unmapped(server, tools, f, view, future, prefix, ident_map, label_map):
    name = f["name"]
    want = (f.get("state") or {}).get("state_hash")
    hand = view.get("hand") or []
    if name == "balatro_play_hand":
        want_score = (f.get("state") or {}).get("last_score") or {}
        cands = [
            perm for perm in permutations(range(len(hand)), len(f["arguments"].get("card_ids") or []))
            if (lambda pv: pv.total == want_score.get("total")
                and getattr(pv, "hand_type", None) == want_score.get("hand_type"))(server.engine._game.preview_play(perm))
        ]
        multi = True
    elif name == "balatro_discard_hand":
        cands = list(combinations(range(len(hand)), len(f["arguments"].get("card_ids") or [])))
        multi = True
    else:
        cands = [(area, i) for area in PRIMARY_AREA.get(name, ()) for i in range(len(_replay_list(view, area)))]
        multi = False
    first = True
    for cand in cands:
        if not first:
            _rebuild(server, tools, prefix)
        first = False
        args = dict(f["arguments"])
        if multi:
            args["card_ids"] = [hand[i]["id"] for i in cand]
        else:
            area, i = cand
            args["card_id"] = _replay_list(view, area)[i]["id"]
        try:
            tools[name].fn(**args)
        except Exception:
            return False
        if server.engine.state_hash() != want:
            continue
        return True
    return False


def _discard_lookahead(config, view_key, tools, prefix, future, ident_map, label_map):
    """Verify a discard on a clone: prefix ends with the discard under test."""
    ident_map = ident_map if ident_map is not None else ident_map_global
    label_map = label_map or {}
    clone = _fresh(config, view_key=view_key)
    ct = clone.mcp._tool_manager._tools
    for n, a in prefix:
        ct[n].fn(**a)
    for f in future:
        if f["kind"] != "tool" or not f.get("ok") or f["name"] in GAME_TOOLS_SKIP:
            continue
        view = clone.engine.view()
        if f["name"] == "balatro_play_hand":
            want = (f.get("state") or {}).get("last_score") or {}
            hand = view.get("hand") or []
            k = len(f["arguments"].get("card_ids") or [])
            return any(
                (lambda pv: pv.total == want.get("total")
                 and getattr(pv, "hand_type", None) == want.get("hand_type"))(clone.engine._game.preview_play(perm))
                for perm in permutations(range(len(hand)), k)
            )
        try:
            fa = translate(f["arguments"], view, ident_map, label_map) if f["name"] in NEEDS_IDS else f["arguments"]
        except ValueError:
            if not _apply_unmapped(clone, ct, f, view, future[future.index(f) + 1:], prefix, ident_map, label_map):
                return False
            continue
        try:
            ct[f["name"]].fn(**fa)
        except Exception:
            return False
        if clone.engine.state_hash() != (f.get("state") or {}).get("state_hash"):
            return False
    return True


def _rebuild(server, tools, prefix):
    fresh = _fresh(server.config, view_key=server.engine.view_key)
    for n, a in prefix:
        fresh.mcp._tool_manager._tools[n].fn(**a)
    server.engine = fresh.engine
    server.tool_calls = fresh.tool_calls
    server.invalid_tool_calls = fresh.invalid_tool_calls
    server.last_action = fresh.last_action
    server.ended_reason = fresh.ended_reason
    server._ended = fresh._ended


def _oracle(server, tools, prefix, e, view, future=(), ident_map=None, label_map=None):
    """Resolve unmapped or wrong card picks by matching the recorded state hash."""
    name = e["name"]
    want_hash = (e.get("state") or {}).get("state_hash")
    hand = view.get("hand") or []
    ids = e["arguments"].get("card_ids") or []
    pristine = True
    if name == "balatro_play_hand":
        want = (e.get("state") or {}).get("last_score") or {}
        cands = [
            perm for perm in permutations(range(len(hand)), len(ids))
            if (lambda pv: pv.total == want.get("total")
                and getattr(pv, "hand_type", None) == want.get("hand_type"))(server.engine._game.preview_play(perm))
        ]
        kind = "multi"
    elif name == "balatro_discard_hand":
        cands = list(combinations(range(len(hand)), len(ids)))
        kind = "discard"
    else:
        cands = []
        for area in PRIMARY_AREA.get(name, ()):
            cands += [(area, i) for i in range(len(_replay_list(view, area)))]
        kind = "single"
    for cand in cands:
        if not pristine:
            _rebuild(server, tools, prefix)
        pristine = False
        args = dict(e["arguments"])
        if kind in ("multi", "discard"):
            args["card_ids"] = [hand[i]["id"] for i in cand]
        else:
            area, i = cand
            args["card_id"] = _replay_list(view, area)[i]["id"]
        try:
            tools[name].fn(**args)
        except Exception:
            continue
        if server.engine.state_hash() != want_hash:
            continue
        if kind in ("multi", "discard"):
            for cid, i in zip(ids, cand):
                ident_map_global[int(cid)] = ident(hand[i])
        else:
            area, i = cand
            ident_map_global[int(e["arguments"]["card_id"])] = ident(_replay_list(view, area)[i])
        return args
    raise ValueError(f"oracle found no match for seq {e['seq']}")


ident_map_global: dict[int, tuple] = {}
#: Recorded card id -> the replay engine's card id, bound by list position.
bind_global: dict[int, str] = {}


def _face(label: str) -> str:
    return label.replace(" · DEBUFFED", "").split(" · ")[0].strip()


_TMP_DIRS: list[str] = []


def _fresh(config, view_key=None):
    tmp = tempfile.mkdtemp(prefix="balatro-replay-")
    _TMP_DIRS.append(tmp)
    from .engine import Engine
    engine = Engine(config.seed, deck=config.deck, stake=config.stake, view_key=view_key)
    return BenchServer(Config(seed=config.seed, run_dir=Path(tmp), deck=config.deck, stake=config.stake), engine=engine, wiki=None)


def replay_run(run_dir: Path) -> dict[str, Any]:
    result = json.loads((run_dir / "server-result.json").read_text(encoding="utf-8"))
    events = [json.loads(l) for l in (run_dir / "events.jsonl").read_text(encoding="utf-8").splitlines()]
    with tempfile.TemporaryDirectory(prefix="balatro-replay-") as tmp:
        server = BenchServer(
            Config(seed=result["seed"], run_dir=Path(tmp), deck=result["deck"], stake=result["stake"]),
            wiki=None,
        )
    tools = server.mcp._tool_manager._tools
    timeline = build_id_timeline(run_dir, events)
    tl = 0
    label_map: dict[int, tuple[str, str]] = {}
    ident_map = ident_map_global
    ident_map.clear()
    bind_global.clear()
    cand: dict[int, set] = {}
    prefix: list[tuple[str, dict]] = []
    enriched: list[dict[str, Any]] = []
    mismatches: list[int] = []
    report_error = ""
    applied = 0
    for i, e in enumerate(events):
        out = dict(e)
        while tl < len(timeline) and timeline[tl][0] <= (e.get("ts") or ""):
            for area, entries in timeline[tl][1].items():
                lst = _replay_list(server.engine.view(), area)
                if len(lst) == len(entries) and all(
                    _face(label) == _face(render.card_label(card, include_ability=False))
                    for (_, label), card in zip(entries, lst)
                ):
                    for (cid, _label), card in zip(entries, lst):
                        bind_global[int(cid)] = card["id"]
                for cid, label in entries:
                    label_map[cid] = (area, label)
            tl += 1
        if e["kind"] == "tool" and e.get("ok") and e["name"] not in GAME_TOOLS_SKIP:
            view = server.engine.view()
            pre = None
            before = {area: [ident(c) for c in _replay_list(view, area)] for area in ID_AREAS}
            fn = tools[e["name"]].fn
            try:
                args = e["arguments"]
                if e["name"] in NEEDS_IDS:
                    try:
                        args = translate(args, view, ident_map, label_map)
                    except ValueError:
                        if e["name"] not in NEEDS_IDS:
                            raise
                        args = _oracle(server, tools, prefix, e, view, events[i + 1:], ident_map, label_map)
                        fn = None
                if e["name"] in ("balatro_play_hand", "balatro_discard_hand"):
                    ids = args.get("card_ids", [])
                    pre = {
                        "played_labels": [
                            render.card_label(c, include_ability=False).split(" · ")[0]
                            for c in view.get("hand") or [] if c["id"] in ids
                        ],
                        "debuffed_labels": [
                            render.card_label(c, include_ability=False).split(" · ")[0]
                            for c in view.get("hand") or [] if c.get("debuff")
                        ],
                    }
                if fn is not None:
                    fn(**args)
            except Exception as exc:
                mismatches.append(e["seq"])
                report_error = f"seq {e['seq']} {e['name']}: {str(exc)[:160]}"
                break
            prefix.append((e["name"], args))
            # Pin recorded ids to physical cards from what the action removed.
            # Constraints accumulate across steps: an id keeps its candidate set
            # until it is resolved, so a later, unambiguous step can settle it.
            areas = PRIMARY_AREA.get(e["name"], ())
            if areas:
                after = {area: [ident(c) for c in _replay_list(server.engine.view(), area)] for area in areas}
                pool = []
                for area in areas:
                    left = Counter(before[area])
                    for it in after[area]:
                        if left[it] > 0:
                            left[it] -= 1
                        else:
                            pool.append(it)
                primary = list(e["arguments"].get("card_ids") or [])
                if e["arguments"].get("card_id") is not None:
                    primary.append(e["arguments"]["card_id"])
                universe = set()
                for area in areas:
                    universe |= set(before[area])
                # An id listed in a result the agent saw before this step can
                # only be a card that existed then; keep that bound.
                for cid in primary:
                    cid = int(cid)
                    known = cand.get(cid)
                    cand[cid] = (known & universe) if known is not None else set(universe)
                for cid in list(e["arguments"].get("target_ids") or []):
                    cid = int(cid)
                    uni = set(before["hand"]) | set(before["jokers"]) | set(before["consumables"])
                    known = cand.get(cid)
                    cand[cid] = (known & uni) if known is not None else uni
                changed = True
                while changed and pool:
                    changed = False
                    for cid in primary:
                        cid = int(cid)
                        if cid in ident_map:
                            continue
                        opts = cand.get(cid, set()) & set(pool)
                        if len(opts) == 1:
                            it = next(iter(opts))
                            ident_map[cid] = it
                            pool.remove(it)
                            for other in cand:
                                cand[other].discard(it)
                            changed = True
                    for it in list(pool):
                        owners = [int(c) for c in primary if int(c) not in ident_map and it in cand.get(int(c), set())]
                        if len(owners) == 1:
                            ident_map[owners[0]] = it
                            pool.remove(it)
                            for other in cand:
                                cand[other].discard(it)
                            changed = True
            applied += 1
            want = (e.get("state") or {}).get("state_hash")
            got = server.engine.state_hash()
            if want != got:
                mismatches.append(e["seq"])
            snap = _snapshot(server)
            if pre is not None:
                snap["pre"] = pre
            out["replay"] = snap
        enriched.append(out)
    final = server.engine.result()
    report = {
        "run": run_dir.name,
        "steps": applied,
        "mismatches": mismatches,
        "error": report_error,
        "final_match": {
            "max_ante": final["max_ante"] == result["max_ante"],
            "best_hand": final["best_hand"] == result["best_hand"],
            "won": final["won"] == result["won"],
        },
    }
    if not mismatches and all(report["final_match"].values()):
        (run_dir / "events.enriched.jsonl").write_text(
            "".join(json.dumps(e, ensure_ascii=False) + "\n" for e in enriched), encoding="utf-8"
        )
    (run_dir / "replay-report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    import shutil
    for tmp in _TMP_DIRS:
        shutil.rmtree(tmp, ignore_errors=True)
    _TMP_DIRS.clear()
    return report


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m balatro_bench.replay",
        description="Replay recorded runs and write events.enriched.jsonl where the hash chain matches.",
    )
    parser.add_argument("--run", type=Path, action="append", default=[])
    parser.add_argument("--runs-dir", type=Path)
    parser.add_argument("--labels", default="")
    parser.add_argument("--since", default="")
    args = parser.parse_args(argv)

    dirs = list(args.run)
    if args.runs_dir:
        labels = [l for l in args.labels.split(",") if l]
        for d in sorted(args.runs_dir.iterdir()):
            if not d.is_dir() or not (d / "server-result.json").is_file():
                continue
            if args.since and d.name < args.since:
                continue
            if labels and not any(f"-{l}-" in d.name for l in labels):
                continue
            dirs.append(d)
    bad = 0
    for d in dirs:
        r = replay_run(d)
        ok = not r["mismatches"] and all(r["final_match"].values())
        bad += 0 if ok else 1
        print(("OK  " if ok else "BAD "), d.name, "steps", r["steps"], "mismatches", len(r["mismatches"]))
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
