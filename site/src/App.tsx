import type { Component } from 'solid-js';
import { createEffect, createMemo, Errored, Loading, Match, Show, Switch } from 'solid-js';
import { DitherMeter } from './components/DitherMeter';
import { Footer } from './components/Footer';
import { TopNav } from './components/TopNav';
import { COMPARE_MAX } from './lib/compare';
import {
  activateSite,
  fetchModelCached,
  fetchRun,
  fetchRunIndex,
  loadSiteData,
  runsLoad,
  type SiteData,
} from './lib/data';
import { restoreEntryScroll } from './lib/entry';
import { COPY, t } from './lib/i18n';
import { listParam } from './lib/query';
import { lockBatchInUrl, route } from './lib/router';
import { rankByScore } from './lib/scoring';
import { ComparePage } from './pages/ComparePage';
import { Hero } from './pages/Hero';
import { Home } from './pages/Home';
import { ModelPage } from './pages/ModelPage';
import { RunPage } from './pages/RunPage';
import { RunsPage } from './pages/RunsPage';

const NotFound: Component = () => (
  <main class="shell relative z-10 flex min-h-[60vh] flex-col items-start justify-center pt-[96px]">
    <h1 class="display text-[28px] text-ink">{t(COPY.notFound.title)}</h1>
    <a href="#/" class="link-quiet mt-4 text-[13px]">
      ← {t(COPY.notFound.back)}
    </a>
  </main>
);

const LoadError: Component<{ message: string }> = props => (
  <p class="shell relative z-10 py-16 text-[13px] text-ink-2">{props.message}</p>
);

const formatBytes = (n: number): string => {
  if (n >= 1048576) return `${(n / 1048576).toFixed(1)} MB`;
  if (n >= 1024) return `${Math.round(n / 1024)} KB`;
  return `${n} B`;
};

/** Shown while the runs page downloads its records, with real progress. */
const RunsLoading: Component = () => {
  const load = () => runsLoad();
  const knownTotal = () => {
    const state = load();
    return !!state && state.total > 0;
  };
  const ratio = () => {
    const state = load();
    if (!state || state.total <= 0) return 0;
    return Math.min(1, state.loaded / state.total);
  };
  const percent = () => Math.round(ratio() * 100);
  const count = () => {
    const state = load();
    if (!state) return '';
    if (state.source === 'bundle') {
      const amount =
        state.total > 0
          ? `${formatBytes(state.loaded)} / ${formatBytes(state.total)}`
          : formatBytes(state.loaded);
      return state.total > 0 ? `${amount} · ${percent()}%` : amount;
    }
    const amount = `${state.loaded} / ${state.total} ${t(COPY.runs.count)}`;
    return state.total > 0 ? `${amount} · ${percent()}%` : amount;
  };

  return (
    <main class="shell relative z-10 pt-[96px]">
      <h1 class="display text-[28px] text-ink sm:text-[34px]">{t(COPY.runs.title)}</h1>
      <div class="mt-8 max-w-[420px]" role="status" aria-live="polite">
        <div class="flex items-baseline justify-between gap-4 text-[12.5px] text-ink-2">
          <span>{t(COPY.runs.loading)}</span>
          <span class="num text-ink-3">{count()}</span>
        </div>
        <div class="mt-3 w-full">
          <DitherMeter
            value={ratio()}
            loading
            indeterminate={!knownTotal()}
            label={count() ? `${t(COPY.runs.loading)} · ${count()}` : t(COPY.runs.loading)}
          />
        </div>
        <p class="mt-3 text-[12px] leading-[1.6] text-ink-3">{t(COPY.runs.loadingHint)}</p>
      </div>
    </main>
  );
};

const HomeLoading: Component = () => (
  <main class="shell relative z-10">
    <div class="relative z-20 pt-10">
      <div class="h-[28px] w-[180px] bg-[rgba(245,242,235,0.05)]" />
      <div class="mt-6 h-[32px] w-full max-w-[520px] bg-[rgba(245,242,235,0.03)]" />
      <div class="mt-5 h-[220px] w-full bg-[rgba(245,242,235,0.025)]" />
    </div>
  </main>
);

const PageFallback: Component = () => {
  if (route().name === 'home') return <HomeLoading />;
  if (route().name === 'runs') return <RunsLoading />;
  return <div class="shell relative z-10 h-[520px] pt-[96px]" />;
};

interface SiteRoutesProps {
  site: SiteData;
}

