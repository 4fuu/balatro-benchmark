#!/usr/bin/env python3
"""Fetch and curate an offline snapshot of the Balatro Wiki.

The script walks namespace 0, skips redirects, and writes one Markdown file
per article plus a manifest that records the exact revision used.  A manifest
doubles as a pin: a later run fetches those revision ids again instead of
whatever is current on the wiki, so the same manifest reproduces the same
snapshot.  Pass --refresh to start a new snapshot from current revisions.

Usage:
    python tools/fetch_wiki.py --out data/wiki
    python tools/fetch_wiki.py --out data/wiki --verify
    python tools/fetch_wiki.py --out data/wiki --force
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Iterable, Iterator

try:
    from balatro_bench.curate import curate_page, is_omitted, extract_infobox, OMITTED_PAGE_PREFIXES, OMITTED_PAGE_TITLES
except ModuleNotFoundError:  # running from a checkout without an editable install
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
    from balatro_bench.curate import curate_page, is_omitted, extract_infobox, OMITTED_PAGE_PREFIXES, OMITTED_PAGE_TITLES

API_URL = "https://balatrowiki.org/api.php"
WIKI_URL = "https://balatrowiki.org/wiki/"
USER_AGENT = (
    "balatro-benchmark/0.1 (offline wiki snapshot for an agent benchmark; "
    "https://github.com/4fuu/balatro-benchmark)"
)
BATCH_SIZE = 50
LICENSE = "CC BY-NC-SA 3.0"


class RetryableError(RuntimeError):
    pass


class WikiAPI:
    """Small, polite MediaWiki API client."""

    def __init__(
        self,
        *,
        sleep: float = 0.5,
        retries: int = 5,
        timeout: float = 60.0,
    ) -> None:
        self.sleep = sleep
        self.retries = retries
        self.timeout = timeout

    def list_articles(self) -> list[str]:
        titles: list[str] = []
        params: dict[str, str] = {
            "list": "allpages",
            "apnamespace": "0",
            "aplimit": "500",
            "apfilterredir": "nonredirects",
        }
        while True:
            payload = self._query(params)
            titles.extend(page["title"] for page in payload["query"]["allpages"])
            if not payload.get("continue"):
                break
            params.update(payload["continue"])
        return sorted(titles)

    def count_redirects(self) -> int:
        total = 0
        params: dict[str, str] = {
            "list": "allpages",
            "apnamespace": "0",
            "aplimit": "500",
            "apfilterredir": "redirects",
        }
        while True:
            payload = self._query(params)
            total += len(payload["query"]["allpages"])
            if not payload.get("continue"):
                break
            params.update(payload["continue"])
        return total

    def fetch_by_titles(self, titles: Iterable[str]) -> dict[str, dict[str, Any]]:
        pages: dict[str, dict[str, Any]] = {}
        for batch in _chunks(list(titles), BATCH_SIZE):
            payload = self._query(
                {
                    "prop": "revisions",
                    "rvprop": "content|ids|timestamp",
                    "rvslots": "main",
                    "titles": "|".join(batch),
                }
            )
            for page in payload["query"]["pages"]:
                pages[page["title"]] = page
        return pages

    def fetch_by_revids(self, revids: Iterable[int]) -> dict[int, dict[str, Any]]:
        """Return revision id -> {page, revision} for exact revisions."""
        found: dict[int, dict[str, Any]] = {}
        for batch in _chunks(list(revids), BATCH_SIZE):
            payload = self._query(
                {
                    "prop": "revisions",
                    "rvprop": "content|ids|timestamp",
                    "rvslots": "main",
                    "revids": "|".join(str(revid) for revid in batch),
                }
            )
            for page in payload["query"]["pages"]:
                for revision in page.get("revisions", []):
                    found[revision["revid"]] = {
                        "page": page,
                        "revision": revision,
                    }
            for bad in payload["query"].get("badrevids", []):
                print(
                    f"warning: revision {bad.get('revid')} is unavailable",
                    file=sys.stderr,
                )
        return found

    def _query(self, params: dict[str, str], attempt: int = 1) -> dict[str, Any]:
        data = {
            "action": "query",
            "format": "json",
            "formatversion": "2",
            "maxlag": "5",
            **params,
        }
        request = urllib.request.Request(
            API_URL,
            data=urllib.parse.urlencode(data).encode("utf-8"),
            headers={
                "User-Agent": USER_AGENT,
                "Accept": "application/json",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                body = response.read()
            payload = json.loads(body)
            if "error" in payload:
                error = payload["error"]
                if error.get("code") == "maxlag":
                    raise RetryableError("server reported maxlag")
                raise RuntimeError(
                    f"API error {error.get('code')}: {error.get('info')}"
                )
            time.sleep(self.sleep)
            return payload
        except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError, json.JSONDecodeError, RetryableError) as exc:
            if attempt >= self.retries:
                if isinstance(exc, urllib.error.HTTPError):
                    detail = exc.read().decode("utf-8", "replace")[:500]
                    raise RuntimeError(
                        f"HTTP {exc.code} after {attempt} attempts: {detail}"
                    ) from exc
                raise RuntimeError(
                    f"request failed after {attempt} attempts: {exc}"
                ) from exc
            delay = min(2**attempt, 30)
            if isinstance(exc, urllib.error.HTTPError) and exc.code == 429:
                retry_after = exc.headers.get("Retry-After", "")
                if retry_after.isdigit():
                    delay = max(delay, int(retry_after))
            print(
                f"warning: {exc}; retrying in {delay}s "
                f"({attempt}/{self.retries})",
                file=sys.stderr,
            )
            time.sleep(delay)
            return self._query(params, attempt + 1)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    out = Path(args.out)
    pages_dir = out / "pages"
    manifest_path = out / "manifest.json"
    pages_dir.mkdir(parents=True, exist_ok=True)

    manifest = _read_manifest(manifest_path) if manifest_path.exists() else None
    if args.refresh:
        manifest = None
    entries = {entry["title"]: entry for entry in (manifest or {}).get("pages", [])}
    used_names = {entry["file"].casefold() for entry in entries.values()}
    complete = bool(manifest and manifest.get("complete"))

    if args.verify and manifest is not None:
        return _verify(manifest, out)

    client = WikiAPI(sleep=args.sleep, retries=args.retries, timeout=args.timeout)

    if manifest is not None and complete:
        redirect_count = int(manifest.get("redirect_count", 0))
        targets = list(entries.values())
        if not args.force:
            targets = [
                entry for entry in targets if not (out / entry["file"]).exists()
            ]
        if not targets:
            print(
                f"snapshot complete: {len(entries)} pages, "
                f"{redirect_count} redirects skipped, nothing to fetch"
            )
            if args.guidance:
                _apply_guidance(client, out, entries, manifest_path, redirect_count)
            return 0
        print(f"refreshing {len(targets)} pinned pages")
        ok = _fetch_pinned(
            client, targets, entries, out, manifest_path, redirect_count, complete=True
        )
        if not ok:
            return 1
        if args.verify:
            return _verify(_read_manifest(manifest_path), out)
        return 0

    titles = client.list_articles()
    total_titles = len(titles)
    if manifest is not None and manifest.get("redirect_count") is not None:
        redirect_count = int(manifest["redirect_count"])
    else:
        redirect_count = client.count_redirects()
    print(
        f"listed {len(titles)} articles and {redirect_count} redirects",
        file=sys.stderr,
    )

    if args.limit is not None:
        titles = titles[: args.limit]

    existing_titles = set(entries)
    pinned_targets = [
        entry
        for title, entry in entries.items()
        if args.force or not (out / entry["file"]).exists()
    ]
    current_titles = [title for title in titles if title not in existing_titles]
    if args.limit is not None:
        current_titles = current_titles[: max(0, args.limit - len(entries))]

    ok = True
    if pinned_targets:
        ok = _fetch_pinned(
            client,
            pinned_targets,
            entries,
            out,
            manifest_path,
            redirect_count,
            complete=False,
        ) and ok
    if current_titles:
        ok = _fetch_current(
            client,
            current_titles,
            entries,
            used_names,
            out,
            manifest_path,
            redirect_count,
            complete=False,
        ) and ok

    remaining = [title for title in titles if title not in entries]
    complete = (
        ok
        and args.limit is None
        and not remaining
        and all((out / entry["file"]).exists() for entry in entries.values())
    )
    _write_manifest(
        manifest_path,
        entries,
        redirect_count=redirect_count,
        complete=complete,
    )
    if not complete:
        print(
            f"snapshot incomplete: {len(entries)} of {total_titles} articles, "
            "re-run to resume",
            file=sys.stderr,
        )
        return 1
    print(
        f"snapshot complete: {len(entries)} pages, "
        f"{redirect_count} redirects skipped, manifest {manifest_path}"
    )
    if args.verify:
        return _verify(_read_manifest(manifest_path), out)
    if args.guidance:
        _apply_guidance(client, out, entries, manifest_path, redirect_count)
    return 0


def _apply_guidance(
    client: WikiAPI,
    out: Path,
    entries: dict[str, dict[str, Any]],
    manifest_path: Path,
    redirect_count: int,
) -> None:
    """Rewrite the strategy guides keeping only big-direction gameplay prose.

    Specific cards, tags and blinds are identified from the definition sentence
    of their already-curated pages, so any guide line linking to one is a
    loadout or counter recipe and is dropped.
    """
    specific: set[str] = set()
    card_templates = {
        "joker info", "consumable info", "voucher info", "deck info",
        "tag info", "blind info", "challenge info", "modifier info",
    }
    raws = client.fetch_by_titles(list(entries))
    for title, found in raws.items():
        raw = found["revisions"][0]["slots"]["main"]["content"]
        infobox, _ = extract_infobox(raw)
        if infobox is not None and infobox.template in card_templates:
            specific.add(title.casefold())
    guides = [
        title
        for title in entries
        if title.casefold().startswith(OMITTED_PAGE_PREFIXES)
        and title.casefold() not in OMITTED_PAGE_TITLES
    ]
    if not guides:
        return
    found = client.fetch_by_revids([entries[title]["revid"] for title in guides])
    for title in guides:
        revision = found.get(entries[title]["revid"])
        if revision is None:
            continue
        raw = revision["revision"]["slots"]["main"]["content"]
        markdown = curate_page(title, raw, guidance=True, card_titles=frozenset(specific))
        _write_atomic(out / entries[title]["file"], markdown)
        entries[title]["curated_chars"] = len(markdown)
        entries[title]["curated_sha256"] = _sha256(markdown)
    _write_manifest(manifest_path, entries, redirect_count=redirect_count, complete=True)
    manifest = _read_manifest(manifest_path)
    manifest["guidance"] = True
    _write_atomic(manifest_path, json.dumps(manifest, indent=2, ensure_ascii=False, sort_keys=True) + "\n")
    print(f"guidance pass: {len(guides)} guides kept as gameplay directions", file=sys.stderr)


def _fetch_current(
    client: WikiAPI,
    titles: list[str],
    entries: dict[str, dict[str, Any]],
    used_names: set[str],
    out: Path,
    manifest_path: Path,
    redirect_count: int,
    *,
    complete: bool,
) -> bool:
    ok = True
    for start in range(0, len(titles), BATCH_SIZE):
        batch = titles[start : start + BATCH_SIZE]
        pages = client.fetch_by_titles(batch)
        for title in batch:
            page = pages.get(title)
            if page is None or page.get("missing") or "revisions" not in page:
                print(f"warning: no revision for {title!r}", file=sys.stderr)
                ok = False
                continue
            raw = page["revisions"][0]["slots"]["main"]["content"]
            if page.get("redirect") is not None or re.match(
                r"^\s*#redirect\b", raw, re.IGNORECASE
            ):
                print(f"warning: {title!r} became a redirect; skipped", file=sys.stderr)
                continue
            filename = _filename(title, used_names)
            entries[title] = _write_entry(
                title, raw, page["revisions"][0], out, filename
            )
        _write_manifest(
            manifest_path,
            entries,
            redirect_count=redirect_count,
            complete=complete and ok,
        )
        print(f"fetched {min(start + BATCH_SIZE, len(titles))}/{len(titles)}")
    return ok


def _fetch_pinned(
    client: WikiAPI,
    targets: list[dict[str, Any]],
    entries: dict[str, dict[str, Any]],
    out: Path,
    manifest_path: Path,
    redirect_count: int,
    *,
    complete: bool,
) -> bool:
    ok = True
    for start in range(0, len(targets), BATCH_SIZE):
        batch = targets[start : start + BATCH_SIZE]
        found = client.fetch_by_revids(entry["revid"] for entry in batch)
        for entry in batch:
            result = found.get(entry["revid"])
            if result is None:
                print(
                    f"warning: revision {entry['revid']} for "
                    f"{entry['title']!r} is unavailable",
                    file=sys.stderr,
                )
                ok = False
                continue
            revision = result["revision"]
            raw = revision["slots"]["main"]["content"]
            entries[entry["title"]] = _write_entry(
                entry["title"],
                raw,
                revision,
                out,
                entry["file"],
                source_url=entry.get("url"),
            )
        _write_manifest(
            manifest_path,
            entries,
            redirect_count=redirect_count,
            complete=complete and ok,
        )
        print(f"fetched {min(start + BATCH_SIZE, len(targets))}/{len(targets)} pinned")
    return ok


def _write_entry(
    title: str,
    raw: str,
    revision: dict[str, Any],
    out: Path,
    filename: str,
    *,
    source_url: str | None = None,
) -> dict[str, Any]:
    markdown = curate_page(title, raw)
    _write_atomic(out / filename, markdown)
    return {
        "title": title,
        "revid": revision["revid"],
        "timestamp": revision["timestamp"],
        "url": source_url or _source_url(title),
        "file": filename,
        "raw_chars": len(raw),
        "curated_chars": len(markdown),
        "raw_sha256": _sha256(raw),
        "curated_sha256": _sha256(markdown),
        "omitted": is_omitted(title, raw),
    }


def _read_manifest(path: Path) -> dict[str, Any]:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise SystemExit(f"cannot read manifest {path}: {exc}") from exc


def _write_manifest(
    path: Path,
    entries: dict[str, dict[str, Any]],
    *,
    redirect_count: int,
    complete: bool,
) -> None:
    pages = sorted(entries.values(), key=lambda entry: (entry["title"].casefold(), entry["title"]))
    payload = {
        "api": API_URL,
        "complete": complete,
        "generator": "tools/fetch_wiki.py",
        "license": LICENSE,
        "page_count": len(pages),
        "pages": pages,
        "redirect_count": redirect_count,
        "source": "https://balatrowiki.org",
    }
    _write_atomic(path, json.dumps(payload, indent=2, ensure_ascii=False, sort_keys=True) + "\n")


def _verify(manifest: dict[str, Any], out: Path) -> int:
    missing: list[str] = []
    mismatched: list[str] = []
    for entry in manifest.get("pages", []):
        path = out / entry["file"]
        if not path.exists():
            missing.append(entry["title"])
            continue
        if _sha256(path.read_text(encoding="utf-8")) != entry.get("curated_sha256"):
            mismatched.append(entry["title"])
    if not manifest.get("complete"):
        print("warning: manifest is not marked complete", file=sys.stderr)
    if missing:
        print(f"missing pages: {len(missing)}", file=sys.stderr)
        for title in missing[:20]:
            print(f"  {title}", file=sys.stderr)
    if mismatched:
        print(f"pages whose content does not match the manifest: {len(mismatched)}", file=sys.stderr)
        for title in mismatched[:20]:
            print(f"  {title}", file=sys.stderr)
    if missing or mismatched or not manifest.get("complete"):
        return 1
    print(f"verified {len(manifest['pages'])} pages")
    return 0


def _filename(title: str, used_names: set[str]) -> str:
    base = re.sub(r'[\\/:*?"<>|\x00-\x1f]', "_", title).strip().strip(".") or "page"
    candidate = f"pages/{base}.md"
    counter = 2
    while candidate.casefold() in used_names:
        candidate = f"pages/{base}~{counter}.md"
        counter += 1
    used_names.add(candidate.casefold())
    return candidate


def _source_url(title: str) -> str:
    return WIKI_URL + urllib.parse.quote(title.replace(" ", "_"), safe="")


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _write_atomic(path: Path, text: str) -> None:
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(text, encoding="utf-8", newline="\n")
    os.replace(temporary, path)


def _chunks(items: list[Any], size: int) -> Iterator[list[Any]]:
    for start in range(0, len(items), size):
        yield items[start : start + size]


def _parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--out",
        default="data/wiki",
        help="target directory (default: data/wiki)",
    )
    parser.add_argument(
        "--guidance",
        action="store_true",
        help="keep strategy guides as big-direction gameplay prose (no loadout recipes)",
    )
    parser.add_argument(
        "--refresh",
        action="store_true",
        help="ignore an existing manifest and fetch current revisions",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="re-fetch every page in the manifest, even if its file exists",
    )
    parser.add_argument(
        "--verify",
        action="store_true",
        help="check page files against the manifest hashes",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="fetch at most this many pages (leaves the manifest incomplete)",
    )
    parser.add_argument(
        "--sleep",
        type=float,
        default=0.5,
        help="seconds to wait after each API request (default: 0.5)",
    )
    parser.add_argument(
        "--retries",
        type=int,
        default=5,
        help="attempts per API request (default: 5)",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=60.0,
        help="request timeout in seconds (default: 60)",
    )
    return parser.parse_args(argv)


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        print("interrupted; re-run to resume", file=sys.stderr)
        raise SystemExit(130)
