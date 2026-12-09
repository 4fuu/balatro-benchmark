"""Turn Balatro Wiki wikitext into game facts without play advice.

The wiki's infobox templates carry the mechanical data: effect, rarity, cost,
unlock condition.  The prose is a mix of rules and recommendations.  This
module parses the infobox, keeps factual sentences, and removes the sections
that exist to advise players (Overview, Strategies, Synergies, Usage notes)
together with editorial noise (Trivia, Update history, References, navboxes).

The output is Markdown meant to be read by an agent.  It is deliberately
lossy: a fact that only appears inside a recommendation is dropped.
"""

from __future__ import annotations

import html
import re
from dataclasses import dataclass

INFOBOX_TEMPLATES = frozenset(
    {
        "joker info",
        "deck info",
        "consumable info",
        "voucher info",
        "blind info",
        "challenge info",
        "modifier info",
        "achievement info",
        "tag info",
        "stake info",
    }
)

OMITTED_PAGE_TITLES = frozenset({"deck-specific guides"})
OMITTED_PAGE_PREFIXES = ("guide:",)

#: Sections that recommend a way to play.  A matching section takes all of
#: its subsections with it.
GUIDANCE_SECTIONS = (
    "overview",
    "strategy",
    "strategies",
    "synergy",
    "synergies",
    "anti-synergy",
    "anti-synergies",
    "antisynergy",
    "antisynergies",
    "usage note",
    "usage notes",
    "tips",
    "tips and tricks",
    "tricks",
    "build",
    "builds",
    "builds and synergies",
    "discard strategy",
    "notes and strategies",
    "guide",
)

#: Sections that do not describe the game.  They are reference material,
#: community statistics, or navigation chrome.
NOISE_SECTIONS = (
    "trivia",
    "in other media",
    "in other languages",
    "update history",
    "references",
    "external links",
    "gallery",
    "videos",
    "see also",
    "completion",
    "achievement completion",
    "comments",
    "quotes",
    "quotes by",
    "dialogue",
    "voice lines",
    "page 1",
    "page 2",
    "page 3",
    "page 4",
)

SKIP_INFOBOX_FIELDS = frozenset(
    {
        "number",
        "title",
        "image",
        "negativeimage",
        "fallbackimage",
        "tilt",
        "previous",
        "next",
        "alt",
        "enabledshaders",
    }
)

INFOBOX_LABELS = {
    "effect": "Effect",
    "limit": "Effect",
    "rarity": "Rarity",
    "type": "Type",
    "activation": "Activation",
    "buyprice": "Buy price",
    "sellprice": "Sell price",
    "unlock": "Unlock",
    "unlocks": "Unlocks",
    "unlocked_deck": "Unlocked deck",
    "description": "Description",
    "ante": "Ante",
    "score": "Score multiplier",
    "reward": "Reward",
    "probability": "Probability",
    "spawncondition": "Spawn condition",
    "modifier": "Rules",
    "starter": "Starting items",
    "deck": "Deck",
    "banned": "Banned",
    "notes": "Notes",
    "compat-copyable": "Copyable",
    "compat-perishable": "Perishable",
    "compat-eternal": "Eternal",
    "compat-matador": "Matador compatible",
}

COMPAT_VALUES = {"1": "Yes", "0": "No", "yes": "Yes", "no": "No"}

#: Templates that generate navigation or wiki furniture, never game facts.
DROP_TEMPLATES = frozenset(
    {
        "languages",
        "mpheader",
        "update history",
        "update_history",
        "for",
        "redirects",
        "disambiguation",
        "stub",
        "missing information",
        "main",
        "see also",
        "reflist",
        "clear",
        "clr",
        "quote",
        "structuredquote",
        "cite web",
        "cite",
        "key",
        "overlay image",
        "hexcolor",
        "tarot usage notes",
        "consumables",
        "navbox",
        "prevnext/update",
        "prevnext",
        "toc",
        "documentation",
        "verify",
        "citation needed",
        "cn",
        "not a typo",
        "!",
    }
)

#: Templates whose expansion is a large generated table.  They cannot be
#: expanded offline, so the generated list is omitted rather than faked.
DROP_TABLE_TEMPLATES = frozenset(
    {
        "joker table",
        "blind table",
        "ante table",
        "modifier table",
        "consumable table",
        "tag table",
        "edition costs table",
        "booster table",
        "voucher table",
        "deck table",
        "stake table",
        "achievement table",
    }
)

#: A dropped table that has one page per row elsewhere in the snapshot. Listing
#: those pages is the facts the table carried, without faking its expansion.
TABLE_PAGE_INDEX: dict[str, tuple[str, ...]] = {
    "stake table": (
        "White Stake",
        "Red Stake",
        "Green Stake",
        "Black Stake",
        "Blue Stake",
        "Purple Stake",
        "Orange Stake",
        "Gold Stake",
    ),
}

CHALLENGE_DECKS = frozenset(
    {
        "the omelette",
        "15 minute city",
        "rich get richer",
        "on a knife's edge",
        "x-ray vision",
        "mad world",
        "luxury tax",
        "non-perishable",
        "medusa",
        "double or nothing",
        "typecast",
        "inflation",
        "bram poker",
        "fragile",
        "monolith",
        "blast off",
        "five-card draw",
        "golden needle",
        "cruelty",
        "jokerless",
    }
)

SENTINEL = "\ufffd"

#: A generated table that is omitted from the snapshot.  The sentence that
#: introduced it has nothing left to introduce, so it is removed too.
GENERATED_MARKER = "\x00G\x00"

#: A sentence that announces a list or table but does not state anything.
_LEAD_IN_RE = re.compile(
    r"(?::|\b(?:such as|including|for example|e\.g\.|i\.e\.|the following|"
    r"as follows|namely))$",
    re.IGNORECASE,
)

#: Text that stands in for a section the wiki has not written yet.
_PLACEHOLDER_RE = re.compile(
    r"^(?:wip|tbd|tba|to be (?:added|determined|written|confirmed)|"
    r"coming soon|under construction|work in progress)\.?$",
    re.IGNORECASE,
)

#: A reference to a list the curation removed.
_BROKEN_REFERENCE_RE = re.compile(
    r"\b(?:not|isn't|aren't) listed (?:above|below)\b", re.IGNORECASE
)

_HEADING_RE = re.compile(r"^(={2,6})\s*(.+?)\s*\1\s*$", re.MULTILINE)
_TABLE_RE = re.compile(r"(?ms)^[ \t]*\{\|.*?^[ \t]*\|\}[ \t]*$")

