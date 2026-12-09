from __future__ import annotations

import pytest

from balatro_bench.curate import curate_page, keep_sentence, render_inline

GUIDANCE_TERMS = (
    "best",
    "should",
    "recommend",
    "strong",
    "weak",
    "synergy",
    "build",
    "strategy",
    "early game",
    "late game",
)


@pytest.mark.parametrize(
    ("wikitext", "expected"),
    [
        ("{{Mult|+4}}", "+4 Mult"),
        ("{{Xmult|1.5}}", "X1.5 Mult"),
        ("{{Chips|+30}}", "+30 Chips"),
        ("{{Money|50}}", "$50"),
        ("{{J|Blueprint}}", "Blueprint"),
        ("{{J|Blueprint|1}}", "Blueprint"),
        ("{{V|Paint Brush}}", "Paint Brush"),
        ("{{D|Red}}", "Red Deck"),
        ("{{D|Five-Card Draw}}", "Five-Card Draw"),
        ("{{Tarot|}}", "Tarot"),
        ("{{Tarot|The Fool}}", "The Fool"),
        ("{{Enhancement|Steel|name=Steel}}", "Steel"),
        ("{{Seal|Blue}}", "Blue Seal"),
        ("{{Booster|Celestial|mega=1}}", "Mega Celestial Pack"),
        ("{{Blind|The Wall}}", "The Wall"),
        ("{{Stake|white}}", "White Stake"),
        ("{{hl|red|+1}}", "+1"),
        ("{{FULLPAGENAME}}", "Test Page"),
        ("[[Jokers|{{Hl|orange|Joker}}]]", "Joker"),
        ("[[Blue Seal]]", "Blue Seal"),
        ("[[:Category:Boss Blinds|boss blind]]", "boss blind"),
        ("[[File:Blueprint.png|thumb|Blueprint]]", ""),
        ("[https://example.com Example]", "Example"),
        ("{{Navbox Jokers}}", ""),
        ("{{Languages|zhs=测试}}", ""),
        ("{{Update history|update=Changed}}", ""),
        ("{{For|other uses|Joker}}", ""),
    ],
)
def test_render_inline(wikitext: str, expected: str) -> None:
    assert render_inline(wikitext, "Test Page") == expected


def test_joker_infobox_is_kept_and_guidance_is_removed() -> None:
    raw = """{{Joker info
| number = 1
| title = Test Joker
| image = Test Joker.png
| effect = {{Mult|+4}}
| rarity = Common
| type = Additive Mult
| buyprice = 2
| unlock = Win a run
}}
'''Test Joker''' is a Common Additive Mult [[Jokers|Joker]]. It provides {{Mult|+4}} to all played hands. It is a strong pickup early.

==Overview==
This is the best Joker. Use it to win.
==Synergies==
* {{J|Blueprint}} is a great partner.
==Trivia==
* The art is based on a meme.
"""
    out = curate_page("Test Joker", raw)

    assert out.startswith("# Test Joker\n")
    assert "- **Effect:** +4 Mult" in out
    assert "- **Rarity:** Common" in out
    assert "- **Buy price:** $2" in out
    assert "- **Unlock:** Win a run" in out
    assert "It provides +4 Mult to all played hands." in out
    assert "Test Joker is a Common Additive Mult Joker." in out
    for term in GUIDANCE_TERMS:
        assert term not in out.casefold()
    assert "Overview" not in out
    assert "Synergies" not in out
    assert "Trivia" not in out
    assert "meme" not in out


def test_mixed_effect_and_evaluation_sentence_keeps_the_effect_clause() -> None:
    raw = """'''Drunkard''' is a Common Effect Joker that provides +1 discard each round, making it easier to search for specific cards.
"""
    out = curate_page("Drunkard", raw)

    assert "provides +1 discard each round." in out
    assert "easier" not in out
    assert "search for specific cards" not in out


