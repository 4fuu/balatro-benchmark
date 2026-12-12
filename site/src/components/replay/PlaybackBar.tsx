/**
 * Playback bar docked under the replay table: transport, speed, scrubber with
 * best-hand / boss-blind pins, and quick jump pills.
 */

import type { Component } from 'solid-js';
import { For, Show } from 'solid-js';
import { RC, t } from './replayI18n';
import type { ReplayModel } from './replayState';

interface Props {
  model: ReplayModel;
  index: number;
  playing: boolean;
  speed: number;
  onSeek: (index: number) => void;
  onTogglePlay: () => void;
  onSpeed: (speed: number) => void;
  onStep: (delta: number) => void;
  onRoundStep: (delta: number) => void;
}

const SPEEDS = [0.5, 1, 2, 4];

export const PlaybackBar: Component<Props> = props => {
  const last = () => Math.max(0, props.model.frames.length - 1);
  // The run is remounted per route, but a stale index (carried by a reused
  // page) must never point past the end of this run's timeline.
  const current = () => Math.max(0, Math.min(last(), props.index));
  const pct = (i: number) => (last() === 0 ? 0 : (i / last()) * 100);

  const pins = () =>
    props.model.milestones
      .filter(m => m.kind === 'boss' || m.kind === 'best')
      .map(m => ({ index: m.frameIndex, kind: m.kind }));

  const jump = (target: 'start' | 'best' | 'boss' | 'final') => {
    if (target === 'start') props.onSeek(0);
    else if (target === 'final') props.onSeek(last());
    else if (target === 'best') {
      if (props.model.bestHandFrameIndex >= 0) props.onSeek(props.model.bestHandFrameIndex);
    } else {
      const next = props.model.bossStarts.find(i => i > current()) ?? props.model.bossStarts[0];
      if (next !== undefined) props.onSeek(next);
    }
  };

  return (
    <div class="w-full rounded-b-[16px] border-t border-[rgba(245,242,235,0.08)] bg-[#080A0F] px-4 py-3">
      <div class="flex flex-wrap items-center gap-3">
        <div class="flex items-center gap-1.5">
          <button type="button" class="pill" onClick={() => props.onStep(-1)} aria-label={t(RC.playback.prev)}>
            ◀
          </button>
          <button
            type="button"
            class="pill w-[92px] justify-center"
            data-active={props.playing ? 'true' : 'false'}
            onClick={() => props.onTogglePlay()}
          >
            {props.playing ? `❚❚ ${t(RC.playback.pause)}` : `▶ ${t(RC.playback.play)}`}
          </button>
          <button type="button" class="pill" onClick={() => props.onStep(1)} aria-label={t(RC.playback.next)}>
            ▶
          </button>
        </div>

        <div class="flex items-center gap-1.5">
          <button type="button" class="pill" onClick={() => props.onRoundStep(-1)}>
            {t(RC.playback.prevRound)}
          </button>
          <button type="button" class="pill" onClick={() => props.onRoundStep(1)}>
            {t(RC.playback.nextRound)}
          </button>
        </div>

        <div class="seg" role="group" aria-label={t(RC.playback.speed)}>
          <For each={SPEEDS}>
            {s => (
              <button
                type="button"
                data-active={props.speed === s ? 'true' : 'false'}
                onClick={() => props.onSpeed(s)}
              >
                {s}×
              </button>
            )}
          </For>
        </div>
      </div>

      <div class="mt-2 flex justify-end">
        <div class="num whitespace-nowrap text-[12px] text-ink-3">
          seq #{props.model.frames[current()]?.seq ?? 0} · {t(RC.playback.step)} {current() + 1} /{' '}
          {props.model.frames.length}
        </div>
      </div>

      <div class="relative mt-1 pt-3">
        <div class="relative h-[18px]">
          <div class="absolute inset-x-0 top-[8px] h-[2px] bg-[rgba(245,242,235,0.1)]" />
          <div
            class="absolute top-[8px] left-0 h-[2px] bg-cobalt"
            style={{ width: `${pct(current())}%` }}
          />
          <For each={pins()}>
            {pin => (
              <span
                class={[
                  'absolute top-[3px] h-[12px] w-[12px] -translate-x-1/2 rounded-full',
                  pin.kind === 'best' ? 'bg-gold shadow-[0_0_10px_rgba(230,194,122,0.7)]' : 'bg-crimson/80',
                ]}
                style={{ left: `${pct(pin.index)}%` }}
                title={pin.kind === 'best' ? t(RC.playback.best) : t(RC.playback.boss)}
              />
            )}
          </For>
          <input
            type="range"
            min="0"
            max={last()}
            step="1"
            value={current()}
            aria-label={t(RC.playback.step)}
            class="absolute inset-0 h-full w-full cursor-pointer appearance-none bg-transparent opacity-0"
            onInput={e => props.onSeek(Number(e.currentTarget.value))}
          />
        </div>
      </div>

      <div class="mt-2 flex flex-wrap items-center gap-2">
        <Show when={props.model.bestHandFrameIndex >= 0}>
          <button type="button" class="pill text-gold" onClick={() => jump('best')}>
            {t(RC.playback.best)}
          </button>
        </Show>
        <button type="button" class="pill" onClick={() => jump('start')}>
          {t(RC.playback.start)}
        </button>
        <Show when={props.model.bossStarts.length > 0}>
          <button type="button" class="pill" onClick={() => jump('boss')}>
            {t(RC.playback.boss)}
          </button>
        </Show>
        <button type="button" class="pill" onClick={() => jump('final')}>
          {t(RC.playback.final)}
        </button>
        <span class="ml-auto hidden text-[11px] text-ink-3 sm:inline">{t(RC.playback.hint)}</span>
      </div>
    </div>
  );
};