# Guidance is not a word blocklist bolted onto the whole document.  It is a
# sentence verdict: a sentence that recommends, ranks, or evaluates a choice
# is dropped even when it also states a mechanic.
_GUIDANCE_RE = re.compile(
    r"""
    \b(
        should|shouldn't|recommend\w*|advis\w*|prefer\w*|prioriti[sz]\w*|
        best|better|worst|worse|
        strong\w*|weak\w*|powerful\w*|overpowered|underpowered|
        good|great|excellent|amazing|incredible|fantastic|awesome|wonderful|
        solid|decent|fine|okay|poor|bad|terrible|awful|horrible|atrocious|
        mediocre|underwhelming|overwhelming|insane|crazy|ridiculous|absurd|
        broken|useful\w*|useless|valuable|invaluable|worth\w*|
        viable|unviable|unusable|unhelpful|appealing|
        un?reliab\w*|in?consisten\w*|versatil\w*|situational|
        niche|ideal\w*|perfect\w*|optimal\w*|suboptimal|important|crucial\w*|
        vital\w*|key|essential|nice|overrated|underrated|overkill|subpar|
        notable|notably|importantly|cheap\w*|expensive|costly|affordable|
        easy|easier|difficult|hard\w*|risky|safe|fast|slow|quick|quickly|rapidly|
        badly|poorly|tricky|think[\s-]+outside[\s-]+the[\s-]+box|
        easily|safely|desperate|high[\s-]+multiplier|high[\s-]+scoring|
        low[\s-]+scoring|
        boring|annoying|frustrating|tedious|convenient|awkward|clunky|smooth|
        straightforward|intuitive|counterintuitive|literally|really|pretty|
        help\w*|benefi\w*|improve\w*|boost(s|ed|ing)?|
        incentiv\w*|encourag\w*|discourag\w*|advantag\w*|disadvantag\w*|
        downside|upside|payoff|pays?[\s-]+for[\s-]+itself|pay[\s-]+off|
        head[\s-]+start|right[\s-]+amount|right[\s-]+setup|stack[\s-]+up|
        than[\s-]+usual|in[\s-]+power|scoring[\s-]+power|devastating|
        minuscule|unwanted|as[\s-]+effective[\s-]+as|significan\w*|
        substantial\w*|dramatic\w*|massive\w*|trivial\w*|negligible|
        challeng\w*|forgiving|harsh|brutal|tough|manageable|simplest|
        outperform\w*|underperform\w*|excel\w*|shine\w*|struggl\w*|
        suffer\w*|hurt\w*|hinder\w*|punish\w*|
        synerg\w*|strateg\w*|tactic\w*|tips?|tricks?|build(s|ing)?|
        combos?|guide(s|d)?|meta|utility|scaling[\s-]+potential|
        offers?[\s-]+only|
        early[\s-]+game|late[\s-]+game|early[\s-]+run|late[\s-]+run|
        early[\s-]+on|late[\s-]+on|in[\s-]+the[\s-]+early|in[\s-]+the[\s-]+late|
        early[\s-]+in[\s-]+the[\s-]+run|late[\s-]+in[\s-]+the[\s-]+run|
        early[\s-]+ante\w*|late[\s-]+ante\w*|endgame|midgame|mid[\s-]+game|
        interesting\w*|surprising\w*|unfortunately|fortunately|arguably|
        obviously|clearly|simply|basically|essentially|
        extremely|incredibly|significantly|substantially|drastically|
        massively|greatly|hugely|particularly|especially|fairly|quite|rather|
        somewhat|relatively|deceptively|notoriously|highly|super|totally|
        absolutely|
        want(s|ed|ing)?|wish(es|ed|ing)?
    )\b
    |
    \bmore[\s-]+likely\b|\bless[\s-]+likely\b|
    \bworks?[\s-]+well\b|\bpairs?[\s-]+well\b|\bcombines?[\s-]+well\b|
    \bscales?[\s-]+well\b|\bfits?[\s-]+well\b|\bdoes?[\s-]+well\b|
    \brule[\s-]+of[\s-]+thumb\b|\ba[\s-]+good[\s-]+idea\b|
    \bthe[\s-]+way[\s-]+to[\s-]+go\b|\bwhen[\s-]+possible\b|
    \bif[\s-]+possible\b|\bfeel[\s-]+free\b|\bbe[\s-]+sure\b|
    \bmake[\s-]+sure\b|\bwatch[\s-]+out\b|\blook[\s-]+for\b|
    \bpick[\s-]+up\b|\bby[\s-]+combining\b|\bcan[\s-]+then[\s-]+use\b|
    \bleftover[\s-]+money\b|\bdo[\s-]+note\b|
    \bscales?[\s-]+(badly|poorly|well)\b|\bworks?[\s-]+(badly|poorly)\b|
    \bpairs?[\s-]+(badly|poorly)\b|\bsell[\s-]+(it|them)\b
    """,
    re.IGNORECASE | re.VERBOSE,
)

_IMPERATIVE_RE = re.compile(
    r"""^(
        use|play|buy|sell|pick|choose|keep|hold|avoid|consider|try|take|grab|
        reroll|skip|discard|place|put|move|target|upgrade|focus|prioriti[sz]e|
        invest|save|spend|go\s+for|look\s+for|watch\s+out|be\s+careful|
        make\s+sure|always|never|don'?t|do\s+not|note\s+that|remember|ensure|
        equip|select|apply|add|remove|destroy|duplicate|stack|build|
        create|start|begin|stop|continue|wait|check|verify|compare|
        think|decide|plan|aim|strive|maximi[sz]e|minimi[sz]e|reduce|increase|
        improve|boost|scale
    )\b""",
    re.IGNORECASE | re.VERBOSE,
)

_DEFINITION_RE = re.compile(r"^[A-Z][A-Za-z0-9 '()/&-]{0,32}:")

_SECOND_PERSON_RE = re.compile(
    r"(?:\b(?:we|our|ours|us|yourself)\b)|(?:^You\b)|"
    r"(?:\byou(?:'ll|'re|'ve)?\s+"
    r"(?:should|can|could|may|might|will|would|need|want|have|must)\b)",
    re.IGNORECASE,
)

_NAVIGATION_RE = re.compile(
    r"^(see also|see\b|for more|for a list|for the full|main article|"
    r"this article|this page|return to|back to|read more|external links?)\b",
    re.IGNORECASE,
)

_NAVIGATION_PROSE_RE = re.compile(
    r"\b(can be found here|available here|further information is available|"
    r"for more information)\b",
    re.IGNORECASE,
)