def test_rule_sentence_survives_an_evaluative_tail() -> None:
    raw = """{{Consumable info
| effect = Create 2 copies of 1 selected card in your hand
| type = Spectral
}}
'''Cryptid''' is a Spectral card that creates 2 copies of a selected card, allowing the player to easily create copies of a specific card in their deck.
"""
    out = curate_page("Cryptid", raw)

    assert "creates 2 copies of a selected card." in out
    assert "easily" not in out
    assert "specific card in their deck" not in out


def test_very_as_an_exact_reference_does_not_drop_the_rule() -> None:
    raw = """'''Trading Card''' is an Uncommon Economy Joker that gives $3 from discarding a single card on their very first discard each round, once per Blind.
"""
    out = curate_page("Trading Card", raw)

    assert "very first discard each round, once per Blind" in out


def test_factual_second_person_is_not_treated_as_advice() -> None:
    raw = """'''Splash''' is a Common Effect Joker that makes all the cards you play count when scoring, not just the ones that make up the formal Poker Hand.
"""
    out = curate_page("Splash", raw)

    assert "all the cards you play count when scoring" in out


def test_sentence_whose_rule_half_is_evaluative_is_dropped_whole() -> None:
    raw = """'''Steel Joker''' is an Uncommon Multiplicative Mult Joker that gives X0.2 Mult for each Steel card in your full deck. The combination of Steel cards in hand plus the high multiplier of Steel Joker can easily create high scoring hands.
"""
    out = curate_page("Steel Joker", raw)

    assert "gives X0.2 Mult for each Steel card" in out
    assert "high scoring hands" not in out


def test_boss_blind_keeps_description_and_score_but_not_strategy() -> None:
    raw = """{{Blind info
| number = 6
| title = The Wall
| image = The Wall.webp
| type = Boss
| description = Extra large blind
| ante = 2
| score = 4
| reward = 5
}}
'''The Wall''' is a [[Boss Blind]] where the player has to score 4 times the base score of a particular Ante.

==Strategies==
* {{J|Chicot}} can disable The Wall.
==Trivia==
* The icon is the Phoenician letter Heth.
==Score Requirements==
{{Blind Score|multiplier=4|boss=1|ante=2}}
"""
    out = curate_page("The Wall", raw)

    assert "- **Description:** Extra large blind" in out
    assert "- **Ante:** 2" in out
    assert "- **Score multiplier:** 4x" in out
    assert "- **Reward:** $5" in out
    assert "The Wall is a Boss Blind" in out
    assert "Score multiplier: 4x; Boss Blind; Ante 2." in out
    assert "Strategies" not in out
    assert "Trivia" not in out
    assert "Chicot" not in out
    assert "Phoenician" not in out


def test_deck_keeps_effect_and_starting_contents_but_not_synergies() -> None:
    raw = """{{Deck info
|number = 1
|title = Red Deck
|image = Red Deck.png
|limit = {{hl|red|+1}} discard every round
|unlock = Unlocked from start
}}
'''Red Deck''' is a [[Decks|deck]] which provides +1 discard every round.

==Starting Contents==
It contains the 52 cards of a normal deck: four suits, each with 13 cards.

==Synergies==
* {{D|Red}} pairs nicely with anything and enables lots of strategies.
"""
    out = curate_page("Red Deck", raw)

    assert "- **Effect:** +1 discard every round" in out
    assert "- **Unlock:** Unlocked from start" in out
    assert "## Starting Contents" in out
    assert "It contains the 52 cards of a normal deck" in out
    assert "Synergies" not in out
    assert "pairs nicely" not in out


def test_infobox_br_is_readable_and_punctuation_is_clean() -> None:
    raw = """{{Joker info
| effect = {{Chips|+250}},<br>{{hl|orange|-2}} hand size
| rarity = Rare
| type = Chips
}}
'''
Stuntman''' is a Rare Chips Joker that gives {{Chips|+250}} at the cost of -2 [[hand size]].
"""
    out = curate_page("Stuntman", raw)

    assert "- **Effect:** +250 Chips; -2 hand size" in out
    assert ",;" not in out


