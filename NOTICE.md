# Balatro Wiki notice

The optional offline wiki snapshot built by `tools/fetch_wiki.py` contains text
derived from the Balatro Wiki at <https://balatrowiki.org>.

- Source: Balatro Wiki, <https://balatrowiki.org>
- License: Creative Commons Attribution-NonCommercial-ShareAlike 3.0 Unported
  (CC BY-NC-SA 3.0), <https://creativecommons.org/licenses/by-nc-sa/3.0/>
- Attribution: the text is derived from the Balatro Wiki contributors.
- Modification: the snapshot parser keeps infobox fields and factual prose and
  removes guidance sections, evaluative sentences, and wiki navigation. The
  resulting files are a modified adaptation and are distributed under the same
  CC BY-NC-SA 3.0 license.

The snapshot is committed under `data/wiki/`, and `data/wiki/manifest.json`
pins the exact revision of every page, so a checkout carries the same wiki
without needing network access. Run `tools/fetch_wiki.py --out data/wiki
--verify` to check it, or pass `--refresh` to build a new snapshot from the
current wiki.

Balatro is a game by LocalThunk, published by Playstack. This project is not
affiliated with or endorsed by the Balatro Wiki, LocalThunk, or Playstack.
