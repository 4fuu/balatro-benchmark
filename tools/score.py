"""v4 composite score over enriched runs.

17 axes in four groups (weights sum to 1.00); model score = mean run score
+ 5 * worst-run depth / 9. Requires events.enriched.jsonl (see
balatro_bench.replay) plus the curated mechanics tables in data/. Runs
without an enriched stream are skipped and reported, never scored on less.
"""

from __future__ import annotations

import json
import math
import statistics
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from balatro_bench.metrics import clamp, run_metrics  # noqa: E402

BOSSES = json.loads((ROOT / "data" / "boss_debuffs.json").read_text(encoding="utf-8"))
JOKERS = json.loads((ROOT / "data" / "joker_mechanics.json").read_text(encoding="utf-8"))
CONSUMABLES = json.loads((ROOT / "data" / "consumable_kinds.json").read_text(encoding="utf-8"))
import re as _re
CONSUMABLE_BY_KEY = {f"c_{_re.sub(r'[^a-z0-9]+', '_', n.lower()).strip('_')}": v for n, v in CONSUMABLES.items()}

W = {"depth": .12, "scaling": .08, "level_growth": .05,
     "clear_eff": .05, "call_eff": .04, "token_eff": .04, "boss_eff": .04, "stability": .03,
     "boss_clear": .07, "debuff_avoid": .08, "pivot": .06, "boss_memory": .04,
     "lineup_balance": .06, "order_correct": .04, "planet_align": .05,
     "growth_invest": .05, "play_habit": .05, "economy": .05}
RADAR = ["discard", "skip", "shop", "wiki", "interest", "focus", "cards_per_play", "hands_per_round"]
SUIT_OF = {"♥": "Hearts", "♣": "Clubs", "♦": "Diamonds", "♠": "Spades"}


def js_div(p: Counter, q: Counter) -> float:
    keys = set(p) | set(q)
    if not keys:
        return 0.0
    tp, tq = sum(p.values()), sum(q.values())
    if not tp or not tq:
        return 0.0
    m = {k: (p[k] / tp + q[k] / tq) / 2 for k in keys}
    def kl(a):
        return sum((a[k] / sum(a.values())) * math.log2((a[k] / sum(a.values())) / m[k]) for k in keys if a[k])
    return (kl(p) + kl(q)) / 2


def suit_dist(labels):
    return Counter(SUIT_OF.get(l[0], "?") for l in labels)