@pytest.mark.parametrize(
    ("sentence", "expected"),
    [
        ("X gives +4 Mult.", True),
        ("X's effect is +4 Mult unconditionally.", True),
        ("The Wall is a Boss Blind that requires four times the base score.", True),
        ("This Joker is unlocked once the player wins their first run.", True),
        ("X is a strong pickup early.", False),
        ("X scales badly late, sell it.", False),
        ("The player should buy X.", False),
        ("Use X to win.", False),
        ("It is recommended to buy X.", False),
        ("X is a good source of income.", False),
        ("X benefits from Y.", False),
        ("X is useful in the early game.", False),
        ("X is a great choice for a build.", False),
        (
            "Since The Duo offers only X2 Mult and has no scaling potential, "
            "it has limited utility past Ante 8.",
            False,
        ),
        ("The Duo grants X2 Mult whenever a hand containing a Pair is played.", True),
    ],
)
def test_keep_sentence(sentence: str, expected: bool) -> None:
    assert keep_sentence(sentence) is expected


def test_referential_sentence_is_not_orphaned_after_a_dropped_sentence() -> None:
    raw = """The player should buy X. Those cards are banned in the challenge.
"""
    out = curate_page("Orphan", raw)

    assert "should" not in out
    assert "Those cards" not in out


def test_guide_pages_are_omitted() -> None:
    raw = """{{Guide}}

== Early game ==
Use the best Joker and build around it.
"""
    out = curate_page("Guide: Test", raw)

    assert out.strip() == "# Guide: Test"
    for term in GUIDANCE_TERMS:
        assert term not in out.casefold()


def test_nested_lists_keep_their_indentation() -> None:
    raw = """Cards can refer to several types.
* Playing cards
** Tarot cards
** Planet cards
"""
    out = curate_page("Cards", raw)

    assert "- Playing cards" in out
    assert "  - Tarot cards" in out
    assert "  - Planet cards" in out


def test_wikitable_becomes_a_markdown_table() -> None:
    raw = """The following table lists examples.
{| class="wikitable"
! Name
! Effect
|-
| Joker
| {{Mult|+4}}
|-
| Blueprint
| Copies the Joker to the right
|}
"""
    out = curate_page("Table Test", raw)

    assert "| Name | Effect |" in out
    assert "| --- | --- |" in out
    assert "| Joker | +4 Mult |" in out
    assert "| Blueprint | Copies the Joker to the right |" in out


def test_entirely_evaluative_page_keeps_only_infobox_and_definition() -> None:
    raw = """{{Joker info
| effect = +1 discard each round
| rarity = Common
| type = Effect
}}
'''Drunkard''' is a Common Effect Joker. This makes it easier to search for cards. It is the best early pickup.
"""
    out = curate_page("Drunkard", raw)

    assert "- **Effect:** +1 discard each round" in out
    assert "Drunkard is a Common Effect Joker." in out
    assert "easier" not in out
    assert "best" not in out


def test_dropped_stake_table_points_at_the_per_stake_pages() -> None:
    raw = """There are 8 '''stakes''' in [[Balatro]], which become cumulatively more difficult.

== List of stakes ==
The 8 stakes, listed in the order that they are unlocked.
{{Stake Table|unlocks=1|images=1|stickers=1}}
"""
    out = curate_page("Stakes", raw)

    for name in (
        "White Stake",
        "Red Stake",
        "Green Stake",
        "Black Stake",
        "Blue Stake",
        "Purple Stake",
        "Orange Stake",
        "Gold Stake",
    ):
        assert name in out


def test_a_table_without_per_row_pages_stays_dropped() -> None:
    raw = """'''Jokers''' are the face of Balatro.

== List ==
{{Joker Table|rarity=Common}}
"""
    out = curate_page("Jokers", raw)

    assert "Jokers are the face of Balatro." in out
    assert "has its own page" not in out


