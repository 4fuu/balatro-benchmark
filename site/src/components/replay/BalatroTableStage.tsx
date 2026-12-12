/**
 * The replay viewport: a Balatro-style left HUD plus a three-tier casino felt
 * playfield, rendered from one reconstructed frame at a time.
 *
 * Every slot degrades on purpose. An unenriched run has no hand / shop / card
 * snapshots, so each tier falls back to something real that is always present
 * (reconstructed joker rack, hand levels, build strip) and the table never
 * renders an empty box.
 */

import type { Component } from 'solid-js';
import { createMemo, For, Show } from 'solid-js';
import { handName, t, toolLabel } from '../../lib/i18n';
import { formatInt } from '../../lib/format';
import { CardRow } from './PlayingCard';
import { blindLabel, blindName, itemName, phaseText, RC } from './replayI18n';
import { parseCardTokens, type ReplayFrame, type ReplayShopItem } from './replayState';

interface Props {
  frame: ReplayFrame;
  prev?: ReplayFrame;
  next?: ReplayFrame;
}

/** Only these exact ids have art in `public/jokers`; everything else stays text. */
const JOKER_ART: Record<string, string> = {
  j_joker: 'joker',
  j_blueprint: 'blueprint',
  j_triboulet: 'triboulet',
  j_perkeo: 'perkeo',
};

const jokerLayerUrl = (sprite: string, layer: 'bg' | 'fg'): string =>
  `${import.meta.env.BASE_URL}jokers/${sprite}-${layer}.png`;

const JokerTile: Component<{
  joker: { key: string; name?: string; edition?: string };
  added: boolean;
}> = props => {
  const sprite = () => JOKER_ART[props.joker.key];

  return (
    <div
      class={[
        'relative flex h-[64px] w-[calc(50%-4px)] min-w-0 items-center gap-2 overflow-hidden rounded-[9px] px-2 py-1.5 transition-colors duration-300 max-[359px]:gap-1.5 max-[359px]:px-1.5 sm:h-[60px] sm:w-[152px] xl:h-[64px]',
        props.added
          ? 'bg-[#17130A] shadow-[inset_0_0_0_1px_rgba(230,194,122,0.55)]'
          : 'bg-[#0E1118] shadow-[inset_0_0_0_1px_rgba(245,242,235,0.08)]',
      ]}
    >
      <Show
        when={sprite()}
        fallback={
          <span class="block h-[5px] w-[5px] shrink-0 rotate-45 bg-gold/70" aria-hidden="true" />
        }
      >
        {id => (
          <span
            class="relative block h-[52px] w-[39px] shrink-0 overflow-hidden rounded-[3px] bg-[#070910] max-[359px]:h-[46px] max-[359px]:w-[34px] sm:h-[48px] sm:w-[36px] xl:h-[52px] xl:w-[39px]"
            aria-hidden="true"
          >
            <img
              src={jokerLayerUrl(id(), 'bg')}
              alt=""
              width="142"
              height="190"
              class="absolute inset-0 h-full w-full object-contain [image-rendering:pixelated]"
            />
            <img
              src={jokerLayerUrl(id(), 'fg')}
              alt=""
              width="142"
              height="190"
              class="absolute inset-0 h-full w-full object-contain [image-rendering:pixelated]"
            />
          </span>
        )}
      </Show>
      <span class="flex min-w-0 flex-1 flex-col gap-1">
        <span class="line-clamp-2 break-words text-[12px] leading-[1.2] text-ink">
          {itemName(props.joker.key, props.joker.name)}
        </span>
        <Show when={props.added}>
          <span class="self-start rounded-full bg-gold/16 px-1.5 py-[2px] text-[9.5px] leading-none text-gold">
            {t(RC.table.added)}
          </span>
        </Show>
      </span>
    </div>
  );
};