_COMMA_IMPERATIVE_RE = re.compile(
    r",\s*(skip|beat|buy|sell|play|use|choose|pick|take|discard|reroll|hold|"
    r"keep|place|put|move|target|upgrade|focus|avoid|consider)\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class Infobox:
    template: str
    fields: tuple[tuple[str, str], ...]


@dataclass(frozen=True)
class Section:
    level: int
    heading: str
    body: str


def _render_guide(wikitext: str, title: str) -> str:
    """Render a strategy guide as big-direction prose only.

    Recipe and worked-example sections go entirely; elsewhere keep headings and
    prose lines verbatim (inline links flattened), without the sentence-level
    guidance trimming used for factual pages.  The tables on these pages are
    card-by-card effect lists, so they are dropped with the lines that
    introduced them.
    """
    recipe_sections = set(GUIDANCE_SECTIONS) | {
        "worked example",
        "beating the first blind",
        "general consumables tips",
        "utilizing consumables and the inventory",
    }
    blocks: list[str] = []
    dropped_at: int | None = None
    for section in _split_sections(_drop_guide_tables(wikitext)):
        if section.level == 0:
            dropped_at = None
            heading, body = "", section.body
        else:
            if dropped_at is not None:
                if section.level > dropped_at:
                    continue
                dropped_at = None
            heading = _normalise_heading(_render_inline(section.heading, title))
            if heading.casefold() in recipe_sections:
                dropped_at = section.level
                continue
            body = section.body
        body = _render_guide_body(body, title)
        if not body:
            continue
        if heading:
            blocks.append(f"{'#' * section.level} {heading}")
        blocks.extend(body)
    # Pruning a lead-in can empty a section, and emptying a section can leave
    # the lead-in above it dangling, so the two passes alternate until stable.
    for _ in range(2):
        blocks = _prune_dangling_leads(blocks)
        blocks = _normalise_guide_levels(blocks)
        blocks = _drop_empty_sections(blocks)
    return "\n\n".join(blocks)


def _normalise_guide_levels(blocks: list[str]) -> list[str]:
    """Renumber headings so the shallowest section is ``##`` and steps are 1."""
    levels = sorted(
        {
            len(block) - len(block.lstrip("#"))
            for block in blocks
            if block.startswith("#")
        }
    )
    if not levels:
        return blocks
    mapping = {level: 2 + index for index, level in enumerate(levels)}
    output: list[str] = []
    for block in blocks:
        if not block.startswith("#"):
            output.append(block)
            continue
        level = len(block) - len(block.lstrip("#"))
        output.append(f"{'#' * mapping[level]} {block.lstrip('#').strip()}")
    return output


def _prune_dangling_leads(blocks: list[str]) -> list[str]:
    """Drop a lead-in whose list, table or subsection was removed.

    Deleting recipe lines leaves "for example:" or "these Jokers can also
    help:" with nothing after them.  A lead-in survives only when what it
    introduces is still on the page.
    """
    parsed: list[tuple[str, int, list[str]]] = []
    for block in blocks:
        if block.startswith("#"):
            level = len(block) - len(block.lstrip("#"))
            parsed.append(("heading", level, [block]))
        elif re.match(r"^(?: {2})*(?:- |1\. )", block):
            parsed.append(("list", 0, block.splitlines()))
        elif block.startswith("|"):
            parsed.append(("table", 0, block.splitlines()))
        else:
            parsed.append(("para", 0, block.splitlines()))

    output: list[str] = []
    level = 1
    for index, (kind, block_level, lines) in enumerate(parsed):
        if kind == "heading":
            level = block_level
            output.append("\n".join(lines))
            continue
        following = parsed[index + 1] if index + 1 < len(parsed) else None
        if kind == "para":
            if _LEAD_IN_RE.search(lines[-1].strip()):
                introduces = following is not None and (
                    following[0] in {"list", "table"}
                    or (following[0] == "heading" and following[1] > level)
                )
                if not introduces:
                    continue
            output.append("\n".join(lines))
            continue
        if kind == "list":
            # Nesting is judged by indent order among the lines that survive,
            # so a parent whose children are all removed still ends its list.
            depths = [len(line) - len(line.lstrip(" ")) for line in lines]
            items: list[tuple[int, str, str]] = []
            for position, line in enumerate(lines):
                depth = depths[position]
                marker, _, body = line.lstrip(" ").partition(" ")
                body = body.strip()
                if _LEAD_IN_RE.search(body):
                    deeper = any(later > depth for later in depths[position + 1 :])
                    if not deeper:
                        continue
                items.append((depth, marker, body))
            if items:
                output.append(_format_list_block(items))
            continue
        output.append("\n".join(lines))
    return output


def _drop_guide_tables(wikitext: str) -> str:
    """Drop wiki tables, leaving a marker so their lead-in can go too."""
    return _TABLE_RE.sub(lambda match: f"\n\n{GENERATED_MARKER}\n\n", wikitext)


def _render_guide_body(wikitext: str, title: str) -> list[str]:
    """Render one guide section body as a list of Markdown blocks."""
    lines: list[str] = []
    paragraph: list[str] = []
    items: list[tuple[int, str, str]] = []

    def flush() -> None:
        if paragraph:
            joined = re.sub(r"\s+", " ", " ".join(paragraph)).strip()
            paragraph.clear()
            if joined and not _PLACEHOLDER_RE.match(joined):
                lines.append(joined)
        if items:
            lines.append(_format_list_block(items))
            items.clear()

    for raw_line in wikitext.splitlines():
        line = raw_line.strip()
        if not line:
            flush()
            continue
        if GENERATED_MARKER in line:
            flush()
            lines.append(GENERATED_MARKER)
            continue
        if line.startswith(("{|", "|}", "|", "!")):
            continue
        if re.fullmatch(r"[-_]{3,}", line) or line in {"__TOC__", "__NOTOC__"}:
            flush()
            continue
        list_match = re.match(r"^([*#:;]+)\s*(.*)$", line)
        if list_match:
            if paragraph:
                flush()
            depth = min(len(list_match.group(1)), 4)
            content = _render_inline(list_match.group(2), title).strip()
            if not content:
                continue
            marker = "1." if list_match.group(1)[-1] == "#" else "-"
            items.append((depth - 1, marker, content))
            continue
        if items:
            flush()
        # One wiki line is one paragraph: joining it with the next line would
        # fuse a lead-in sentence with the paragraph that follows its list.
        flush()
        paragraph.append(_render_inline(line, title))
    flush()

    rendered = _drop_marked_leads(lines)
    return [block for block in rendered if block.strip()]


def _drop_empty_sections(blocks: list[str]) -> list[str]:
    """Drop a heading that has no text of its own and no subsection under it."""
    heading_at: list[int] = [
        index for index, block in enumerate(blocks) if block.startswith("#")
    ]
    if not heading_at:
        return blocks
    kept = list(blocks)
    for position, start in enumerate(heading_at):
        end = heading_at[position + 1] if position + 1 < len(heading_at) else len(kept)
        level = len(kept[start]) - len(kept[start].lstrip("#"))
        own_text = any(
            not kept[index].startswith("#") for index in range(start + 1, end)
        )
        own_sections = any(
            kept[index].startswith("#")
            and len(kept[index]) - len(kept[index].lstrip("#")) > level
            for index in range(start + 1, end)
        )
        if own_text or own_sections:
            continue
        kept[start] = ""
    return [block for block in kept if block]


def _drop_card_recipes(wikitext: str, specific_titles: frozenset[str]) -> str:
    """Keep only big-direction prose: drop lines pointing at specific cards.

    A line naming a specific joker, consumable, voucher, deck, tag or blind is
    a loadout or counter recipe, not a gameplay direction, so it goes. Lines
    whose links are mechanics pages (money, hands, antes, shops) survive.
    """
    kept = []
    specific_link = re.compile(r"\[\[([^\]|#]+)")
    recipe_template = re.compile(
        r"\{\{(?:[JjCcTtSsPpVvDdBb]|Joker|Tarot|Spectral|Planet|Consumable|Voucher|Deck|Tag|Blind|Edition)\|"
    )
    for line in wikitext.splitlines():
        if recipe_template.search(line):
            continue
        targets = [m.group(1).strip() for m in specific_link.finditer(line)]
        if any(t.casefold() in specific_titles for t in targets):
            continue
        kept.append(line)
    return "\n".join(kept)


def curate_page(
    title: str,
    wikitext: str,
    *,
    guidance: bool = False,
    card_titles: frozenset[str] = frozenset(),
) -> str:
    """Return the guidance-free Markdown for one page.

    With ``guidance=True`` the general strategy guides are kept, but only their
    gameplay-level prose: lines recommending specific cards (links to joker,
    consumable, voucher or deck pages) are dropped, so mechanics advice such as
    interest discipline or scaling survives while loadout recipes do not.
    """
    wikitext = _strip_comments(wikitext)
    guide_page = (
        title.casefold().startswith(OMITTED_PAGE_PREFIXES)
        and title.casefold() not in OMITTED_PAGE_TITLES
    )
    if guidance and guide_page:
        wikitext = _drop_card_recipes(wikitext, card_titles)
        return f"# {title}\n\n" + _render_guide(wikitext, title) + "\n"
    elif is_omitted(title, wikitext):
        return f"# {title}\n"

    infobox, body = extract_infobox(wikitext)
    blocks: list[str] = []
    if infobox is not None:
        rendered = render_infobox(infobox, title)
        if rendered:
            blocks.append(rendered)
    article = _render_article(body, title)
    definition = _definition_sentence(infobox, title)
    if definition and not _starts_with_title(article, title):
        article = f"{definition}\n\n{article}".strip()
    if article:
        blocks.append(article)
    if not blocks:
        return f"# {title}\n"
    return f"# {title}\n\n" + "\n\n".join(blocks) + "\n"


def _definition_sentence(infobox: Infobox | None, title: str) -> str:
    if infobox is None:
        return ""
    fields = {key: _render_inline(value, title).strip() for key, value in infobox.fields}
    kind = fields.get("type", "")
    if infobox.template == "joker info":
        rarity = fields.get("rarity", "")
        parts = [part for part in (rarity, kind, "Joker") if part]
        return f"{title} is {_indefinite(' '.join(parts))}."
    if infobox.template == "consumable info":
        return f"{title} is {_indefinite(kind or 'Consumable')} card."
    if infobox.template == "voucher info":
        return f"{title} is {_indefinite((kind + ' Voucher').strip())}."
    if infobox.template == "blind info":
        return f"{title} is {_indefinite((kind + ' Blind').strip())}."
    if infobox.template == "deck info":
        return f"{title} is {_indefinite('Deck')}."
    if infobox.template == "challenge info":
        return f"{title} is {_indefinite('Challenge Deck')}."
    if infobox.template == "modifier info":
        return f"{title} is {_indefinite((kind + ' modifier').strip())}."
    if infobox.template == "tag info":
        return f"{title} is {_indefinite('Tag')}."
    if infobox.template == "achievement info":
        return f"{title} is {_indefinite('Achievement')}."
    if infobox.template == "stake info":
        return f"{title} is {_indefinite('Stake')}."
    return ""


def _indefinite(phrase: str) -> str:
    words = phrase.split()
    if not words:
        return "a"
    article = "an" if words[0][:1].casefold() in "aeiou" else "a"
    return f"{article} {phrase}"


def _starts_with_title(article: str, title: str) -> bool:
    head = article.lstrip("# ").lstrip()
    folded = head.casefold()
    title_folded = title.casefold()
    return folded.startswith(title_folded + " is") or folded.startswith(
        "the " + title_folded + " is"
    )


def is_omitted(title: str, wikitext: str) -> bool:
    """Whole-page guidance: the snapshot keeps the title and nothing else."""
    if title.casefold() in OMITTED_PAGE_TITLES:
        return True
    if title.casefold().startswith(OMITTED_PAGE_PREFIXES):
        return True
    return bool(re.search(r"\{\{\s*guide\s*(?:\||\}\})", wikitext, re.IGNORECASE))


def extract_infobox(wikitext: str) -> tuple[Infobox | None, str]:
    """Split off the first recognised infobox, leaving the article text."""
    for start, end in _top_level_template_spans(wikitext):
        inner = wikitext[start + 2 : end - 2]
        name = _template_name(inner)
        if name not in INFOBOX_TEMPLATES:
            continue
        fields: list[tuple[str, str]] = []
        parts = _split_top(inner, "|")
        for part in parts[1:]:
            if "=" not in part:
                continue
            key, value = part.split("=", 1)
            key = key.strip().lower()
            if not re.fullmatch(r"[a-z0-9 _-]+", key):
                continue
            if key in SKIP_INFOBOX_FIELDS:
                continue
            value = value.strip()
            if value:
                fields.append((key, value))
        return Infobox(name, tuple(fields)), wikitext[:start] + wikitext[end:]
    return None, wikitext


def render_infobox(infobox: Infobox, title: str) -> str:
    lines: list[str] = []
    for key, raw in infobox.fields:
        value = _clean_field(raw, title)
        if not value:
            continue
        label = INFOBOX_LABELS.get(key, key.replace("-", " ").replace("_", " ").title())
        if key in {"buyprice", "sellprice", "reward"}:
            value = _as_price(value)
        elif key == "score":
            value = _as_multiplier(value)
        elif key.startswith("compat-"):
            value = COMPAT_VALUES.get(value.casefold(), value)
        lines.append(f"- **{label}:** {value}")
    return "\n".join(lines)


def _clean_field(raw: str, title: str) -> str:
    value = _render_inline(raw, title)
    value = re.sub(r"\s*\n\s*", "; ", value)
    value = re.sub(r"\s+", " ", value).strip(" ;")
    value = re.sub(r",\s*;", ";", value)
    value = re.sub(r";\s*;", ";", value)
    value = re.sub(r";\s*\.", ".", value)
    value = re.sub(r"\s+([,.;:])", r"\1", value)
    if value.casefold() in {"", "none", "n/a", "unknown"}:
        return "" if value.casefold() in {"", "none"} else value
    return value


def _as_price(value: str) -> str:
    match = re.fullmatch(r"(\d+(?:\.\d+)?)(.*)", value)
    if match:
        return f"${match.group(1)}{match.group(2)}"
    return value


def _as_multiplier(value: str) -> str:
    if re.fullmatch(r"\d+(?:\.\d+)?", value):
        return f"{value}x"
    return value


# --------------------------------------------------------------------------
# Article rendering


def _render_article(wikitext: str, title: str) -> str:
    sections = _split_sections(wikitext)
    rendered_sections: list[tuple[int, str, str]] = []
    dropped_at: int | None = None
    for section in sections:
        if section.level == 0:
            dropped_at = None
            body = section.body
            heading = ""
        else:
            if dropped_at is not None:
                if section.level > dropped_at:
                    continue
                dropped_at = None
            heading = _render_inline(section.heading, title)
            heading = _normalise_heading(heading)
            if _is_dropped_section(heading):
                dropped_at = section.level
                continue
            body = section.body

        rendered_sections.append(
            (section.level, heading, _drop_broken_references(_render_body(body, title)))
        )

    rendered_sections = _drop_dangling_tails(rendered_sections)
    keep = [bool(text) for _, _, text in rendered_sections]
    for index, (level, heading, text) in enumerate(rendered_sections):
        if text or not heading:
            continue
        for next_level, _, next_text in rendered_sections[index + 1 :]:
            if next_level <= level:
                break
            if next_text:
                keep[index] = True
                break

    output: list[str] = []
    for (level, heading, text), keep_section in zip(rendered_sections, keep):
        if not keep_section:
            continue
        if heading:
            output.append(f"{'#' * level} {heading}")
        if text:
            output.append(text)
    return "\n\n".join(output)


def _split_sections(wikitext: str) -> list[Section]:
    matches = list(_HEADING_RE.finditer(wikitext))
    if not matches:
        return [Section(0, "", wikitext)]
    sections: list[Section] = []
    lead = wikitext[: matches[0].start()]
    if lead.strip():
        sections.append(Section(0, "", lead))
    for index, match in enumerate(matches):
        start = match.end()
        end = matches[index + 1].start() if index + 1 < len(matches) else len(wikitext)
        sections.append(
            Section(len(match.group(1)), match.group(2), wikitext[start:end])
        )
    return sections


def _normalise_heading(heading: str) -> str:
    heading = re.sub(r"\s+", " ", heading).strip()
    return heading.strip(" :")


def _is_dropped_section(heading: str) -> bool:
    name = heading.casefold()
    name = re.sub(r"[^a-z0-9]+", " ", name).strip()
    if not name:
        return False
    compact = name.replace(" ", "")
    for term in GUIDANCE_SECTIONS + NOISE_SECTIONS:
        term_compact = term.replace(" ", "")
        if name == term or compact == term_compact:
            return True
        if len(term_compact) > 5 and term_compact in compact:
            return True
    return False


def _render_body(wikitext: str, title: str) -> str:
    wikitext = _strip_references(wikitext)
    tables: list[str] = []

    def table_repl(match: re.Match[str]) -> str:
        tables.append(_render_table(match.group(0), title))
        return f"\n\n\x00T{len(tables) - 1}\x00\n\n"

    wikitext = _TABLE_RE.sub(table_repl, wikitext)
    wikitext = _mark_generated_tables(wikitext)
    text = _render_inline(wikitext, title)
    blocks = _render_text_blocks(text)
    blocks = _drop_marked_leads(blocks)
    for index, table in enumerate(tables):
        marker = f"\x00T{index}\x00"
        rendered = table.strip()
        blocks = [block.replace(marker, rendered) if marker in block else block for block in blocks]
    joined = "\n\n".join(block.strip("\n") for block in blocks if block.strip())
    return joined


def _mark_generated_tables(wikitext: str) -> str:
    """Replace omitted generated tables with a marker for their lead-in."""
    output: list[str] = []
    index = 0
    for start, end in _top_level_template_spans(wikitext):
        name = _template_name(wikitext[start + 2 : end - 2])
        generated = name in DROP_TABLE_TEMPLATES and name not in TABLE_PAGE_INDEX
        if name.startswith("#dpl"):
            generated = True
        if not generated:
            continue
        output.append(wikitext[index:start])
        output.append(GENERATED_MARKER)
        index = end
    output.append(wikitext[index:])
    return "".join(output)


def _drop_dangling_tails(entries: list[tuple[int, str, str]]) -> list[tuple[int, str, str]]:
    """Strip a trailing lead-in from a section that ends without its list.

    A sentence such as "There are 8 types of enhanced cards:" only means
    something while the list it introduces is on the page.  When curation
    removed that list and nothing else follows in the section, the sentence
    goes too.  A lead-in that still has a list, a table or a subsection after
    it is left alone.
    """
    result = list(entries)
    for index, (level, heading, text) in enumerate(result):
        if not text:
            continue
        following = result[index + 1] if index + 1 < len(result) else None
        if following is None:
            ends_section = True
        elif not following[1]:
            ends_section = False
        else:
            ends_section = level > 0 and following[0] <= level
        if not ends_section:
            continue
        stripped = _strip_last_lead_in(text)
        if stripped != text:
            result[index] = (level, heading, stripped)
    return result


def _drop_marked_leads(blocks: list[str]) -> list[str]:
    """Remove the sentence that introduced a generated table that is gone."""
    output: list[str] = []
    for block in blocks:
        if GENERATED_MARKER not in block:
            output.append(block)
            continue
        head, _, tail = block.partition(GENERATED_MARKER)
        remainder = f"{head} {tail}".replace(GENERATED_MARKER, " ").strip()
        if remainder:
            remainder = _strip_last_lead_in(re.sub(r"\s+", " ", remainder))
            if remainder:
                output.append(remainder)
            continue
        if output:
            stripped = _strip_last_lead_in(output[-1])
            if stripped:
                output[-1] = stripped
            else:
                output.pop()
    return output


def _strip_last_lead_in(block: str) -> str:
    """Drop a trailing sentence that only announced a list or table."""
    lines = block.splitlines()
    if not lines:
        return ""
    if re.match(r"^(?: {2})*(?:- |1\. )", lines[-1]):
        item = re.sub(r"^(?: {2})*(?:- |1\. )", "", lines[-1]).strip()
        if _LEAD_IN_RE.search(item):
            return "\n".join(lines[:-1]).strip()
        return block
    sentences = split_sentences(" ".join(line.strip() for line in lines))
    if not sentences or not _LEAD_IN_RE.search(sentences[-1].strip()):
        return block
    return " ".join(sentences[:-1]).strip()


def _drop_broken_references(text: str) -> str:
    """Drop a sentence that points at a list the curation removed.

    "All Tags not listed above can appear in any Ante" is true on the wiki,
    where the list is generated by a template.  The list does not survive
    curation, so the sentence now says something the page cannot show.
    """
    if not text:
        return text
    kept: list[str] = []
    for block in text.split("\n\n"):
        if block.startswith(("#", "|")):
            kept.append(block)
            continue
        lines = block.splitlines()
        if lines and re.match(r"^(?: {2})*(?:- |1\. )", lines[0]):
            lines = [
                line
                for line in lines
                if not _BROKEN_REFERENCE_RE.search(line)
            ]
            kept.append("\n".join(lines))
            continue
        sentences = [
            sentence
            for sentence in split_sentences(" ".join(lines))
            if not _BROKEN_REFERENCE_RE.search(sentence)
        ]
        if sentences:
            kept.append(" ".join(sentences))
    return "\n\n".join(part for part in kept if part.strip())


def _format_list_block(items: list[tuple[int, str, str]]) -> str:
    return "\n".join(_format_list_items(items))


def _format_list_items(items: list[tuple[int, str, str]]) -> list[str]:
    """Render (raw depth, marker, text) items as one nested Markdown list.

    Depth is normalised through a stack of the raw depths still open, so the
    list starts at the top level, a level only ever deepens by one step, and a
    parent whose children were filtered out no longer leaves an orphan indent.
    """
    stack: list[tuple[int, int, int]] = []
    lines: list[str] = []
    for raw_depth, marker, text in items:
        if not text:
            continue
        while stack and raw_depth < stack[-1][0]:
            stack.pop()
        if not stack or raw_depth > stack[-1][0]:
            indent = stack[-1][1] + stack[-1][2] if stack else 0
            stack.append((raw_depth, indent, 0))
        indent = stack[-1][1]
        stack[-1] = (stack[-1][0], indent, 3 if marker == "1." else 2)
        lines.append(" " * indent + f"{marker} {text}")
    return lines


def _render_text_blocks(text: str) -> list[str]:
    lines = text.split("\n")
    output: list[str] = []
    paragraph: list[str] = []
    items: list[tuple[int, str, str]] = []

    def flush_paragraph() -> None:
        if not paragraph:
            return
        joined = re.sub(r"\s+", " ", " ".join(paragraph)).strip()
        paragraph.clear()
        filtered = _filter_paragraph(joined)
        if filtered:
            output.append(filtered)

    def flush_list() -> None:
        if not items:
            return
        output.append(_format_list_block(items))
        items.clear()

    def flush() -> None:
        # A paragraph and the list after it are separate blocks, so Markdown
        # keeps the list as a list instead of folding it into the paragraph.
        flush_paragraph()
        flush_list()

    for raw_line in lines:
        line = raw_line.strip()
        if not line:
            flush()
            continue
        if line.startswith("\x00T") and line.endswith("\x00"):
            flush()
            output.append(line)
            continue
        if GENERATED_MARKER in line:
            flush()
            output.append(line)
            continue
        if line.startswith("{|") or line.startswith("|}") or line.startswith("|"):
            flush()
            continue
        if re.fullmatch(r"[-_]{3,}", line) or line in {"__TOC__", "__NOTOC__"}:
            flush()
            continue
        list_match = re.match(r"^([*#:;]+)\s*(.*)$", line)
        if list_match:
            flush_paragraph()
            depth = min(len(list_match.group(1)), 4)
            content = list_match.group(2).strip()
            if not content:
                continue
            filtered = _filter_paragraph(content)
            if filtered:
                marker = "1." if list_match.group(1)[-1] == "#" else "-"
                items.append((depth - 1, marker, filtered))
            continue
        flush_list()
        paragraph.append(line)
    flush()
    return output


_REFERENTIAL_RE = re.compile(
    r"^(this|these|those|it|they|their|such|the former|the latter)\b",
    re.IGNORECASE,
)

_TRAILING_CLAUSE_RE = re.compile(
    r",\s*(making|which\s+makes|allowing|which\s+allows|letting|enabling|"
    r"helping|so|thus|thereby)\b",
    re.IGNORECASE,
)

#: A sentence that states a rule and then draws a consequence from it. The
#: consequence is where the advice lives, so it is cut and the rule kept.
_EVALUATIVE_TAIL_RE = re.compile(
    r",\s*(?:so\s+(?:that\s+)?(?:the\s+)?(?:player\s+)?(?:can|may|will|is\s+able\s+to)\b|"
    r"allowing\b|letting\b|enabling\b|helping\b|"
    r"(?:which|this)\s+(?:can|may|will)\s+(?:also\s+)?(?:be\s+)?(?:used\s+)?to\b|"
    r"making\s+it\s+(?:easier|possible|more\s+\w+)\b|"
    r"(?:which|this)\s+makes\s+it\s+(?:easier|possible|more\s+\w+)\b)",
    re.IGNORECASE,
)

#: Words that mark a clause as a judgement. When one appears next to an
#: evaluative tail, the tail goes; when it appears inside the rule itself the
#: sentence is judged as a whole, because "can easily create" is advice about
#: the card and not a statement of what it does.
_EVALUATIVE_WORD_RE = re.compile(
    r"\b(easily|safely|desperate|tricky|high[\s-]+multiplier|high[\s-]+scoring|"
    r"low[\s-]+scoring|desired|ideal|optimal|best|better|worse|strong\w*|weak\w*|"
    r"recommend\w*|should|worth\w*|valuable|useful\w*|useless)\b",
    re.IGNORECASE,
)


def _trim_evaluative_clause(sentence: str) -> str:
    for pattern in (_TRAILING_CLAUSE_RE, _EVALUATIVE_TAIL_RE):
        match = pattern.search(sentence)
        if match is None:
            continue
        if not _GUIDANCE_RE.search(sentence[match.start() :]):
            continue
        prefix = sentence[: match.start()].rstrip(" ,")
        if len(prefix.split()) < 4:
            continue
        return prefix + "."
    return sentence


def _trim_evaluative_tail(sentence: str) -> str:
    """Cut a trailing judgement clause, keeping the rule it follows.

    "X gives $3, allowing the player to thin their deck and find their desired
    cards more easily" keeps the rule and drops the consequence. A sentence
    whose rule half is itself evaluative ("can easily create high scoring
    hands") is left whole, and :func:`keep_sentence` drops it.
    """
    match = _EVALUATIVE_TAIL_RE.search(sentence)
    if match is None:
        return sentence
    tail = sentence[match.start() :]
    if not _EVALUATIVE_WORD_RE.search(tail) and not _GUIDANCE_RE.search(tail):
        return sentence
    prefix = sentence[: match.start()].rstrip(" ,")
    if len(prefix.split()) < 4:
        return sentence
    return prefix + "."


def _filter_paragraph(text: str) -> str:
    kept: list[str] = []
    previous_dropped = False
    for sentence in split_sentences(text):
        sentence = _trim_evaluative_clause(sentence)
        sentence = _trim_evaluative_tail(sentence)
        if keep_sentence(sentence):
            if previous_dropped and _REFERENTIAL_RE.match(sentence):
                continue
            kept.append(sentence)
            previous_dropped = False
        else:
            previous_dropped = True
    return " ".join(kept).strip()


def split_sentences(text: str) -> list[str]:
    """Split prose into sentences without breaking decimals or abbreviations.

    The splitter is intentionally simple: wiki prose uses ordinary sentence
    punctuation, and a misplaced split only means one more sentence goes
    through the factual filter.
    """
    protected = text
    protected = re.sub(r"(?<=\d)\.(?=\d)", "\x01", protected)
    for abbreviation in (
        "Mr",
        "Mrs",
        "Ms",
        "Dr",
        "St",
        "vs",
        "e.g",
        "i.e",
        "etc",
        "approx",
        "No",
        "Inc",
        "Ltd",
        "Jr",
        "Sr",
    ):
        protected = re.sub(
            rf"\b{re.escape(abbreviation)}\.", abbreviation + "\x01", protected
        )
    protected = re.sub(r"([.!?])([\"')\]]*)\s+", r"\1\2\n", protected)
    protected = re.sub(r"([.!?])([\"')\]]*)$", r"\1\2\n", protected)
    parts = [part.replace("\x01", ".").strip() for part in protected.split("\n")]
    return [part for part in parts if part]


def keep_sentence(sentence: str) -> bool:
    """Whether a sentence states a fact rather than a recommendation."""
    sentence = sentence.strip()
    if not sentence or SENTINEL in sentence or "\x00" in sentence:
        return False
    if len(re.findall(r"[A-Za-z0-9]", sentence)) < 4:
        return False
    if sentence.endswith("?"):
        return False
    if _NAVIGATION_RE.match(sentence) or _NAVIGATION_PROSE_RE.search(sentence):
        return False
    if _COMMA_IMPERATIVE_RE.search(sentence):
        return False
    if _IMPERATIVE_RE.match(sentence) and not _DEFINITION_RE.match(sentence):
        return False
    if _SECOND_PERSON_RE.search(sentence):
        return False
    if _GUIDANCE_RE.search(sentence):
        return False
    return True


# --------------------------------------------------------------------------
# Tables


def _render_table(raw: str, title: str) -> str:
    lines = raw.splitlines()
    rows: list[tuple[bool, list[str]]] = []
    current: list[str] | None = None
    current_header = False
    caption = ""

    for line in lines[1:]:
        stripped = line.strip()
        if not stripped or stripped.startswith("|}"):
            continue
        if stripped.startswith("|+"):
            caption = stripped[2:].strip()
            continue
        if stripped.startswith("|-"):
            if current is not None:
                rows.append((current_header, current))
            current = []
            current_header = False
            continue
        if stripped.startswith("!"):
            if current is None:
                current = []
            current_header = True
            current.extend(_table_cells(stripped[1:], "!!", title))
            continue
        if stripped.startswith("|"):
            if current is None:
                current = []
            current.extend(_table_cells(stripped[1:], "||", title))
            continue
        if current:
            current[-1] = f"{current[-1]} {stripped}".strip()
    if current is not None:
        rows.append((current_header, current))

    rows = [
        (
            header,
            [
                re.sub(r"\s+", " ", _render_inline(cell, title)).strip()
                for cell in cells
                if cell
            ],
        )
        for header, cells in rows
    ]
    rows = [(header, cells) for header, cells in rows if cells]
    if not rows:
        return ""

    width = max(len(cells) for _, cells in rows)
    rows = [(header, cells + [""] * (width - len(cells))) for header, cells in rows]
    used = [
        index
        for index in range(width)
        if any(cells[index] for header, cells in rows if not header)
    ]
    if not used:
        return ""
    rows = [(header, [cells[index] for index in used]) for header, cells in rows]
    width = len(used)

    chunks: list[str] = []
    if caption:
        chunks.append(f"**{_render_inline(caption, title).strip()}**")

    # A header row whose single cell spans the table is a section label.
    # Keep it as a row so the table and its header survive.
    normalised: list[tuple[bool, list[str]]] = []
    for header, cells in rows:
        nonempty = [cell for cell in cells if cell]
        if header and width > 1 and len(nonempty) == 1:
            cells = [f"**{nonempty[0]}**"] + [""] * (width - 1)
        normalised.append((header, cells))
    chunks.append(_format_table(normalised, title))
    return "\n\n".join(chunk for chunk in chunks if chunk)


def _format_table(rows: list[tuple[bool, list[str]]], title: str) -> str:
    rows = [(header, [cell for cell in cells]) for header, cells in rows]
    width = max(len(cells) for _, cells in rows)
    rows = [(header, cells + [""] * (width - len(cells))) for header, cells in rows]
    if width == 1:
        return "\n".join(f"- {cells[0]}" for _, cells in rows if cells[0])

    has_header = rows[0][0] and any(cell for cell in rows[0][1])
    if has_header:
        header_cells = rows[0][1]
        body = rows[1:]
    else:
        header_cells = [f"Column {index + 1}" for index in range(width)]
        body = rows

    def escape(cell: str) -> str:
        return cell.replace("|", r"\|")

    output = [
        "| " + " | ".join(escape(cell) for cell in header_cells) + " |",
        "| " + " | ".join("---" for _ in range(width)) + " |",
    ]
    for _, cells in body:
        output.append("| " + " | ".join(escape(cell) for cell in cells) + " |")
    return "\n".join(output)


def _table_cells(text: str, separator: str, title: str) -> list[str]:
    cells: list[str] = []
    for part in _split_top(text, separator):
        part = part.strip()
        if not part:
            continue
        if "|" in part:
            prefix, rest = part.split("|", 1)
            if re.match(
                r"^(?:style|class|colspan|rowspan|id|data-[\w-]+|align|scope|"
                r"width|height|title|abbr)\s*=",
                prefix.strip(),
                re.IGNORECASE,
            ):
                part = rest.strip()
        cells.append(part)
    return cells


# --------------------------------------------------------------------------
# Inline wikitext


def render_inline(text: str, title: str = "") -> str:
    """Render a fragment of wikitext as readable plain text."""
    return _render_inline(text, title)


def _render_inline(text: str, title: str) -> str:
    text = _strip_comments(text)
    text = _strip_references(text)
    text = _render_math(text)
    text = _expand_templates(text, title)
    text = _render_wikilinks(text, title)
    text = _render_external_links(text)
    text = re.sub(r"<br\s*/?>", "\n", text, flags=re.IGNORECASE)
    text = re.sub(r"<sup>(.*?)</sup>", r"^\1", text, flags=re.IGNORECASE)
    text = re.sub(r"<sub>(.*?)</sub>", r"_\1", text, flags=re.IGNORECASE)
    text = re.sub(r"</?(?:span|small|big|b|i|u|s|sup|sub|code|abbr|center|div|p|font|tt|kbd|var|em|strong)(?:\s[^>]*)?>", "", text, flags=re.IGNORECASE)
    text = re.sub(r"<[^>]+>", "", text)
    text = html.unescape(text)
    text = text.replace("'''", "").replace("''", "")
    text = text.replace("\u00a0", " ")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _expand_templates(text: str, title: str) -> str:
    output: list[str] = []
    index = 0
    while True:
        start = text.find("{{", index)
        if start < 0:
            output.append(text[index:])
            break
        end = _matching_template_end(text, start)
        if end is None:
            output.append(text[index:])
            break
        output.append(text[index:start])
        inner = text[start + 2 : end - 2]
        rendered = _render_template(inner, title)
        if (
            rendered
            and output
            and output[-1]
            and output[-1][-1].isalnum()
            and rendered[0].isupper()
        ):
            output.append(" ")
        output.append(rendered)
        index = end
    return "".join(output)


def _render_template(inner: str, title: str) -> str:
    parts = _split_top(inner, "|")
    raw_name = parts[0].strip()
    name = _template_name(raw_name)
    if not name:
        return ""
    if name.startswith("#"):
        return ""
    if name in DROP_TEMPLATES or name in DROP_TABLE_TEMPLATES:
        # The table itself cannot be expanded offline. When each row has its own
        # page, name those pages instead: the agent can read any of them.
        pages = TABLE_PAGE_INDEX.get(name)
        if not pages:
            return ""
        return "Each one has its own page: " + ", ".join(pages) + "."
    if name.startswith("navbox"):
        return ""

    positional: list[str] = []
    named: dict[str, str] = {}
    for part in parts[1:]:
        if "=" in part:
            key, value = part.split("=", 1)
            key = key.strip().lower()
            if re.fullmatch(r"[a-z0-9 _-]+", key):
                named[key] = value.strip()
                continue
        positional.append(part.strip())

    def pos(number: int, default: str = "") -> str:
        if number <= len(positional):
            value = _render_inline(positional[number - 1], title).strip()
            return value if value else default
        return default

    def arg(*names: str, default: str = "") -> str:
        for candidate in names:
            if candidate in named:
                return _render_inline(named[candidate], title).strip()
        return default

    if name in {"j", "joker"}:
        return pos(1, "Joker")
    if name in {"v", "voucher"}:
        return pos(1, "Voucher")
    if name in {"d", "deck"}:
        base = pos(1, "Red")
        if base.casefold() in CHALLENGE_DECKS:
            return base
        return base if base.casefold().endswith("deck") else f"{base} Deck"
    if name == "tarot":
        return pos(1, "Tarot")
    if name == "planet":
        return pos(1, "Planet")
    if name == "spectral":
        return pos(1, "Spectral")
    if name == "ph":
        return pos(1, "Hand")
    if name == "blind":
        return pos(1, "Blind")
    if name == "tag":
        base = pos(1, "Tag")
        return base if base.casefold().endswith("tag") else f"{base} Tag"
    if name == "stake":
        base = pos(1, "White")
        return base if base.casefold().endswith("stake") else f"{_cap(base)} Stake"
    if name == "suit":
        return _cap(pos(1))
    if name == "seal":
        if "name" in named:
            return arg("name")
        base = pos(1)
        if not base:
            return "Seal"
        return base if base.casefold().endswith("seal") else f"{base} Seal"
    if name == "enhancement":
        if "name" in named:
            return arg("name")
        base = pos(1)
        if not base:
            return "Enhancement"
        return base if base.casefold().endswith("card") else f"{base} card"
    if name == "edition":
        return pos(1, "Base")
    if name == "sticker":
        return pos(1, "Sticker")
    if name == "booster":
        kind = pos(1, "Booster")
        if named.get("mega", "").strip() == "1":
            return f"Mega {kind} Pack"
        if named.get("jumbo", "").strip() == "1":
            return f"Jumbo {kind} Pack"
        return f"{kind} Pack"
    if name == "achievement":
        return pos(1, "Achievement")
    if name == "hl":
        return pos(2)
    if name == "mult":
        value = pos(1)
        return f"{value} Mult" if value else "Mult"
    if name == "xmult":
        value = pos(1)
        return f"X{value} Mult" if value else "XMult"
    if name == "chips":
        value = pos(1)
        return f"{value} Chips" if value else "Chips"
    if name in {"money", "$"}:
        return f"${pos(1)}"
    if name in {"n", "f", "a", "trim", "not a typo", "key", "rarity"}:
        return pos(1)
    if name == "currently":
        return f"Currently {pos(1)}".strip()
    if name == "patch":
        return pos(1)
    if name in {"fullpagename", "pagename"}:
        return title
    if name == "currentversion":
        return "the current version"
    if name == "room":
        return "(Must have room)"
    if name == "count":
        return SENTINEL
    if name == "shortquote":
        quote = pos(1)
        speaker = pos(2)
        return f'"{quote}" — {speaker}' if speaker else f'"{quote}"'
    if name == "blind score":
        multiplier = arg("multiplier", default="2")
        boss = arg("boss", default="")
        ante = arg("ante", default="")
        detail = f"Score multiplier: {multiplier}x"
        if boss == "1":
            detail += "; Boss Blind"
        if ante:
            detail += f"; Ante {ante}"
        return detail + "."
    if name == "achievement percentage":
        labels = (
            ("playstation", "PlayStation"),
            ("xbox", "Xbox"),
            ("epic_games", "Epic Games"),
            ("steam", "Steam"),
            ("ios", "iOS"),
            ("apple_arcade", "Apple Arcade"),
            ("android", "Android"),
        )
        values = []
        for key, label in labels:
            value = named.get(key, "").strip()
            if value:
                values.append(f"{label}: {value}%")
        return "; ".join(values)
    if name in {"collectionentry"}:
        return pos(1)
    # Unknown content templates are dropped rather than leaked verbatim.
    return ""


def _template_name(inner: str) -> str:
    name = inner.split("|", 1)[0]
    name = re.sub(r"<!--.*?-->", "", name, flags=re.DOTALL)
    name = name.strip().lower()
    if name.startswith("template:"):
        name = name[len("template:") :]
    return re.sub(r"[\s_]+", " ", name).strip()


def _render_wikilinks(text: str, title: str) -> str:
    output: list[str] = []
    index = 0
    while True:
        start = text.find("[[", index)
        if start < 0:
            output.append(text[index:])
            break
        end = _matching_link_end(text, start)
        if end is None:
            output.append(text[index:])
            break
        output.append(text[index:start])
        inner = text[start + 2 : end - 2]
        target = _split_top(inner, "|")[0].strip().lstrip(":")
        if (
            target.split(":", 1)[0].strip().casefold() in {"file", "image", "media"}
            and text[end : end + 1] == "]"
        ):
            # A caption with an external link ends the wikitext with "]]]".
            # The image is dropped, so its stray closing bracket goes too.
            end += 1
        output.append(_render_wikilink(inner, title))
        index = end
    return "".join(output)


def _render_wikilink(inner: str, title: str) -> str:
    parts = _split_top(inner, "|")
    target = parts[0].strip()
    if target.startswith(":"):
        target = target[1:].strip()
    if target.startswith("#"):
        target = target[1:].strip()
    namespace = target.split(":", 1)[0].strip().casefold()
    if namespace in {"file", "image", "media"}:
        return ""
    label = parts[-1].strip() if len(parts) > 1 else ""
    if namespace == "category":
        return _render_inline(label, title) if label else ""
    if label:
        return _render_inline(label, title)
    target = target.split("#", 1)[0].strip()
    if namespace in {"w", "wikipedia", "wiktionary"} and ":" in target:
        target = target.split(":", 1)[1]
    return _render_inline(target.replace("_", " "), title)


def _render_external_links(text: str) -> str:
    text = re.sub(
        r"\[(?:https?:)?//[^\s\]]+\s+([^\]]*)\]", r"\1", text, flags=re.IGNORECASE
    )
    text = re.sub(r"\[(?:https?:)?//[^\]]*\]", "", text, flags=re.IGNORECASE)
    text = re.sub(r"https?://\S+", "", text, flags=re.IGNORECASE)
    return text


def _render_math(text: str) -> str:
    def repl(match: re.Match[str]) -> str:
        body = match.group(1)
        body = re.sub(r"\\begin\{[^{}]*\}", "", body)
        body = re.sub(r"\\end\{[^{}]*\}", "", body)
        body = re.sub(r"\\text\{([^{}]*)\}", r"\1", body)
        body = re.sub(r"\\mathrm\{([^{}]*)\}", r"\1", body)
        body = body.replace(r"\left", "").replace(r"\right", "")
        body = body.replace(r"\times", "×").replace(r"\cdot", "·")
        body = body.replace(r"\ge", "≥").replace(r"\le", "≤")
        body = body.replace(r"\ne", "≠").replace(r"\pm", "±")
        body = body.replace(r"\infty", "∞").replace(r"\approx", "≈")
        body = _replace_latex_commands(body, ("frac", "dfrac", "tfrac"), 2, "/")
        body = _replace_latex_commands(body, ("sqrt",), 1, "sqrt")
        body = body.replace("\\&", "=").replace("&=", "=").replace("&", "")
        body = body.replace("\\\\", "; ")
        body = re.sub(r"\\[a-zA-Z]+", "", body)
        body = body.replace("\\,", " ").replace("\\;", " ").replace("\\!", "")
        body = _replace_braced_scripts(body)
        body = body.replace("{", "").replace("}", "")
        body = re.sub(r"\s+", " ", body).strip()
        return f" {body} " if body else " "

    return re.sub(
        r"<math(?:\s[^>]*)?>(.*?)</math>", repl, text, flags=re.DOTALL | re.IGNORECASE
    )


# --------------------------------------------------------------------------
# Low-level scanning


def _strip_comments(text: str) -> str:
    return re.sub(r"<!--.*?-->", "", text, flags=re.DOTALL)


def _strip_references(text: str) -> str:
    text = re.sub(
        r"<references[^>]*>.*?</references>", "", text, flags=re.DOTALL | re.IGNORECASE
    )
    text = re.sub(r"<references[^>]*/>", "", text, flags=re.IGNORECASE)
    text = re.sub(
        r"<ref[^>]*>.*?</ref>", "", text, flags=re.DOTALL | re.IGNORECASE
    )
    text = re.sub(r"<ref[^>]*/>", "", text, flags=re.IGNORECASE)
    text = re.sub(
        r"<gallery[^>]*>.*?</gallery>", "", text, flags=re.DOTALL | re.IGNORECASE
    )
    # Extension tags whose body is wiki query parameters or raw HTML, not prose.
    text = re.sub(
        r"<dpl\b[^>]*>.*?</dpl\s*>", "", text, flags=re.DOTALL | re.IGNORECASE
    )
    text = re.sub(
        r"<table\b[^>]*>.*?</table\s*>", "", text, flags=re.DOTALL | re.IGNORECASE
    )
    return text


def _split_top(text: str, separator: str) -> list[str]:
    """Split on a separator at template/link depth zero."""
    parts: list[str] = []
    current: list[str] = []
    template_depth = 0
    link_depth = 0
    index = 0
    while index < len(text):
        if text.startswith("{{", index):
            template_depth += 1
            current.append("{{")
            index += 2
            continue
        if text.startswith("}}", index) and template_depth:
            template_depth -= 1
            current.append("}}")
            index += 2
            continue
        if text.startswith("[[", index):
            link_depth += 1
            current.append("[[")
            index += 2
            continue
        if text.startswith("]]", index) and link_depth:
            link_depth -= 1
            current.append("]]")
            index += 2
            continue
        if text.startswith(separator, index) and not template_depth and not link_depth:
            parts.append("".join(current))
            current = []
            index += len(separator)
            continue
        current.append(text[index])
        index += 1
    parts.append("".join(current))
    return parts


def _top_level_template_spans(text: str) -> list[tuple[int, int]]:
    spans: list[tuple[int, int]] = []
    depth = 0
    start = 0
    index = 0
    while index < len(text) - 1:
        if text.startswith("{{", index):
            if depth == 0:
                start = index
            depth += 1
            index += 2
            continue
        if text.startswith("}}", index) and depth:
            depth -= 1
            index += 2
            if depth == 0:
                spans.append((start, index))
            continue
        index += 1
    return spans


def _matching_template_end(text: str, start: int) -> int | None:
    depth = 0
    index = start
    while index < len(text) - 1:
        if text.startswith("{{", index):
            depth += 1
            index += 2
            continue
        if text.startswith("}}", index):
            depth -= 1
            index += 2
            if depth == 0:
                return index
            continue
        index += 1
    return None


def _matching_link_end(text: str, start: int) -> int | None:
    depth = 0
    index = start
    while index < len(text) - 1:
        if text.startswith("[[", index):
            depth += 1
            index += 2
            continue
        if text.startswith("]]", index):
            depth -= 1
            index += 2
            if depth == 0:
                return index
            continue
        index += 1
    return None


def _replace_braced_scripts(text: str) -> str:
    output: list[str] = []
    index = 0
    while index < len(text):
        if text[index] in "^_" and index + 1 < len(text) and text[index + 1] == "{":
            content, end = _read_brace_group(text, index + 2)
            output.append(text[index] + "(" + _replace_braced_scripts(content) + ")")
            index = end
            continue
        output.append(text[index])
        index += 1
    return "".join(output)


def _replace_latex_commands(
    text: str, names: tuple[str, ...], arity: int, joiner: str
) -> str:
    pattern = re.compile(r"\\(?:" + "|".join(names) + r")\s*\{")
    output: list[str] = []
    index = 0
    while index < len(text):
        match = pattern.search(text, index)
        if match is None:
            output.append(text[index:])
            break
        output.append(text[index : match.start()])
        cursor = match.end()
        groups: list[str] = []
        for group_index in range(arity):
            if group_index:
                while cursor < len(text) and text[cursor].isspace():
                    cursor += 1
                if cursor < len(text) and text[cursor] == "{":
                    cursor += 1
            group, cursor = _read_brace_group(text, cursor)
            groups.append(group)
        if len(groups) < arity:
            output.append(text[match.start() :])
            break
        groups = [
            _replace_latex_commands(group, names, arity, joiner) for group in groups
        ]
        if joiner == "sqrt":
            output.append(f"sqrt({groups[0]})")
        else:
            output.append("(" + f"){joiner}(".join(groups) + ")")
        index = cursor
    return "".join(output)


def _read_brace_group(text: str, position: int) -> tuple[str, int]:
    depth = 1
    start = position
    index = position
    while index < len(text):
        if text[index] == "{":
            depth += 1
        elif text[index] == "}":
            depth -= 1
            if depth == 0:
                return text[start:index], index + 1
        index += 1
    return text[start:], len(text)


def _cap(value: str) -> str:
    if not value:
        return value
    return value[0].upper() + value[1:]