def test_guidance_mode_keeps_directions_and_drops_recipes() -> None:
    from balatro_bench.curate import curate_page

    wikitext = (
        "== Early game ==\n"
        "* Work on building up your interest by holding up to at least {{Money|25}}.\n"
        "* Obtain scaling through jokers like {{J|Runner}} or {{J|Green Joker}}.\n"
        "== Builds and Synergies ==\n"
        "Pair Baron with Mime for a steel king build.\n"
        "== Mid Game ==\n"
        "Keep your money above {{Money|25}} for passive income.\n"
    )
    plain = curate_page("Guide: Test", wikitext)
    guided = curate_page(
        "Guide: Test", wikitext, guidance=True, card_titles=frozenset({"runner", "green joker"})
    )
    assert "interest" not in plain
    assert "interest" in guided
    assert "Runner" not in guided
    assert "Baron" not in guided
    assert "passive income" in guided


def test_lead_in_for_a_dropped_generated_table_goes_with_it() -> None:
    raw = """There are 8 types of enhanced cards:
{{Modifier Table|Enhancements|images=1}}

== Seals ==
Seals are applied to playing cards.
"""
    out = curate_page("Card modifiers", raw)

    assert "8 types of enhanced cards" not in out
    assert "Seals are applied to playing cards." in out


def test_section_ending_in_a_lead_in_loses_only_that_sentence() -> None:
    raw = """== Enhancements ==
There are 8 types of enhanced cards:
{{Modifier Table|Enhancements|images=1}}

== Seals ==
There are 4 types of seals:
{{Modifier Table|Seals|images=1}}
"""
    out = curate_page("Card modifiers", raw)

    assert "types of enhanced cards" not in out
    assert "types of seals" not in out
    assert "## Enhancements" not in out
    assert "## Seals" not in out


def test_lead_in_that_still_has_its_list_is_kept() -> None:
    raw = """Booster Packs come in five categories:
* Arcana Packs, containing Tarot cards.
* Celestial Packs, containing Planet cards.
"""
    out = curate_page("Booster Packs", raw)

    assert "come in five categories:" in out
    assert "- Arcana Packs" in out


def test_list_item_lead_in_without_children_is_dropped() -> None:
    raw = """Chips can be increased using:
* Modified cards:
** Bonus cards — +30 Chips
* Jokers:
{{Joker Table|Chips Jokers}}
"""
    out = curate_page("Chips", raw)

    assert "- Modified cards:" in out
    assert "  - Bonus cards" in out
    assert "Jokers:" not in out


def test_surviving_list_items_are_reindented_after_a_dropped_parent() -> None:
    raw = """Some Blinds are now banned on Challenge runs:
** banned Crimson Heart on Jokerless
** banned The Plant on Mad World
"""
    out = curate_page("Update", raw)

    assert "- banned Crimson Heart on Jokerless" in out
    assert "- banned The Plant on Mad World" in out
    assert "  - banned" not in out


def test_numbered_wiki_list_becomes_a_markdown_ordered_list() -> None:
    raw = """== Calculating buy cost ==
# Add up the item's:
## Base cost.
## Edition cost.
# Multiply this total by the discount.
"""
    out = curate_page("The Shop", raw)

    assert "1. Add up the item's:" in out
    assert "   1. Base cost." in out
    assert "1. Multiply this total by the discount." in out


def test_a_paragraph_before_a_list_stays_separate_from_it() -> None:
    raw = """By default, the shop sells:
* 2 random Booster Packs
* 1 Voucher
"""
    out = curate_page("The Shop", raw)

    assert "By default, the shop sells:\n\n- 2 random Booster Packs" in out


def test_broken_reference_to_a_removed_list_is_dropped() -> None:
    raw = """== Tags ==
All Tags not listed above can appear in any Ante.
"""
    out = curate_page("Spawn condition", raw)

    assert "not listed above" not in out
    assert "## Tags" not in out