const ShopRow: Component<{ title: string; items: ReplayShopItem[] }> = props => (
  <div>
    <div class="text-[10.5px] tracking-[0.08em] text-ink-3">{props.title}</div>
    <Show
      when={props.items.length > 0}
      fallback={<div class="mt-1.5 text-[11.5px] text-ink-3">{t(RC.table.shopEmpty)}</div>}
    >
      <div class="mt-1.5 flex flex-wrap gap-2">
        <For each={props.items}>
          {item => (
            <div class="flex items-center gap-2 rounded-[8px] bg-[#0B0D14] px-2.5 py-1.5 shadow-[inset_0_0_0_1px_rgba(245,242,235,0.08)]">
              <span class="text-[12px] text-ink">{itemName(item.k, item.n)}</span>
              <Show when={typeof item.cost === 'number'}>
                <span class="num rounded-full bg-gold/14 px-1.5 py-[1px] text-[11px] text-gold">
                  ${item.cost}
                </span>
              </Show>
            </div>
          )}
        </For>
      </div>
    </Show>
  </div>
);

const FeedItem: Component<{ frame: ReplayFrame; active?: boolean }> = props => (
  <div
    class={[
      'flex min-w-0 flex-1 flex-col gap-1 rounded-[9px] px-2.5 py-2',
      props.active
        ? 'bg-[#0E1118] shadow-[inset_0_0_0_1px_rgba(78,141,245,0.5)]'
        : 'bg-[#0B0D14]/60 shadow-[inset_0_0_0_1px_rgba(245,242,235,0.05)]',
    ]}
  >
    <span class={['truncate text-[11.5px]', props.active ? 'text-ink' : 'text-ink-3']}>
      {toolLabel(props.frame.name)}
    </span>
    <span class="num truncate text-[10.5px] text-ink-3">
      #{props.frame.seq}
      {props.frame.scoreTotal === null ? '' : ` · ${formatInt(props.frame.scoreTotal)}`}
    </span>
  </div>
);

