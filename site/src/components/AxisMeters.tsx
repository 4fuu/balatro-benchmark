import type { Component } from 'solid-js';
import { For } from 'solid-js';
import { AXIS_LABEL, t } from '../lib/i18n';
import { ditherDelay } from '../lib/motion';
import type { GroupKey, Manifest } from '../lib/types';
import { DitherMeter } from './DitherMeter';

export const AxisMeters: Component<{
  axes: Manifest['axes'];
  group: GroupKey;
  scores: Record<string, number>;
}> = props => (
  <div class="mt-3" data-dither-group>
    <For each={Object.entries(props.axes).filter(([, meta]) => meta.group === props.group)}>
      {([key, meta], index) => {
        const value = () => props.scores[key] ?? 0;
        const percent = () => Math.round(value() * 100);
        return (
          <div data-dither-row class="hairline-b py-3.5 last:border-b-0" title={meta.description}>
            <div class="flex items-baseline justify-between gap-3">
              <span class="truncate text-[13px] text-ink">
                {t(AXIS_LABEL[key] ?? { zh: key, en: key })}
              </span>
              <span class="num shrink-0 text-[11px] text-ink-3">{Math.round(meta.weight * 100)}%</span>
            </div>
            <div class="mt-2.5 flex items-center gap-3">
              <DitherMeter delay={ditherDelay(index())} value={value()} label={`${percent()}%`} />
              <span class="num w-[24px] shrink-0 text-right text-[12.5px] text-ink">{percent()}</span>
            </div>
          </div>
        );
      }}
    </For>
  </div>
);
