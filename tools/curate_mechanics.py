"""Curate mechanics tables from the committed wiki snapshot.

Produces data/boss_debuffs.json, data/joker_mechanics.json and
data/consumable_kinds.json: the static semantics the v1 scoring axes need
(which boss counters which build, which jokers are xmult/additive/chips/
growth/economy, which consumables are planets). Directions only, no recipes.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

PAGES = Path(__file__).resolve().parents[1] / "data" / "wiki" / "pages"
OUT = Path(__file__).resolve().parents[1] / "data"

SUITS = {"Hearts": "Hearts", "Diamonds": "Diamonds", "Clubs": "Clubs", "Spades": "Spades"}
RANKS = ["2", "3", "4", "5", "6", "7", "8", "9", "10", "Jack", "Queen", "King", "Ace"]


def field(text: str, name: str) -> str:
    m = re.search(rf"\*\*{name}:\*\*\s*(.+)", text)
    return m.group(1).strip() if m else ""


def slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")


def boss_kind(desc: str, body: str) -> dict:
    d = desc.lower()
    out: dict = {"kind": "other"}
    m = re.search(r"all (clubs?|hearts?|diamonds?|spades?) cards are debuffed", d)
    if m:
        sing = m.group(1).rstrip("s")
        out = {"kind": "suit", "suit": {"club": "Clubs", "heart": "Hearts", "diamond": "Diamonds", "spade": "Spades"}[sing]}
    elif any(f"debuffs all {r.lower()}" in d or f"{r.lower()} cards are debuffed" in d for r in RANKS):
        rank = next(r for r in RANKS if f"debuffs all {r.lower()}" in d or f"{r.lower()} cards are debuffed" in d)
        out = {"kind": "rank", "rank": rank}
    elif "played previously" in d:
        out = {"kind": "played_before"}
    elif "no repeat hand type" in d:
        out = {"kind": "hand_type_repeat"}
    elif "hand size" in d:
        out = {"kind": "hand_size"}
    elif "face down" in d:
        out = {"kind": "face_down"}
    elif "discard" in d:
        out = {"kind": "discard"}
    elif "$" in desc or "money" in d or "dollars" in d:
        out = {"kind": "money"}
    elif "debuffs all cards" in d or "all cards are debuffed" in d:
        out = {"kind": "all_cards"}
    elif "must play" in d or ("only" in d and "hand" in d):
        out = {"kind": "hand_restrict"}
    out["desc"] = desc
    return out


def joker_class(desc: str, body: str) -> dict:
    t = (desc + " " + body[:1500]).lower()
    flags = {
        "xmult": bool(re.search(r"x\s*mult|×\s*mult|multiplies mult", t)),
        "add_mult": bool(re.search(r"\+\s*mult|mult\s*\+", t)),
        "chips": bool(re.search(r"\+\s*chips|chips\s*\+", t)),
        "growth": bool(re.search(r"gains|increases|adds .* each|each time|per card|per hand|per discard", t)),
        "econ": bool(re.search(r"earns|\$\d|dollars", t)),
    }
    return flags


def main() -> None:
    bosses, jokers, consumables = {}, {}, {}
    for page in sorted(PAGES.glob("*.md")):
        text = page.read_text(encoding="utf-8")
        kind = field(text, "Type")
        name = page.stem
        desc = field(text, "Description")
        if kind == "Boss":
            bosses[f"bl_{slug(name.removeprefix('The '))}"] = {"name": name, **boss_kind(desc, text)}
        elif field(text, "Rarity"):
            jokers[f"j_{slug(name)}"] = {"name": name, "wiki_type": kind, **joker_class(field(text, "Effect"), text)}
        elif kind in ("Planet", "Tarot", "Spectral"):
            hm = re.search(r"Increases (.+?) hand value", field(text, "Effect"))
            consumables[name] = {"kind": kind.lower(), "hand": hm.group(1) if hm else None}
    (OUT / "boss_debuffs.json").write_text(json.dumps(bosses, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    (OUT / "joker_mechanics.json").write_text(json.dumps(jokers, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    (OUT / "consumable_kinds.json").write_text(json.dumps(consumables, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print("bosses", len(bosses), "jokers", len(jokers), "consumables", len(consumables))
    print("boss kinds:", sorted({b["kind"] for b in bosses.values()}))


if __name__ == "__main__":
    main()