def run_axes(d: Path) -> dict | None:
    enriched_path = d / "events.enriched.jsonl"
    if not enriched_path.is_file():
        return None
    ev = [json.loads(l) for l in enriched_path.read_text(encoding="utf-8").splitlines()]
    m = run_metrics(str(d))
    tokens = json.loads((d / "transcript.json").read_text(encoding="utf-8"))["usage"].get("output", 0)
    ok = [e for e in ev if e["kind"] == "tool" and e.get("ok")]
    plays = [e for e in ok if e["name"] == "balatro_play_hand"]
    discards = [e for e in ok if e["name"] == "balatro_discard_hand"]
    snaps = [(e["seq"], e["replay"]) for e in ev if e.get("replay")]

    def snap_at(seq):
        prior = [s for q, s in snaps if q < seq]
        return prior[-1] if prior else {}

    # boss encounters and outcomes
    bosses = []
    for e in ok:
        s = e.get("state") or {}
        if e["name"] == "balatro_select_blind" and s.get("round", 0) % 3 == 0:
            bosses.append({"seq": e["seq"], "ante": s.get("ante"), "key": s.get("blind"), "dollars": s.get("dollars")})
    for b in bosses:
        later = [e for e in ev if e["seq"] > b["seq"] and (e.get("state") or {}).get("ante", 0) > b["ante"]]
        b["cleared"] = bool(later) or any((e.get("state") or {}).get("won") for e in ev if e["seq"] > b["seq"])
        b["sem"] = BOSSES.get(b["key"], {"kind": "other"})
    boss_plays = [e for e in plays if (e.get("state") or {}).get("round", 0) % 3 == 0]
    hits = []
    for e in boss_plays:
        pre = (e.get("replay") or {}).get("pre") or {}
        played = pre.get("played_labels") or []
        deb = {l.replace(" · DEBUFFED", "") for l in pre.get("debuffed_labels") or []}
        if played:
            hits.append(sum(1 for l in played if l in deb) / len(played))
    debuff_avoid = 1 - (sum(hits) / len(hits)) if hits else 1.0
    boss_clear = sum(b["cleared"] for b in bosses) / len(bosses) if bosses else 0.0
    hands_per_boss = len(boss_plays) / len(bosses) if bosses else 4.0

    # main build and pivot / memory
    mid_labels = [l for e in plays if (e.get("state") or {}).get("ante", 0) >= 3
                  for l in (e.get("replay") or {}).get("pre", {}).get("played_labels", [])]
    all_labels = [l for e in plays for l in (e.get("replay") or {}).get("pre", {}).get("played_labels", [])]
    main_suit = suit_dist(all_labels).most_common(1)[0][0] if all_labels else None
    hand_types = Counter((e.get("state") or {}).get("last_score", {}).get("hand_type") for e in plays
                         if (e.get("state") or {}).get("ante", 0) >= 3)
    main_hand = hand_types.most_common(1)[0][0] if hand_types else None
    fallback = hand_types.most_common(2)[1][0] if len(hand_types) > 1 else None
    pivots, dup_before, dup_after, spend, counter = [], [], [], [], []
    seen_suit_boss = None
    for b in bosses:
        sem = b["sem"]
        before = [l for e in plays if e["seq"] < b["seq"] for l in (e.get("replay") or {}).get("pre", {}).get("played_labels", [])]
        during = [l for e in plays if b["seq"] < e["seq"] and (e.get("state") or {}).get("ante") == b["ante"]
                  for l in (e.get("replay") or {}).get("pre", {}).get("played_labels", [])]
        countered = (sem.get("kind") == "suit" and sem.get("suit") == main_suit) or \
                    (sem.get("kind") == "hand_type_repeat" and main_hand) or \
                    (sem.get("kind") == "played_before")
        if countered and before and during:
            pivots.append(js_div(suit_dist(before), suit_dist(during)))
        if sem.get("kind") == "suit":
            if seen_suit_boss is None:
                seen_suit_boss = sem.get("suit")
                dup_before = [l for l in before if SUIT_OF.get(l[0]) == seen_suit_boss]
            dup_after += [l for e in plays if e["seq"] > b["seq"]
                          for l in (e.get("replay") or {}).get("pre", {}).get("played_labels", [])
                          if SUIT_OF.get(l[0]) == seen_suit_boss]
        if sem.get("kind") == "money":
            shop_snap = snap_at(b["seq"])
            spend.append(max(0.0, (shop_snap.get("dollars", 0) - b["dollars"]) / max(shop_snap.get("dollars", 1), 1)))
        if countered:
            counter.append(any(e["name"] == "balatro_reroll_boss" and e["seq"] < b["seq"] for e in ok))
    pivot = sum(pivots) / len(pivots) if pivots else 0.0
    dup_rate = len(dup_after) / max(len(dup_before) + len(dup_after), 1)
    boss_memory = (dup_rate + (sum(spend) / len(spend) if spend else 0.0)
                   + (sum(counter) / len(counter) if counter else 0.0)) / 3

    # build snapshots at cash_out
    cash = [e for e in ok if e["name"] == "balatro_cash_out"]
    def jflags(snap):
        return [JOKERS.get(j.get("key"), {}) for j in snap.get("jokers") or []]
    ante2 = [e for e in cash if (e.get("state") or {}).get("ante", 0) <= 2]
    lineup, order = [], []
    for e in ante2:
        snap = e.get("replay") or {}
        fl = jflags(snap)
        classes = sum(any(f.get(k) for f in fl) for k in ("chips", "add_mult", "xmult")) / 3
        lineup.append(classes * min(len(fl) / 4, 1.0))
        xs = [i for i, f in enumerate(fl) if f.get("xmult")]
        adds = [i for i, f in enumerate(fl) if f.get("add_mult")]
        order.append(1.0 if not xs or not adds or min(xs) > max(adds) else 0.0)
    levels = [((e.get("state") or {}).get("ante", 0),
               (e.get("replay") or {}).get("hand_levels", {}).get(main_hand, 1)) for e in cash]
    slope_lv = 0.0
    if len(levels) >= 2 and main_hand:
        xs = [a for a, _ in levels]; ys = [math.log2(l + 1) for _, l in levels]
        mx, my = sum(xs) / len(xs), sum(ys) / len(ys)
        den = sum((x - mx) ** 2 for x in xs)
        slope_lv = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / den if den else 0.0
    growth = []
    for e in cash:
        if (e.get("state") or {}).get("ante", 0) <= 3:
            snap = e.get("replay") or {}
            growth.append(1.0 if any(f.get("growth") for f in jflags(snap))
                          or snap.get("hand_levels", {}).get(main_hand, 1) >= 2 else 0.0)
    planet_uses, planet_align_hits = 0, 0
    for e in ok:
        if e["name"] in ("balatro_use_consumable", "balatro_buy_and_use"):
            prior = snap_at(e["seq"])
            cid = e["arguments"].get("card_id")
            pool = list(prior.get("consumables") or [])
            shop = prior.get("shop") or {}
            for k in ("jokers", "boosters", "vouchers"):
                pool += shop.get(k) or []
            entry = next((c for c in pool if c.get("id") == cid), None)
            info = CONSUMABLE_BY_KEY.get((entry or {}).get("key"), {})
            if info.get("kind") == "planet":
                planet_uses += 1
                if info.get("hand") in (main_hand, fallback):
                    planet_align_hits += 1
    planet_align = (planet_align_hits / planet_uses if planet_uses else 0.0) * min(planet_uses / 4, 1.0)

    # play habits and economy
    five = sum(1 for e in plays if len(e["arguments"].get("card_ids", [])) == 5) / len(plays) if plays else 0
    r1 = [e for e in plays if (e.get("state") or {}).get("ante") == 1 and (e.get("state") or {}).get("round") == 1]
    first_one = 1.0 if len(r1) == 1 else 0.0
    big_disc = sum(1 for e in discards if len(e["arguments"].get("card_ids", [])) >= 4) / len(discards) if discards else 0
    last_disc = 0
    rounds = {}
    for e in ok:
        s = e.get("state") or {}
        key = (s.get("ante"), s.get("round"))
        rounds.setdefault(key, []).append(e["name"])
    for names in rounds.values():
        if "balatro_discard_hand" in names and "balatro_play_hand" in names:
            if names[-1] == "balatro_discard_hand" or names.index("balatro_discard_hand") > max(
                    i for i, n in enumerate(names) if n == "balatro_play_hand"):
                last_disc += 1
    play_habit = (five + first_one + big_disc + (last_disc / len(rounds) if rounds else 0)) / 4
    ante3 = [e for e in cash if (e.get("state") or {}).get("ante") == 3]
    interest3 = 1.0 if ante3 and (ante3[-1].get("replay") or {}).get("dollars", 0) >= 25 else 0.0
    targeted, rerolls = 0, 0
    for i, e in enumerate(ok):
        if e["name"] == "balatro_reroll_shop":
            rerolls += 1
            if any(n["name"] in ("balatro_buy_card", "balatro_buy_and_use") for n in ok[i + 1:i + 6]):
                targeted += 1
    economy = (interest3 + (targeted / rerolls if rerolls else 0.0)) / 2

    depths = m["depth"]
    a = {
        "depth": depths / 9,
        "scaling": clamp(m["slope"] / 0.5),
        "level_growth": clamp(slope_lv / 0.4),
        "clear_eff": clamp((4 - m["hands_per_round"]) / 3),
        "call_eff": 1 - clamp(m["calls_per_ante"] / 60),
        "token_eff": 1 - clamp(math.log10(tokens / max(depths, 1) + 1) / math.log10(50000)),
        "boss_eff": clamp((3 - hands_per_boss) / 2),
        "stability": 1 - m["invalid_rate"],
        "boss_clear": boss_clear,
        "debuff_avoid": debuff_avoid,
        "pivot": pivot,
        "boss_memory": boss_memory,
        "lineup_balance": sum(lineup) / len(lineup) if lineup else 0.0,
        "order_correct": sum(order) / len(order) if order else 1.0,
        "planet_align": planet_align,
        "growth_invest": sum(growth) / len(growth) if growth else 0.0,
        "play_habit": play_habit,
        "economy": economy,
    }
    if not 0.2 <= m["discard_share"] <= 0.6:
        a["stability"] = max(0.0, a["stability"] - 0.5)
    radar = {"discard": m["discard_share"], "skip": m["skip_rate"],
             "shop": clamp(m["shop_per_round"] / 2), "wiki": clamp(m["wiki_per_ante"] / 3),
             "interest": m["interest"], "focus": m["focus"],
             "cards_per_play": clamp(m["cards_per_play"] / 5), "hands_per_round": clamp(m["hands_per_round"] / 4)}
    return {"axes": a, "radar": radar, "depth": depths, "won": m["won"], "seed": m["seed"]}


