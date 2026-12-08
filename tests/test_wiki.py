from __future__ import annotations

import json
from pathlib import Path

import pytest

from balatro_bench.wiki import Wiki, WikiHit


def make_wiki(tmp_path: Path, pages: dict[str, str]) -> Path:
    root = tmp_path / "wiki"
    (root / "pages").mkdir(parents=True)
    entries = []
    for index, (title, body) in enumerate(pages.items(), start=1):
        filename = title.replace(" ", "_") + ".md"
        (root / "pages" / filename).write_text(body, encoding="utf-8")
        entries.append(
            {
                "title": title,
                "file": f"pages/{filename}",
                "revid": index,
                "timestamp": "2026-01-01T00:00:00Z",
                "url": f"https://balatrowiki.org/wiki/{title.replace(' ', '_')}",
            }
        )
    manifest = {
        "complete": True,
        "page_count": len(entries),
        "redirect_count": 0,
        "pages": entries,
    }
    (root / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    return root


@pytest.fixture()
def wiki(tmp_path: Path) -> Wiki:
    return Wiki(
        make_wiki(
            tmp_path,
            {
                "Blueprint": (
                    "# Blueprint\n\n- **Effect:** Copies the ability of the Joker "
                    "to the right\n- **Rarity:** Rare\n\nBlueprint is a Rare Effect "
                    "Joker that copies the effect of the Joker to its right."
                ),
                "Red Deck": (
                    "# Red Deck\n\n- **Effect:** +1 discard every round\n\n"
                    "The Red Deck is a deck which provides +1 discard every round."
                ),
                "The Wall": (
                    "# The Wall\n\n- **Description:** Extra large blind\n\n"
                    "The Wall is a Boss Blind that requires four times the base score."
                ),
                "Notes": (
                    "# Notes\n\nA page that mentions Red and The Wall in its body "
                    "without being either article."
                ),
            },
        )
    )


def test_titles_are_sorted_case_insensitively(wiki: Wiki) -> None:
    assert wiki.titles() == ["Blueprint", "Notes", "Red Deck", "The Wall"]


def test_page_lookup_is_exact_case_insensitive_and_underscore_tolerant(
    wiki: Wiki,
) -> None:
    assert "Blueprint" in wiki.page("Blueprint")
    assert "Blueprint" in wiki.page("blueprint")
    assert "Blueprint" in wiki.page(" Blueprint ")
    assert "Red Deck" in wiki.page("red_deck")
    assert wiki.page("missing page") is None
    assert wiki.page("") is None


def test_search_ranks_title_matches_first(wiki: Wiki) -> None:
    hits = wiki.search("wall")
    assert hits
    assert isinstance(hits[0], WikiHit)
    assert hits[0].title == "The Wall"
    assert "Wall" in hits[0].snippet
    assert {hit.title for hit in hits} >= {"The Wall", "Notes"}


def test_search_is_case_insensitive_and_phrase_aware(wiki: Wiki) -> None:
    assert wiki.search("WALL")[0].title == "The Wall"
    assert wiki.search("red deck")[0].title == "Red Deck"
    assert wiki.search("BLUEPRINT")[0].title == "Blueprint"


def test_search_matches_body_text(wiki: Wiki) -> None:
    hits = wiki.search("discard")
    assert hits
    assert hits[0].title == "Red Deck"
    assert "discard" in hits[0].snippet.casefold()


def test_search_requires_every_term(wiki: Wiki) -> None:
    assert wiki.search("wall blueprint") == []


def test_search_limit_and_empty_query(wiki: Wiki) -> None:
    assert len(wiki.search("the", limit=1)) == 1
    assert wiki.search("the", limit=0) == []
    assert wiki.search("") == []
    assert wiki.search("   ") == []
    assert wiki.search("no-such-token") == []


def test_search_snippet_marks_truncation(wiki: Wiki) -> None:
    hits = wiki.search("discard", limit=1)
    assert hits[0].snippet
    assert len(hits[0].snippet) <= 200


def test_missing_manifest_is_reported(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        Wiki(tmp_path / "absent")


def test_missing_page_file_is_reported(tmp_path: Path) -> None:
    root = make_wiki(tmp_path, {"Only": "# Only\n\nBody."})
    (root / "pages" / "Only.md").unlink()
    with pytest.raises(FileNotFoundError):
        Wiki(root)


def test_omitted_pages_are_absent_from_search_listing_and_reads(tmp_path: Path) -> None:
    root = make_wiki(
        tmp_path,
        {
            "Blueprint": "# Blueprint\n\nCopies the Joker to the right.",
            "Guide: General strategy": "# Guide: General strategy\n",
        },
    )
    manifest_path = root / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    for entry in manifest["pages"]:
        entry["omitted"] = entry["title"].startswith("Guide:")
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")

    wiki = Wiki(root)

    assert wiki.titles() == ["Blueprint"]
    assert wiki.search("strategy") == []
    assert wiki.search("guide") == []
    assert wiki.page("Guide: General strategy") is None
    assert [hit.title for hit in wiki.search("joker")] == ["Blueprint"]


def test_exact_title_comes_first_and_is_marked(tmp_path: Path) -> None:
    wiki = Wiki(
        make_wiki(
            tmp_path,
            {
                "Blueprint": "# Blueprint\n\nCopies the Joker to the right.",
                "Brainstorm": "# Brainstorm\n\nUnlike Blueprint, copies the leftmost Joker.",
            },
        )
    )

    hits = wiki.search("blueprint")

    assert [hit.title for hit in hits] == ["Blueprint", "Brainstorm"]
    assert [hit.exact for hit in hits] == [True, False]


@pytest.mark.parametrize(
    "query",
    ["blueprint", "BLUEPRINT", "BlUePrInT", "  blueprint  ", "Blueprint_", "blueprint_"],
)
def test_exact_title_match_ignores_case_spaces_and_underscores(
    tmp_path: Path, query: str
) -> None:
    wiki = Wiki(
        make_wiki(
            tmp_path,
            {
                "Blueprint": "# Blueprint\n\nCopies the Joker to the right.",
                "Brainstorm": "# Brainstorm\n\nUnlike Blueprint, copies the leftmost Joker.",
            },
        )
    )

    hits = wiki.search(query)

    assert hits[0].title == "Blueprint"
    assert hits[0].exact is True


def test_related_hits_are_case_insensitive_too(tmp_path: Path) -> None:
    wiki = Wiki(
        make_wiki(
            tmp_path,
            {
                "Blueprint": "# Blueprint\n\nCopies the Joker to the right.",
                "Brainstorm": "# Brainstorm\n\nUnlike Blueprint, copies the leftmost Joker.",
            },
        )
    )

    lower = [hit.title for hit in wiki.search("blueprint")]
    upper = [hit.title for hit in wiki.search("BLUEPRINT")]

    assert lower == upper
    assert "Brainstorm" in upper


def test_no_exact_title_means_every_hit_is_fuzzy(tmp_path: Path) -> None:
    wiki = Wiki(
        make_wiki(tmp_path, {"The Empress": "# The Empress\n\nEnhances 2 cards."})
    )

    hits = wiki.search("empress")

    assert [hit.title for hit in hits] == ["The Empress"]
    assert all(not hit.exact for hit in hits)


def test_exact_hit_does_not_appear_twice(tmp_path: Path) -> None:
    wiki = Wiki(make_wiki(tmp_path, {"Blueprint": "# Blueprint\n\nCopies the Joker."}))

    hits = wiki.search("Blueprint", limit=5)

    assert [hit.title for hit in hits] == ["Blueprint"]
    assert hits[0].exact is True


def test_limit_counts_the_exact_hit(tmp_path: Path) -> None:
    wiki = Wiki(
        make_wiki(
            tmp_path,
            {
                "Blueprint": "# Blueprint\n\nCopies the Joker.",
                "Brainstorm": "# Brainstorm\n\nUnlike Blueprint, the leftmost.",
                "Rare Tag": "# Rare Tag\n\nUnlocks Blueprint.",
            },
        )
    )

    hits = wiki.search("Blueprint", limit=2)

    assert len(hits) == 2
    assert hits[0].exact is True
