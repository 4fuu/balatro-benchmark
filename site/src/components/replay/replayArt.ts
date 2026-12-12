/**
 * Exact id-to-path table for the optional replay artwork. The paths are
 * relative to `site/replay-assets`, which is ignored and only populated when
 * the private deck is present at build time. Nothing here reads a locale.
 */

import { JOKER_NAMES, VOUCHER_NAMES } from '../../lib/gameTerms';
import {
  CONSUMABLE_NAMES,
  EXTRA_JOKER_NAMES,
  EXTRA_VOUCHER_NAMES,
} from './gameTermsReplay';

type EnglishNames = Record<string, string>;

const englishNames = (...tables: Array<Record<string, { en: string }>>): EnglishNames => {
  const out: EnglishNames = {};
  for (const table of tables) {
    for (const [id, name] of Object.entries(table)) out[id] = name.en;
  }
  return out;
};

/** Jokers present in published runs but not yet listed in the display tables. */
const EXTRA_JOKER_EN: EnglishNames = {
  j_bootstraps: 'Bootstraps',
  j_constellation: 'Constellation',
  j_dna: 'DNA',
  j_drivers_license: "Driver's License",
  j_family: 'The Family',
  j_flash: 'Flash Card',
  j_flower_pot: 'Flower Pot',
  j_glass: 'Glass Joker',
  j_hack: 'Hack',
  j_hit_the_road: 'Hit the Road',
  j_lucky_cat: 'Lucky Cat',
  j_midas_mask: 'Midas Mask',
  j_mr_bones: 'Mr. Bones',
  j_ramen: 'Ramen',
  j_satellite: 'Satellite',
  j_selzer: 'Seltzer',
  j_space: 'Space Joker',
  j_stone: 'Stone Joker',
  j_stuntman: 'Stuntman',
  j_yorick: 'Yorick',
};

const JOKER_EN = {
  ...englishNames(JOKER_NAMES, EXTRA_JOKER_NAMES),
  ...EXTRA_JOKER_EN,
};

/** Only the base Joker has printed foil, holo, poly and negative variants. */
const JOKER_EDITION_PATHS: EnglishNames = {
  foil: 'jokers/Joker (Foil).png',
  holographic: 'jokers/Joker (Holographic).png',
  holo: 'jokers/Joker (Holographic).png',
  polychrome: 'jokers/Joker (Polychrome).png',
  negative: 'jokers/Joker (Negative).png',
};

export function jokerArtPath(id: string, edition?: string): string | undefined {
  const name = JOKER_EN[id];
  if (!name) return undefined;
  const ed = edition?.toLowerCase();
  if (id === 'j_joker' && ed && JOKER_EDITION_PATHS[ed]) return JOKER_EDITION_PATHS[ed];
  if (ed === 'negative') return `negative-jokers/${name} (Negative).png`;
  return `jokers/${name}.png`;
}

const EXTRA_CONSUMABLE_EN: EnglishNames = {
  c_black_hole: 'Black Hole',
  c_ceres: 'Ceres',
  c_eris: 'Eris',
  c_moon: 'The Moon',
  c_planet_x: 'Planet X',
  c_strength: 'Strength',
  c_ankh: 'Ankh',
  c_aura: 'Aura',
  c_cryptid: 'Cryptid',
  c_deja_vu: 'Deja Vu',
  c_ectoplasm: 'Ectoplasm',
  c_familiar: 'Familiar',
  c_grim: 'Grim',
  c_hex: 'Hex',
  c_immolate: 'Immolate',
  c_incantation: 'Incantation',
  c_medium: 'Medium',
  c_ouija: 'Ouija',
  c_sigil: 'Sigil',
  c_talisman: 'Talisman',
  c_the_soul: 'The Soul',
  c_trance: 'Trance',
  c_wraith: 'Wraith',
};

const CONSUMABLE_EN = {
  ...englishNames(CONSUMABLE_NAMES),
  ...EXTRA_CONSUMABLE_EN,
};

const PLANET_IDS = new Set([
  'c_earth',
  'c_jupiter',
  'c_mars',
  'c_mercury',
  'c_neptune',
  'c_pluto',
  'c_saturn',
  'c_uranus',
  'c_venus',
  'c_ceres',
  'c_eris',
  'c_planet_x',
]);

const SPECTRAL_IDS = new Set([
  'c_ankh',
  'c_aura',
  'c_black_hole',
  'c_cryptid',
  'c_deja_vu',
  'c_ectoplasm',
  'c_familiar',
  'c_grim',
  'c_hex',
  'c_immolate',
  'c_incantation',
  'c_medium',
  'c_ouija',
  'c_sigil',
  'c_talisman',
  'c_the_soul',
  'c_trance',
  'c_wraith',
]);