const SiteRoutes: Component<SiteRoutesProps> = props => {
  createEffect(
    () => props.site,
    site => activateSite(site),
  );
  createEffect(
    () => ({ selection: props.site.selection, query: route().query }),
    ({ selection, query }) => {
      if ((query.get('batch')?.trim() || null) === selection.requested) {
        lockBatchInUrl(selection.id);
      }
    },
  );
  const current = createMemo(() => route());
  const manifest = createMemo(() => props.site.bundle.manifest);
  const leaderboard = createMemo(() => props.site.bundle.leaderboard);
  const ranks = createMemo(() => rankByScore(leaderboard().models));

  // lazy: the home page must not download every run record
  const runIndex = createMemo(
    async () => fetchRunIndex(manifest(), props.site.bundle.base),
    { lazy: true },
  );

  const modelDetail = createMemo(
    () => {
      const r = current();
      return r.name === 'model' ? fetchModelCached(r.param, props.site.bundle.base) : undefined;
    },
    { lazy: true },
  );
  const runDetail = createMemo(
    () => {
      const r = current();
      return r.name === 'run' ? fetchRun(r.param, props.site.bundle.base) : undefined;
    },
    { lazy: true },
  );
  const modelKeys = createMemo(() => new Set(leaderboard().models.map(m => m.key)));
  const compareRequested = createMemo(() => {
    if (current().name !== 'compare') return [];
    return [...new Set(listParam(current().query, 'm'))];
  });
  const compareKeys = createMemo(() =>
    compareRequested()
      .filter(key => modelKeys().has(key))
      .slice(0, COMPARE_MAX),
  );
  const compareUnknown = createMemo(() =>
    compareRequested().filter(key => !modelKeys().has(key)),
  );

  return (
    <Switch fallback={<NotFound />}>
      <Match when={current().name === 'home'}>
        <Home
          manifest={manifest()}
          leaderboard={leaderboard()}
          batches={props.site.batches}
          selection={props.site.selection}
        />
      </Match>

      <Match when={current().name === 'runs'}>
        <Loading fallback={<RunsLoading />}>
          <Errored fallback={err => <LoadError message={String(err())} />}>
            <RunsPage
              runs={runIndex()}
              manifest={manifest()}
              modelNames={new Map(leaderboard().models.map(m => [m.key, m.name] as const))}
            />
          </Errored>
        </Loading>
      </Match>

      <Match when={current().name === 'compare'}>
        <Loading fallback={<div class="shell relative z-10 h-[520px] pt-[96px]" />}>
          <Errored fallback={() => <NotFound />}>
            {/* A new bundle gets a fresh compare page so a pending model
                request is never reused across standards. */}
            <Show when={props.site.bundle.base} keyed>
              {_id => (
                <ComparePage
                  keys={compareKeys()}
                  unknownKeys={compareUnknown()}
                  leaderboard={leaderboard()}
                  manifest={manifest()}
                  base={props.site.bundle.base}
                  runIndex={runIndex}
                />
              )}
            </Show>
          </Errored>
        </Loading>
      </Match>

      <Match when={current().name === 'model'}>
        <Loading fallback={<div class="shell relative z-10 h-[520px] pt-[96px]" />}>
          <Errored fallback={() => <NotFound />}>
            <Show when={modelDetail()}>
              {model => (
                <ModelPage
                  manifest={manifest()}
                  model={model()}
                  rank={ranks().get(model().key) ?? 0}
                  runIndex={runIndex}
                />
              )}
            </Show>
          </Errored>
        </Loading>
      </Match>

      <Match when={current().name === 'run'}>
        <Loading fallback={<div class="shell relative z-10 h-[520px] pt-[96px]" />}>
          <Errored fallback={() => <NotFound />}>
            <Show when={runDetail()}>
              {run => (
                <RunPage
                  manifest={manifest()}
                  run={run()}
                  modelName={
                    leaderboard().models.find(m => m.key === run().model_key)?.name ?? run().model_key
                  }
                />
              )}
            </Show>
          </Errored>
        </Loading>
      </Match>
    </Switch>
  );
};

const Routes: Component = () => {
  const requestedBatch = createMemo(() => route().query.get('batch'));
  // A route change within one batch keeps this memo stable, so moving between
  // pages never reloads or repaints the leaderboard.
  const site = createMemo(() => loadSiteData(requestedBatch()));

  return (
    <>
      {/* The hero owns the 3D canvas, so it must outlive the loading, data,
          and error branches; its standard and batch update in place. */}
      <Show when={route().name === 'home'}>
        <Hero />
      </Show>
      <Loading fallback={<PageFallback />}>
        <Errored fallback={err => <LoadError message={String(err())} />}>
          <Show when={site()}>{resolved => <SiteRoutes site={resolved()} />}</Show>
        </Errored>
      </Loading>
    </>
  );
};

export const App: Component = () => {
  // Query changes stay on the same page; a different path is a new view.
  const pageKey = createMemo(() => `${route().name}:${route().param}`);

  createEffect(
    () => pageKey(),
    () => {
      // A reopened entry restores its own offset; a fresh page starts at top.
      if (restoreEntryScroll() === null) {
        window.scrollTo({ top: 0, behavior: 'instant' as ScrollBehavior });
      }
    },
  );

  return (
    <>
      <TopNav />
      <Routes />
      <Footer />
    </>
  );
};