export const BalatroTableStage: Component<Props> = props => {
  const f = () => props.frame;

  const blind = () => blindName(f().blindKey ?? undefined, f().blindName ?? undefined, f().blindType);
  const cleared = () => {
    const target = f().blindTarget;
    const chips = f().roundChips;
    return target !== null && chips !== null && chips >= target;
  };
  const progress = () => {
    const target = f().blindTarget;
    const chips = f().roundChips;
    if (target === null || target <= 0 || chips === null) return 0;
    return Math.max(0, Math.min(1, chips / target));
  };

  const playedCards = createMemo(() => parseCardTokens(f().played));
  const handCards = () => f().hand ?? [];

  const jokerList = createMemo(() => {
    const enriched = f().enrichedJokers;
    if (enriched && enriched.length > 0) {
      return enriched.map(j => ({ key: j.k, name: j.n, edition: j.ed }));
    }
    return f().jokers.map(key => ({ key, name: undefined as string | undefined, edition: undefined }));
  });

  const isShop = () => f().phase === 'shop' && f().shop !== null;
  const isBlindSelect = () => f().phase === 'blind_select';
  const showPlayed = () => (f().isPlay || f().isDiscard) && playedCards().length > 0;

  const scoreValue = () => (f().scoreTotal === null ? null : f().scoreTotal);

  return (
    <div class="h-[1284px] w-full max-w-full overflow-hidden rounded-[16px] bg-[#0A0C12] shadow-[inset_0_0_0_1px_rgba(245,242,235,0.08)] sm:h-[1130px] lg:h-[610px]">
      <div class="grid h-full min-h-0 min-w-0 grid-rows-[520px_minmax(0,1fr)] gap-0 lg:grid-cols-[252px_minmax(0,1fr)] lg:grid-rows-1">
        {/* ---------------- Left in-game HUD ---------------- */}
        <aside class="replay-scroll flex min-h-0 min-w-0 flex-col gap-3 overflow-y-auto bg-[#080A0F] p-4 lg:border-r lg:border-[rgba(245,242,235,0.08)]">
          <div class="replay-scroll h-[153px] shrink-0 overflow-y-auto rounded-[10px] bg-[#0B0D14] p-3 shadow-[inset_0_0_0_1px_rgba(245,242,235,0.07)]">
            <div class="flex items-center justify-between gap-2">
              <span
                class={[
                  'rounded-full px-2 py-[3px] text-[10.5px] leading-none tracking-[0.04em]',
                  f().blindType === 'boss'
                    ? 'bg-crimson/16 text-crimson'
                    : f().blindType === 'none'
                      ? 'bg-[rgba(245,242,235,0.06)] text-ink-3'
                      : 'bg-[rgba(245,242,235,0.06)] text-ink-2',
                ]}
              >
                {blindLabel(f().blindType)}
              </span>
              <span class="num text-[11px] text-ink-3">#{f().seq}</span>
            </div>
            <div class="display mt-2 text-[17px] leading-tight text-ink">{blind()}</div>
            <Show
              when={f().blindTarget !== null}
              fallback={
                <div class="mt-2 flex items-baseline justify-between gap-2 text-[11px] text-ink-3">
                  <span>{t(RC.hud.roundChips)}</span>
                  <span class="num text-[13px] text-ink-2">{formatInt(f().roundChips ?? 0)}</span>
                </div>
              }
            >
              <div class="mt-2 flex items-baseline justify-between gap-2 text-[11px] text-ink-3">
                <span>{t(RC.hud.target)}</span>
                <span class="num text-[13px] text-ink">{formatInt(f().blindTarget ?? 0)}</span>
              </div>
              <div class="mt-1.5 h-[4px] w-full overflow-hidden rounded-full bg-[rgba(245,242,235,0.08)]">
                <div
                  class={['h-full rounded-full transition-all duration-300', cleared() ? 'bg-gold' : 'bg-cobalt']}
                  style={{ width: `${Math.max(progress() * 100, progress() > 0 ? 3 : 0)}%` }}
                />
              </div>
              <div class="mt-1.5 flex items-baseline justify-between text-[11px] text-ink-3">
                <span>{t(RC.hud.roundChips)}</span>
                <span class={['num', cleared() ? 'text-gold' : 'text-ink-2']}>
                  {formatInt(f().roundChips ?? 0)}
                </span>
              </div>
              <Show when={cleared()}>
                <div class="mt-1.5 text-[11px] tracking-[0.06em] text-gold">{t(RC.hud.cleared)}</div>
              </Show>
            </Show>
          </div>

          {/* Hand + chips x mult */}
          <div
            class={[
              'replay-scroll h-[185px] shrink-0 overflow-y-auto rounded-[10px] p-3 shadow-[inset_0_0_0_1px_rgba(245,242,235,0.07)] transition-colors duration-300',
              f().isBest ? 'bg-[#17130A] shadow-[inset_0_0_0_1px_rgba(230,194,122,0.45)]' : 'bg-[#0B0D14]',
            ]}
          >
            <div class="flex items-baseline justify-between gap-2">
              <span class="text-[11px] tracking-[0.08em] text-ink-3">{t(RC.hud.hand)}</span>
              <Show when={f().handType}>
                <span class="num text-[11px] text-ink-3">Lv {f().handLevel}</span>
              </Show>
            </div>
            <div class="display mt-1 text-[18px] leading-tight text-ink">{handName(f().handType)}</div>

            <Show
              when={f().scoreChips !== null && f().scoreMult !== null}
              fallback={
                <div class="mt-3">
                  <div class="text-[11px] tracking-[0.08em] text-ink-3">{t(RC.hud.total)}</div>
                  <div
                    class={[
                      'num mt-1 text-[26px] leading-none',
                      f().isBest ? 'text-gold' : 'text-ink',
                    ]}
                  >
                    {scoreValue() === null ? '—' : formatInt(scoreValue() as number)}
                  </div>
                </div>
              }
            >
              <div class="mt-3 flex items-center gap-2">
                <div class="flex-1 rounded-[7px] bg-[#1D3E7A] px-2 py-1.5 text-center">
                  <div class="text-[9.5px] tracking-[0.08em] text-[#A9C6FF]">{t(RC.hud.chips)}</div>
                  <div class="num text-[15px] leading-tight text-[#EAF1FF]">{formatInt(f().scoreChips ?? 0)}</div>
                </div>
                <span class="num text-[14px] text-ink-3">×</span>
                <div class="flex-1 rounded-[7px] bg-[#7A1F2B] px-2 py-1.5 text-center">
                  <div class="text-[9.5px] tracking-[0.08em] text-[#FFB3BB]">{t(RC.hud.mult)}</div>
                  <div class="num text-[15px] leading-tight text-[#FFE8EA]">{formatInt(f().scoreMult ?? 0)}</div>
                </div>
              </div>
              <div class="mt-2.5 flex items-baseline justify-between">
                <span class="text-[11px] tracking-[0.08em] text-ink-3">{t(RC.hud.total)}</span>
                <span class={['num text-[20px] leading-none', f().isBest ? 'text-gold' : 'text-ink']}>
                  {scoreValue() === null ? '—' : formatInt(scoreValue() as number)}
                </span>
              </div>
            </Show>

            <Show when={f().isBest}>
              <div class="mt-2.5 rounded-full bg-gold/14 px-2 py-1 text-center text-[11px] leading-none text-gold">
                {t(RC.hud.best)}
              </div>
            </Show>
          </div>

          <div class="replay-scroll h-[121px] shrink-0 overflow-y-auto rounded-[10px] bg-[#0B0D14] p-3 shadow-[inset_0_0_0_1px_rgba(245,242,235,0.07)]">
            <div class="flex items-baseline justify-between">
              <span class="text-[10.5px] tracking-[0.08em] text-ink-3">{t(RC.hud.bankroll)}</span>
              <span class="num text-[19px] leading-none text-gold">${f().dollars}</span>
            </div>
            <div class="mt-2.5 flex items-baseline justify-between">
              <span class="text-[10.5px] tracking-[0.08em] text-ink-3">{t(RC.hud.ante)}</span>
              <span class="num text-[14px] leading-none text-ink">
                {f().ante}
                <span class="text-[11px] text-ink-3"> / 8</span>
              </span>
            </div>
            <div class="mt-2 flex items-baseline justify-between">
              <span class="text-[10.5px] tracking-[0.08em] text-ink-3">{t(RC.hud.round)}</span>
              <span class="num text-[14px] leading-none text-ink">{f().round}</span>
            </div>
            <div class="mt-2 flex items-baseline justify-between gap-2">
              <span class="text-[10.5px] tracking-[0.08em] text-ink-3">{t(RC.hud.phase)}</span>
              <span class="truncate text-[12.5px] leading-tight text-ink-2">{phaseText(f().phase)}</span>
            </div>
          </div>
        </aside>

        {/* ---------------- Felt playfield ---------------- */}
        <div
          class="flex min-h-0 min-w-0 flex-col gap-3 p-4"
          style={{
            background:
              'radial-gradient(120% 90% at 50% 0%, #0F2A22 0%, #0B1D18 46%, #090B10 100%)',
          }}
        >
          {/* Tier 1: joker shelf */}
          <div class="replay-scroll h-[246px] shrink-0 overflow-y-auto rounded-[12px] bg-[#0B0D14]/80 p-3 shadow-[inset_0_0_0_1px_rgba(245,242,235,0.07)] max-[639px]:p-2 sm:h-[168px] sm:p-2 xl:h-[140px] xl:p-3">
            <div class="flex flex-wrap items-center justify-between gap-2">
              <span class="text-[10.5px] tracking-[0.08em] text-ink-3">{t(RC.table.jokers)}</span>
              <div class="flex flex-wrap items-center gap-2">
                <For each={f().justRemovedJokers}>
                  {j => (
                    <span class="rounded-full bg-crimson/14 px-2 py-[3px] text-[10.5px] leading-none text-crimson">
                      − {itemName(j)}
                    </span>
                  )}
                </For>
                <For each={f().vouchers}>
                  {v => (
                    <span class="rounded-full bg-[rgba(245,242,235,0.06)] px-2 py-[3px] text-[10.5px] leading-none text-ink-2">
                      {itemName(v)}
                    </span>
                  )}
                </For>
              </div>
            </div>

            <Show
              when={jokerList().length > 0}
              fallback={<div class="mt-2 text-[12px] text-ink-3">{t(RC.table.noJokers)}</div>}
            >
              <div class="mt-2.5 flex flex-wrap gap-2 max-[639px]:mt-1.5 max-[639px]:gap-1.5 sm:mt-2 sm:gap-1.5 xl:mt-2.5 xl:gap-2">
                <For each={jokerList()}>
                  {j => <JokerTile joker={j} added={f().justAddedJokers.includes(j.key)} />}
                </For>
              </div>
            </Show>

            <Show when={(f().consumables?.length ?? 0) > 0}>
              <div class="mt-3 flex flex-wrap items-center gap-2">
                <span class="text-[10.5px] tracking-[0.08em] text-ink-3">{t(RC.table.consumables)}</span>
                <For each={f().consumables ?? []}>
                  {c => (
                    <span class="rounded-full bg-cobalt/14 px-2 py-[3px] text-[11px] leading-none text-[#A9C6FF]">
                      {itemName(c.k, c.n)}
                    </span>
                  )}
                </For>
              </div>
            </Show>
          </div>

          {/* Tier 2: action stage */}
          <div class="replay-scroll flex min-h-0 flex-1 flex-col overflow-y-auto rounded-[12px] bg-[#080A0F]/55 p-4 shadow-[inset_0_0_0_1px_rgba(245,242,235,0.06)]">
            <div class="my-auto w-full">
              <Show when={!f().ok}>
                <div class="mb-3 self-start rounded-full bg-crimson/16 px-2.5 py-1 text-[11px] leading-none text-crimson">
                  {t(RC.table.invalid)}
                </div>
              </Show>

              <Show when={showPlayed()}>
                <div class="flex flex-col items-center gap-3">
                  <div class="flex items-center gap-2">
                    <span
                      class={[
                        'rounded-full px-2.5 py-1 text-[11px] leading-none tracking-[0.06em]',
                        f().isDiscard
                          ? 'bg-[rgba(245,242,235,0.08)] text-ink-2'
                          : f().isBest
                            ? 'bg-gold/16 text-gold'
                            : 'bg-cobalt/18 text-[#A9C6FF]',
                      ]}
                    >
                      {f().isDiscard ? t(RC.table.discarded) : t(RC.table.played)}
                    </span>
                    <span class="display text-[17px] text-ink">{handName(f().handType)}</span>
                  </div>
                  <CardRow cards={playedCards()} size="lg" raised highlight={f().isBest} />
                  <div class="flex items-baseline gap-3">
                    <span class={['num text-[24px] leading-none', f().isBest ? 'text-gold' : 'text-ink']}>
                      {scoreValue() === null ? '—' : `+${formatInt(scoreValue() as number)}`}
                    </span>
                    <Show when={f().prevHandScore !== null}>
                      <span class="num text-[11.5px] text-ink-3">
                        {t(RC.table.delta)}{' '}
                        {(f().scoreTotal ?? 0) >= (f().prevHandScore ?? 0) ? '+' : '−'}
                        {formatInt(Math.abs((f().scoreTotal ?? 0) - (f().prevHandScore ?? 0)))}
                      </span>
                    </Show>
                  </div>
                </div>
              </Show>

              <Show when={(f().isPlay || f().isDiscard) && !showPlayed()}>
                <div class="flex flex-col items-center gap-2.5">
                  <span
                    class={[
                      'rounded-full px-2.5 py-1 text-[11px] leading-none tracking-[0.06em]',
                      f().isDiscard
                        ? 'bg-[rgba(245,242,235,0.08)] text-ink-2'
                        : f().isBest
                          ? 'bg-gold/16 text-gold'
                          : 'bg-cobalt/18 text-[#A9C6FF]',
                    ]}
                  >
                    {f().isDiscard ? t(RC.table.discarded) : t(RC.table.played)}
                  </span>
                  <div class="display text-[22px] leading-tight text-ink">{handName(f().handType)}</div>
                  <div class={['num text-[34px] leading-none', f().isBest ? 'text-gold' : 'text-ink']}>
                    {scoreValue() === null ? '—' : formatInt(scoreValue() as number)}
                  </div>
                  <div class="text-[11.5px] text-ink-3">
                    {t(RC.table.noCards)} · {blindLabel(f().blindType)} · {t(RC.hud.round)} {f().round}
                  </div>
                </div>
              </Show>

              <Show when={isShop()}>
                <div class="flex flex-col gap-3">
                  <div class="text-[11px] tracking-[0.08em] text-ink-3">{t(RC.table.shopTitle)}</div>
                  <div class="grid gap-3 sm:grid-cols-3">
                    <ShopRow title={t(RC.table.shopCards)} items={f().shop?.cards ?? []} />
                    <ShopRow title={t(RC.table.shopBoosters)} items={f().shop?.boosters ?? []} />
                    <ShopRow title={t(RC.table.shopVouchers)} items={f().shop?.vouchers ?? []} />
                  </div>
                </div>
              </Show>

              <Show when={!showPlayed() && !isShop() && !(f().isPlay || f().isDiscard)}>
                <div class="flex flex-col items-center gap-2.5">
                  <span class="rounded-full bg-[rgba(245,242,235,0.07)] px-2.5 py-1 text-[11px] leading-none tracking-[0.06em] text-ink-2">
                    {toolLabel(f().name)}
                  </span>
                  <div class="display text-[22px] leading-tight text-ink">
                    {isBlindSelect() ? t(RC.table.blindSelect) : f().phase === 'round_eval' ? t(RC.table.roundEval) : blind()}
                  </div>
                  <Show when={f().blindTarget !== null}>
                    <div class="num text-[13px] text-ink-2">
                      {t(RC.hud.target)} {formatInt(f().blindTarget ?? 0)}
                    </div>
                  </Show>
                  <Show when={(f().tags?.length ?? 0) > 0}>
                    <div class="flex flex-wrap items-center justify-center gap-2">
                      <span class="text-[10.5px] tracking-[0.08em] text-ink-3">{t(RC.table.tags)}</span>
                      <For each={f().tags ?? []}>
                        {tag => (
                          <span class="rounded-full bg-[rgba(245,242,235,0.06)] px-2 py-[3px] text-[11px] leading-none text-ink-2">
                            {itemName(tag)}
                          </span>
                        )}
                      </For>
                    </div>
                  </Show>
                  <div class="text-[11.5px] text-ink-3">
                    {blindLabel(f().blindType)} · {t(RC.hud.round)} {f().round} · {phaseText(f().phase)}
                  </div>
                </div>
              </Show>
            </div>
          </div>

          <div class="flex shrink-0 items-stretch gap-2">
            <Show when={props.prev} fallback={<div class="min-w-0 flex-1" />}>
              {p => <FeedItem frame={p()} />}
            </Show>
            <FeedItem frame={f()} active />
            <Show when={props.next} fallback={<div class="min-w-0 flex-1" />}>
              {n => <FeedItem frame={n()} />}
            </Show>
          </div>

          {/* Tier 3: hand tray */}
          <div class="replay-scroll h-[136px] shrink-0 overflow-y-auto rounded-[12px] bg-[#0B0D14]/80 p-3 shadow-[inset_0_0_0_1px_rgba(245,242,235,0.07)] sm:h-[120px]">
            <Show
              when={handCards().length > 0}
              fallback={
                <div>
                  <div class="flex items-baseline justify-between gap-2">
                    <span class="text-[10.5px] tracking-[0.08em] text-ink-3">{t(RC.table.noHandTitle)}</span>
                    <span class="text-[10.5px] text-ink-3">{t(RC.table.noHandNote)}</span>
                  </div>
                  <Show
                    when={f().handLevels.length > 0}
                    fallback={<div class="mt-2 text-[12px] text-ink-3">{t(RC.build.allBase)}</div>}
                  >
                    <div class="mt-1.5 flex flex-wrap gap-1.5">
                      <For each={f().handLevels}>
                        {([name, level]) => (
                          <span
                            class={[
                              'rounded-full px-2 py-[2px] text-[11px] leading-none',
                              f().leveledUpHands.some(([n]) => n === name)
                                ? 'bg-gold/16 text-gold'
                                : 'bg-[rgba(245,242,235,0.06)] text-ink-2',
                            ]}
                          >
                            {handName(name)} <span class="num">Lv {level}</span>
                          </span>
                        )}
                      </For>
                    </div>
                  </Show>
                </div>
              }
            >
              <div class="text-[10.5px] tracking-[0.08em] text-ink-3">{t(RC.table.handTray)}</div>
              <div class="mt-2.5 flex justify-center">
                <CardRow cards={handCards()} size="md" />
              </div>
            </Show>
          </div>
        </div>
      </div>
    </div>
  );
};