export function consumableArtPath(id: string, edition?: string): string | undefined {
  const name = CONSUMABLE_EN[id];
  if (!name) return undefined;
  const category = SPECTRAL_IDS.has(id) ? 'spectral' : PLANET_IDS.has(id) ? 'planet' : 'tarot';
  // The private deck has no Negative Black Hole or The Soul; keep the normal card.
  if (edition?.toLowerCase() === 'negative' && id !== 'c_black_hole' && id !== 'c_the_soul') {
    return `negative-${category}/${name} (Negative).png`;
  }
  return `${category}/${name}.png`;
}

const EXTRA_VOUCHER_EN: EnglishNames = {
  v_hone: 'Hone',
  v_liquidation: 'Liquidation',
  v_palette: 'Palette',
};

const VOUCHER_EN = {
  ...englishNames(VOUCHER_NAMES, EXTRA_VOUCHER_NAMES),
  ...EXTRA_VOUCHER_EN,
};

export function voucherArtPath(id: string): string | undefined {
  const name = VOUCHER_EN[id];
  return name ? `vouchers/${name}.png` : undefined;
}

const PACK_PATHS: EnglishNames = {
  p_arcana_jumbo_1: 'booster-packs/Arcana Jumbo 1.png',
  p_arcana_jumbo_2: 'booster-packs/Arcana Jumbo 2.png',
  p_arcana_mega_1: 'booster-packs/Arcana Mega 1.png',
  p_arcana_mega_2: 'booster-packs/Arcana Mega 2.png',
  p_arcana_normal_1: 'booster-packs/Arcana Normal 1.png',
  p_arcana_normal_2: 'booster-packs/Arcana Normal 2.png',
  p_arcana_normal_3: 'booster-packs/Arcana Normal 3.png',
  p_arcana_normal_4: 'booster-packs/Arcana Normal 4.png',
  p_buffoon_jumbo_1: 'booster-packs/Buffoon Jumbo 1.png',
  p_buffoon_mega_1: 'booster-packs/Buffoon Mega 1.png',
  p_buffoon_normal_1: 'booster-packs/Buffoon Normal 1.png',
  p_buffoon_normal_2: 'booster-packs/Buffoon Normal 2.png',
  p_celestial_jumbo_1: 'booster-packs/Celestial Jumbo 1.png',
  p_celestial_jumbo_2: 'booster-packs/Celestial Jumbo 2.png',
  p_celestial_mega_1: 'booster-packs/Celestial Mega 1.png',
  p_celestial_mega_2: 'booster-packs/Celestial Mega 2.png',
  p_celestial_normal_1: 'booster-packs/Celestial Normal 1.png',
  p_celestial_normal_2: 'booster-packs/Celestial Normal 2.png',
  p_celestial_normal_3: 'booster-packs/Celestial Normal 3.png',
  p_celestial_normal_4: 'booster-packs/Celestial Normal 4.png',
  p_spectral_jumbo_1: 'booster-packs/Spectral Jumbo 1.png',
  p_spectral_mega_1: 'booster-packs/Spectral Mega 1.png',
  p_spectral_normal_1: 'booster-packs/Spectral Normal 1.png',
  p_spectral_normal_2: 'booster-packs/Spectral Normal 2.png',
  p_standard_jumbo_1: 'booster-packs/Standard Jumbo 1.png',
  p_standard_jumbo_2: 'booster-packs/Standard Jumbo 2.png',
  p_standard_mega_1: 'booster-packs/Standard Mega 1.png',
  p_standard_mega_2: 'booster-packs/Standard Mega 2.png',
  p_standard_normal_1: 'booster-packs/Standard Normal 1.png',
  p_standard_normal_2: 'booster-packs/Standard Normal 2.png',
  p_standard_normal_3: 'booster-packs/Standard Normal 3.png',
  p_standard_normal_4: 'booster-packs/Standard Normal 4.png',
};

export function packArtPath(id: string): string | undefined {
  return PACK_PATHS[id];
}

export function shopArtPath(item: { k: string; ed?: string }): string | undefined {
  if (item.k.startsWith('j_')) return jokerArtPath(item.k, item.ed);
  if (item.k.startsWith('c_')) return consumableArtPath(item.k, item.ed);
  if (item.k.startsWith('v_')) return voucherArtPath(item.k);
  if (item.k.startsWith('p_')) return packArtPath(item.k);
  return undefined;
}
