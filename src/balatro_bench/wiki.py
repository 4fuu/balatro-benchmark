"""Offline reader for a curated Balatro Wiki snapshot.

The snapshot is the directory written by ``tools/fetch_wiki.py``: a manifest
plus one Markdown file per article.  Nothing here touches the network.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class WikiHit:
    """One search result: the article title and a short context snippet.

    ``exact`` is True when the query named this article's title exactly, so a
    caller can tell a direct hit from a page that merely mentions the query.
    """

    title: str
    snippet: str
    exact: bool = False


class Wiki:
    """Read and search a curated snapshot.

    Parameters
    ----------
    root:
        Directory containing ``manifest.json`` and the page files it names.
    """

    def __init__(self, root: Path) -> None:
        self.root = Path(root)
        manifest_path = self.root / "manifest.json"
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except FileNotFoundError as exc:
            raise FileNotFoundError(f"missing wiki manifest: {manifest_path}") from exc

        pages = manifest.get("pages")
        if not isinstance(pages, list):
            raise ValueError(f"manifest has no page list: {manifest_path}")

        self._entries: dict[str, dict] = {}
        self._bodies: dict[str, str] = {}
        self._plain: dict[str, str] = {}
        self._by_fold: dict[str, str] = {}
        for entry in pages:
            # A page the curator reduced to its title is a guide. Keeping it in
            # the index would tell the agent that advice exists and where, so it
            # stays out of search, listings, and reads entirely.
            if entry.get("omitted"):
                continue
            title = entry["title"]
            path = self.root / entry["file"]
            try:
                body = path.read_text(encoding="utf-8")
            except FileNotFoundError as exc:
                raise FileNotFoundError(
                    f"manifest names a missing page file: {path}"
                ) from exc
            self._entries[title] = entry
            self._bodies[title] = body
            self._plain[title] = _plain_text(body)
            self._by_fold[title.casefold()] = title
        self._titles = sorted(self._entries, key=lambda title: (title.casefold(), title))

    def search(self, query: str, limit: int = 10) -> list[WikiHit]:
        """Find articles by exact title, then by text match.

        Both parts are case-insensitive, and an exact title match also ignores
        underscores and surrounding spaces, so ``BLUEPRINT``, ``blueprint`` and
        ``Blueprint_`` all name the same article. "Exact" describes how the
        match is decided, not that it is case-sensitive: the title either equals
        the query or it does not.

        An article whose title equals the query comes first with ``exact=True``.
        The remaining slots are filled with the wider text search over titles
        and bodies, ordered with title matches first, every query term required,
        each carrying ``exact=False``. So a query for a card's name returns that
        card marked exact, followed by the pages that mention it and are not.
        """
        if limit <= 0:
            return []
        query = query.strip()
        if not query:
            return []
        exact = self._canonical_title(query)
        hits: list[WikiHit] = []
        if exact is not None:
            hits.append(
                WikiHit(
                    title=exact,
                    snippet=_snippet(self._plain[exact], exact.casefold(), []),
                    exact=True,
                )
            )

        tokens = [token for token in re.findall(r"\w+", query.casefold()) if token]
        if not tokens:
            return hits
        query_norm = re.sub(r"\s+", " ", query.casefold()).strip()

        scored: list[tuple[int, str]] = []
        for title in self._titles:
            title_fold = title.casefold()
            body_fold = self._plain[title].casefold()
            if len(tokens) > 2:
                if query_norm not in title_fold and query_norm not in body_fold:
                    continue
            elif not all(
                token in title_fold or token in body_fold for token in tokens
            ):
                continue
            score = 0
            if title_fold == query_norm:
                score += 10_000
            elif title_fold.startswith(query_norm):
                score += 6_000
            elif query_norm in title_fold:
                score += 4_000
            if all(token in title_fold for token in tokens):
                score += 2_000
            for token in tokens:
                if token in title_fold:
                    score += 100
                score += min(body_fold.count(token), 20) * 10
            if len(tokens) > 1 and query_norm in body_fold:
                score += 100
            scored.append((score, title))

        scored.sort(key=lambda item: (-item[0], item[1].casefold(), item[1]))
        for _, title in scored:
            if len(hits) >= limit:
                break
            # The exact hit already occupies the first slot.
            if title == exact:
                continue
            hits.append(
                WikiHit(
                    title=title,
                    snippet=_snippet(
                        self._plain[title], query_norm, tokens
                    ),
                    exact=False,
                )
            )
        return hits

    def page(self, title: str) -> str | None:
        """Return the Markdown for an article, or ``None`` if it is absent."""
        canonical = self._canonical_title(title)
        if canonical is None:
            return None
        return self._bodies[canonical]

    def titles(self) -> list[str]:
        """All article titles, sorted case-insensitively."""
        return list(self._titles)

    def _canonical_title(self, title: str) -> str | None:
        if not isinstance(title, str):
            return None
        candidate = re.sub(r"\s+", " ", title.replace("_", " ").strip())
        if not candidate:
            return None
        if candidate in self._entries:
            return candidate
        return self._by_fold.get(candidate.casefold())


def _plain_text(markdown: str) -> str:
    text = re.sub(r"^#{1,6}\s*", "", markdown, flags=re.MULTILINE)
    text = re.sub(r"^\s*[-*]\s+", "", text, flags=re.MULTILINE)
    text = re.sub(r"\*\*(.*?)\*\*", r"\1", text)
    text = text.replace("`", "").replace("\\|", " ")
    text = text.replace("|", " ")
    text = re.sub(r"-{3,}", " ", text)
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def _snippet(text: str, query: str, tokens: list[str], width: int = 180) -> str:
    folded = text.casefold()
    position = folded.find(query)
    if position < 0:
        for token in tokens:
            position = folded.find(token)
            if position >= 0:
                break
    if position < 0:
        snippet = text[:width].strip()
        return snippet + ("…" if len(text) > width else "")

    start = max(0, position - width // 3)
    end = min(len(text), start + width)
    if start > 0:
        space = text.rfind(" ", 0, start)
        if space >= 0:
            start = space + 1
    if end < len(text):
        space = text.find(" ", end)
        if space >= 0:
            end = space
    snippet = text[start:end].strip()
    if start > 0:
        snippet = "…" + snippet
    if end < len(text):
        snippet += "…"
    return snippet
