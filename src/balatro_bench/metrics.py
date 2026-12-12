"""Per-run base metrics read from the authoritative server record.

Promoted from the ad-hoc analysis script so tools/score.py and future
standards share one definition of the observable quantities.
"""

from __future__ import annotations

import json
import math
from pathlib import Path

from .events import verified_events


def clamp(v, lo=0.0, hi=1.0):
    return max(lo, min(hi, v))


def radar_metrics(events, result):
    """Raw radar inputs from verified events and a result.

    This reads no files, so publication never re-opens private compose logs.
    """
    ok = [
        event
        for event in events
        if event.get("kind") == "tool" and event.get("ok")
    ]
    plays = [event for event in ok if event.get("name") == "balatro_play_hand"]
    rounds = max(result.get("rounds_played") or 0, 1)
    depth = 9 if result.get("won") else max(result.get("max_ante") or 0, 1)
    plays_n = len(plays)
    disc_n = sum(1 for event in ok if event.get("name") == "balatro_discard_hand")
    select_n = sum(1 for event in ok if event.get("name") == "balatro_select_blind")
    skip_n = sum(1 for event in ok if event.get("name") == "balatro_skip_blind")
    shop_n = sum(
        1
        for event in ok
        if event.get("name")
        in {
            "balatro_buy_card",
            "balatro_sell_card",
            "balatro_reroll_shop",
            "balatro_reroll_boss",
            "balatro_buy_and_use",
        }
    )
    wiki_n = sum(1 for event in ok if event.get("name") == "balatro_wiki_search")
    cards = [
        len(event.get("arguments", {}).get("card_ids", []))
        for event in plays
        if isinstance(event.get("arguments"), dict)
    ]
    hand_types = [
        event["state"]["last_score"]["hand_type"]
        for event in plays
        if isinstance(event.get("state"), dict)
        and isinstance(event["state"].get("last_score"), dict)
        and int(event["state"].get("ante") or 0) >= 3
        and event["state"]["last_score"].get("hand_type")
    ]
    counts = {}
    for hand_type in hand_types:
        counts[hand_type] = counts.get(hand_type, 0) + 1
    focus = max(counts.values()) / len(hand_types) if hand_types else 0.0
    return {
        "discard_share": disc_n / max(plays_n + disc_n, 1),
        "skip_rate": skip_n / max(select_n + skip_n, 1),
        "shop_per_round": shop_n / rounds,
        "wiki_per_ante": wiki_n / depth,
        "focus": focus,
        "cards_per_play": sum(cards) / len(cards) if cards else 0.0,
    }


def run_metrics(d):
    directory = Path(d)
    result_path = directory / "server-result.json"
    if not result_path.is_file():
        result_path = directory / "result.json"
    with result_path.open(encoding="utf-8") as handle:
        r = json.load(handle)
    ev = verified_events(directory)
    if ev is None:
        raise ValueError(f"no verified event stream in {directory}")
    radar = radar_metrics(ev, r)
    ok = [e for e in ev if e.get("ok") and e.get("kind") == "tool"]
    n = lambda name: sum(1 for e in ok if e["name"] == name)
    plays = [e for e in ok if e["name"] == "balatro_play_hand"]
    scores = [e["state"]["last_score"]["total"] for e in plays if e["state"].get("last_score")]
    depth = 9 if r["won"] else r["max_ante"]
    rounds = max(r["rounds_played"], 1)
    calls = max(r["tool_calls"], 1)
    usage = {}
    compose_path = directory / "compose.log"
    if compose_path.is_file():
        text = compose_path.read_text(errors="replace")
        dec = json.JSONDecoder()
        i = 0
        while True:
            i = text.find('"usage":', i)
            if i < 0:
                break
            try:
                obj, _ = dec.raw_decode(text, i + len('"usage":'))
                if isinstance(obj, dict) and "lastCall" in obj:
                    usage = obj
            except Exception:
                pass
            i += 8
    tokens_out = usage.get("completionTokens", 0)
    plays_n = len(plays)
    shop = n("balatro_buy_card") + n("balatro_sell_card") + n("balatro_reroll_shop") + n("balatro_reroll_boss") + n("balatro_buy_and_use")
    # Guide-grounded indicators (Guide: General strategy / Guide: Scaling).
    early_holds, early_cash = 0, 0
    prev_dollars = None
    for e in ok:
        if e["name"] == "balatro_cash_out" and e["state"]["ante"] <= 2:
            early_cash += 1
            if prev_dollars is not None and prev_dollars >= 25:
                early_holds += 1
        prev_dollars = e["state"]["dollars"]
    early_sel = sum(1 for e in ok if e["name"] in ("balatro_select_blind", "balatro_skip_blind") and e["state"]["ante"] <= 2)
    early_skip = sum(1 for e in ok if e["name"] == "balatro_skip_blind" and e["state"]["ante"] <= 2)
    by_ante = {}
    for e in plays:
        if e["state"].get("last_score"):
            by_ante.setdefault(e["state"]["ante"], []).append(e["state"]["last_score"]["total"])
    pts = sorted((a, math.log10(sum(v) / len(v) + 1)) for a, v in by_ante.items())
    slope = 0.0
    if len(pts) >= 2:
        mx = sum(p[0] for p in pts) / len(pts)
        my = sum(p[1] for p in pts) / len(pts)
        den = sum((p[0] - mx) ** 2 for p in pts)
        slope = sum((p[0] - mx) * (p[1] - my) for p in pts) / den if den else 0.0
    wiki_buy = 0
    for i, e in enumerate(ok):
        if e["name"] == "balatro_wiki_search":
            for nxt in ok[i + 1:i + 4]:
                if nxt["name"] in ("balatro_buy_card", "balatro_buy_and_use", "balatro_use_consumable"):
                    wiki_buy += 1
                    break
    return {
        "seed": r["seed"],
        "depth": depth,
        "won": r["won"],
        "rounds": rounds,
        "calls": calls,
        "invalid_rate": r["invalid_tool_calls"] / calls,
        "calls_per_ante": calls / depth,
        "mean_hand": sum(scores) / len(scores) if scores else 0,
        "cards_per_play": radar["cards_per_play"],
        "discard_share": radar["discard_share"],
        "plays_per_round": plays_n / rounds,
        "shop_per_round": radar["shop_per_round"],
        "wiki_per_ante": radar["wiki_per_ante"],
        "skip_rate": radar["skip_rate"],
        "tokens_out_per_round": tokens_out / rounds,
        "dollars": r.get("dollars", 0),
        "interest": early_holds / early_cash if early_cash else 0,
        "early_skip": early_skip / early_sel if early_sel else 0,
        "focus": radar["focus"],
        "slope": slope,
        "hands_per_round": plays_n / rounds,
        "invest": (shop + n("balatro_use_consumable")) / depth,
        "wiki_decision": wiki_buy / max(n("balatro_buy_card") + n("balatro_buy_and_use"), 1),
    }


