import type { Component } from 'solid-js';
import { createSignal, onSettled } from 'solid-js';
import { resolvedStandard } from '../lib/data';
import { COPY, t } from '../lib/i18n';
import { scoringHref, scoringLabel } from '../lib/router';

const REPO_URL = 'https://github.com/4fuu/balatro-benchmark';
const NOTICE_URL = 'https://github.com/4fuu/balatro-benchmark/blob/main/NOTICE.md';

export const Footer: Component = () => {
  const [year, setYear] = createSignal('');

  onSettled(() => {
    setYear(String(new Date().getFullYear()));
  });

  return (
    <footer class="hairline-t relative z-10 mt-24 bg-void">
      <div class="shell flex flex-col gap-5 py-8 text-[12.5px] text-ink-3">
        <p class="max-w-[760px] leading-[1.7] text-ink-3">{t(COPY.footer.disclaimer)}</p>
        <div class="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <span class="text-ink-2">{t(COPY.footer.tagline)}</span>
          <nav class="flex flex-wrap items-center gap-3 sm:gap-6">
            <a href={REPO_URL} target="_blank" rel="noreferrer" class="link-quiet">
              {t(COPY.nav.github)}
            </a>
            <a
              href={scoringHref(resolvedStandard())}
              target="_blank"
              rel="noreferrer"
              class="link-quiet"
            >
              {scoringLabel(resolvedStandard())}
            </a>
            <a href={NOTICE_URL} target="_blank" rel="noreferrer" class="link-quiet">
              NOTICE.md
            </a>
            <span class="num">{year()}</span>
          </nav>
        </div>
      </div>
    </footer>
  );
};