def test_dpl_and_html_table_markup_is_removed() -> None:
    raw = """'''Jokers''' are the face of Balatro.

<dpl>
 allowcachedresults = true
 category = Jokers by number
</dpl>
"""
    out = curate_page("Jokers", raw)

    assert "Jokers are the face of Balatro." in out
    assert "allowcachedresults" not in out


def test_image_caption_bracket_does_not_leak() -> None:
    raw = """[[File:Set-up.png|none|thumb|780x780px|Captured from [https://example.com Calculator]]]
This method requires a specific deck.
"""
    out = curate_page("Guide: Test", raw, guidance=True)

    assert "]" not in out
    assert "This method requires a specific deck." in out


def test_guide_nested_list_becomes_nested_markdown() -> None:
    wikitext = (
        "== Early game ==\n"
        "* Prepare your main scoring method:\n"
        "** Focus on purchasing Planet cards.\n"
        "*** Also buy Planet cards for fallback hands.\n"
        "* Work on interest.\n"
    )
    out = curate_page("Guide: Test", wikitext, guidance=True)

    assert "- Prepare your main scoring method:" in out
    assert "  - Focus on purchasing Planet cards." in out
    assert "    - Also buy Planet cards for fallback hands." in out
    assert "- Work on interest." in out


def test_guide_drops_a_lead_in_whose_list_was_removed() -> None:
    wikitext = (
        "== Mid Game ==\n"
        "Scaling Jokers are the best choice, for example:\n"
        "* {{J|Cavendish}}: X3 Mult\n"
        "Always keep your money above {{Money|25}}.\n"
    )
    out = curate_page(
        "Guide: Test", wikitext, guidance=True, card_titles=frozenset({"cavendish"})
    )

    assert "for example:" not in out
    assert "Cavendish" not in out
    assert "Always keep your money above $25." in out


def test_guide_drops_a_placeholder_section() -> None:
    wikitext = (
        "== Mid Game ==\n"
        "Keep your money above {{Money|25}}.\n"
        "== Late Game (Ante 7-8) ==\n"
        "WIP\n"
    )
    out = curate_page("Guide: Test", wikitext, guidance=True)

    assert "WIP" not in out
    assert "Late Game" not in out
    assert "Keep your money above $25." in out


def test_guide_headings_use_the_page_heading_level() -> None:
    wikitext = (
        "== Early game ==\n"
        "Shape your deck's focus.\n"
        "=== Skipping ===\n"
        "Do not skip early blinds.\n"
    )
    out = curate_page("Guide: Test", wikitext, guidance=True)

    assert "## Early game" in out
    assert "### Skipping" in out
    assert "#### Skipping" not in out


def test_guide_drops_wiki_tables_and_their_lead_in() -> None:
    wikitext = (
        "== Card Addition ==\n"
        "These are the effects that add cards:\n"
        '{| class="wikitable"\n'
        "|+Determined\n"
        "!Name\n"
        "!Effect\n"
        "|-\n"
        "|{{Spectral|Cryptid}}\n"
        "|2 copies of the selected card\n"
        "|}\n"
        "== Card Removal ==\n"
        "Glass cards have a 1 in 4 chance to be destroyed.\n"
    )
    out = curate_page("Guide: Test", wikitext, guidance=True)

    assert "{|" not in out
    assert "|-" not in out
    assert "|+Determined" not in out
    assert "Cryptid" not in out
    assert "These are the effects that add cards:" not in out
    assert "## Card Removal" in out
    assert "Glass cards have a 1 in 4 chance to be destroyed." in out


def test_guide_keeps_a_cross_reference_to_a_guide_page() -> None:
    wikitext = (
        "== Deck Manipulation ==\n"
        "Tarot and Spectral cards modify your deck.\n"
        "See [[Guide: Deck Manipulation]] for more information.\n"
    )
    out = curate_page("Guide: Scaling", wikitext, guidance=True)

    assert "See Guide: Deck Manipulation for more information." in out
