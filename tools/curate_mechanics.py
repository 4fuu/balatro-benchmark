"""Curate mechanics tables from the committed wiki snapshot.

Produces data/boss_debuffs.json, data/joker_mechanics.json and
data/consumable_kinds.json: the static semantics the v1 scoring axes need
(which boss counters which build, which jokers are xmult/additive/chips/
growth/economy, which consumables are planets). Directions only, no recipes.

Joker entries are keyed by the engine's own joker keys rather than wiki page
slugs, so every key the engine emits resolves directly. Wiki types decide the
primary classes; effect text only fills in pages the wiki labels as a generic
"Effect". The activation field marks jokers whose mult or chips depend on a
played or held card, which keeps joker-ordering evaluation to independent
jokers.
"""

from __future__ import annotations

import json
import re
import unicodedata
from pathlib import Path

from jackdaw.engine import data as engine_data

PAGES = Path(__file__).resolve().parents[1] / "data" / "wiki" / "pages"
OUT = Path(__file__).resolve().parents[1] / "data"

SUITS = {"Hearts": "Hearts", "Diamonds": "Diamonds", "Clubs": "Clubs", "Spades": "Spades"}
RANKS = ["2", "3", "4", "5", "6", "7", "8", "9", "10", "Jack", "Queen", "King", "Ace"]

# Wiki spellings that do not normalize to the engine's display name.
WIKI_NAME_ALIASES = {"canio": "caino"}


def field(text: str, name: str) -> str:
    m = re.search(rf"\*\*{name}:\*\*\s*(.+)", text)
    return m.group(1).strip() if m else ""


def slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")


def name_key(name: str) -> str:
    folded = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode("ascii")
    return re.sub(r"[^a-z0-9]", "", folded.lower())


def engine_jokers() -> dict[str, str]:
    """Normalized engine display name -> engine joker key."""
    centers = engine_data.load("centers")
    return {
        name_key(str(entry["name"])): str(entry["key"])
        for entry in centers.values()
        if isinstance(entry, dict) and entry.get("set") == "Joker"
    }


def engine_key(name: str, by_name: dict[str, str]) -> str:
    lookup = name_key(name)
    lookup = WIKI_NAME_ALIASES.get(lookup, lookup)
    try:
        return by_name[lookup]
    except KeyError as exc:
        raise ValueError(f"wiki joker {name!r} has no engine joker key") from exc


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


def joker_class(wiki_type: str, effect: str) -> dict:
    """Classify one joker from its wiki type, with effect text as a fallback."""
    kind = wiki_type.strip().lower()
    text = effect.strip().lower()
    flags = {
        "xmult": "multiplicative" in kind,
        "add_mult": "additive" in kind,
        "chips": "chips" in kind,
        "econ": kind == "economy",
        "retrigger": kind == "retrigger",
    }
    if not any(flags.values()):
        flags["xmult"] = bool(re.search(r"(?:^|[^a-z])(?:x|×)\s*\d", text) or "multiplies mult" in text)
        flags["add_mult"] = bool(re.search(r"\+\s*\d+\s*mult", text))
        flags["chips"] = bool(re.search(r"\+\s*\d+\s*chips", text))
        flags["econ"] = bool(re.search(r"\bearn[s]? \$|\bgives? \$|\badd \$", text))
    growth = any(flags[name] for name in ("xmult", "add_mult", "chips")) and bool(
        re.search(
            r"\bgains?\b|\bincreases?\b|\bpermanently\b|\beach time\b|\bevery time\b"
            r"|\bper hand played\b|\bper discard\b|\bper round\b|\bper reroll\b"
            r"|\bper card sold\b|\bfor each\b|\bfor every\b",
            text,
        )
    )
    return {**flags, "growth": growth}


def trigger_flags(activation: str) -> dict:
    """Mark effects that depend on the played or held card, not joker order."""
    act = activation.strip().lower()
    return {"on_card": act in ("on scored", "on played"), "in_hand": act == "on held"}


def main() -> None:
    by_name = engine_jokers()
    bosses, jokers, consumables = {}, {}, {}
    for page in sorted(PAGES.glob("*.md")):
        text = page.read_text(encoding="utf-8")
        kind = field(text, "Type")
        name = page.stem
        desc = field(text, "Description")
        if kind == "Boss":
            bosses[f"bl_{slug(name.removeprefix('The '))}"] = {"name": name, **boss_kind(desc, text)}
        elif field(text, "Rarity") and field(text, "Rarity").lower() != "unknown" and kind.lower() != "unknown":
            effect = field(text, "Effect")
            jokers[engine_key(name, by_name)] = {
                "name": name,
                "wiki_type": kind,
                **joker_class(kind, effect),
                **trigger_flags(field(text, "Activation")),
            }
        elif kind in ("Planet", "Tarot", "Spectral"):
            hm = re.search(r"Increases (.+?) hand value", field(text, "Effect"))
            consumables[name] = {"kind": kind.lower(), "hand": hm.group(1) if hm else None}
    missing = sorted(set(by_name.values()) - set(jokers))
    if missing:
        raise ValueError(f"wiki snapshot is missing engine jokers: {', '.join(missing)}")
    (OUT / "boss_debuffs.json").write_text(json.dumps(bosses, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    (OUT / "joker_mechanics.json").write_text(json.dumps(jokers, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    (OUT / "consumable_kinds.json").write_text(json.dumps(consumables, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print("bosses", len(bosses), "jokers", len(jokers), "consumables", len(consumables))
    print("boss kinds:", sorted({b["kind"] for b in bosses.values()}))


if __name__ == "__main__":
    main()
