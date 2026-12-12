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

# Balatro game artwork

The site displays Balatro card artwork in two places. The home page hero stage
uses the sprite layers committed under `site/public/jokers/`. Replay pages may
display card images that the Pages workflow stages at build time from a private
asset repository; those images are not committed to this repository.

- Source: Balatro Wiki file pages at <https://balatrowiki.org/images/>, which
  host sprites from *Balatro*. The home-page sprites are `Joker.png`,
  `Blueprint.png`, `Triboulet.png`, and `Perkeo.png`, native 142x190 pixel art.
  The replay images are sourced from the same wiki file pages.
- Rights: Balatro game artwork remains the property of LocalThunk and Playstack.
  The CC BY-NC-SA 3.0 license above covers the wiki text snapshot only; it does
  not cover any game image. Some wiki file pages label an image as fair use and
  most state no license. This repository does not grant any license or
  permission to reuse the artwork, and no permission from the rights holders is
  claimed.
- Use: this project uses the artwork for non-commercial benchmark presentation.
- Modification: on the home page, each of the four committed sprites is split
  into a card-stock layer (`*-bg.png`), an isolated character layer
  (`*-fg.png`), and a soft silhouette mask (`*-shadow.png`) so the character
  can float above the card in the 3D stage. Pixel content is otherwise
  unchanged.