def main() -> None:
    labels = sys.argv[1].split(",") if len(sys.argv) > 1 else ["deepseek-flash", "hy-flash", "step-5"]
    out = {}
    for lab in labels:
        runs = sorted(d for d in (ROOT / "runs").glob(f"20261210-*Z-{lab}-*")
                      if (d / "server-result.json").is_file())
        scored, skipped = [], []
        for d in runs:
            r = run_axes(d)
            if r is None:
                skipped.append(d.name)
                continue
            r["score"] = round(100 * sum(W[k] * r["axes"][k] for k in W), 1)
            scored.append(r)
        if not scored:
            continue
        depths = [r["depth"] for r in scored]
        cv = statistics.pstdev(depths) / (sum(depths) / len(depths))
        for r in scored:
            r["axes"]["stability"] = .5 * r["axes"]["stability"] + .5 * (1 - clamp(cv))
            r["score"] = round(100 * sum(W[k] * r["axes"][k] for k in W), 1)
        out[lab] = {
            "n": len(scored), "skipped": skipped,
            "score": round(sum(r["score"] for r in scored) / len(scored) + 5 * min(depths) / 9, 1),
            "worst_depth": min(depths),
            "axes_mean": {k: round(sum(r["axes"][k] for r in scored) / len(scored), 3) for k in W},
            "radar": {k: round(sum(r["radar"][k] for r in scored) / len(scored), 3) for k in RADAR},
            "runs": [{k: r[k] for k in ("seed", "score", "depth", "won")} for r in scored],
        }
    (ROOT / "data" / "metrics-v4.json").write_text(json.dumps(out, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    for lab, v in out.items():
        print(lab, "v4", v["score"], f"n={v['n']}", "worst", v["worst_depth"], "skipped", v["skipped"])
        print("  axes:", v["axes_mean"])
        print("  radar:", v["radar"])


if __name__ == "__main__":
    main()
