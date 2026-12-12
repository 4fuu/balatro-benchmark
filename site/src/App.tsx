import type { Component } from 'solid-js';
import { createEffect, createMemo, Errored, Loading, Match, Show, Switch } from 'solid-js';
import { Footer } from './components/Footer';
import { TopNav } from './components/TopNav';
import { fetchLeaderboard, fetchManifest, fetchModel, fetchRun, fetchRunIndex, runsLoad } from './lib/data';
import { COPY, t } from './lib/i18n';
import { listParam } from './lib/query';
import { route } from './lib/router';
import { ComparePage } from './pages/ComparePage';
import { DeckPreview } from './pages/DeckPreview';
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

const formatBytes = (n: number): string =>
  n >= 1048576 ? `${(n / 1048576).toFixed(1)} MB` : `${Math.max(1, Math.round(n / 1024))} KB`;

/** Shown while the runs page downloads its records, with real progress. */
const RunsLoading: Component = () => {
  const load = () => runsLoad();
  const percent = () => {
    const state = load();
    if (!state || state.total <= 0) return 0;
    return Math.min(100, Math.round((state.loaded / state.total) * 100));
  };
  const count = () => {
    const state = load();
    if (!state) return '';
    if (state.source === 'bundle') {
      return state.total > 0
        ? `${formatBytes(state.loaded)} / ${formatBytes(state.total)}`
        : formatBytes(state.loaded);
    }
    return `${state.loaded} / ${state.total} ${t(COPY.runs.count)}`;
  };

  return (
    <main class="shell relative z-10 pt-[96px]">
      <h1 class="display text-[28px] text-ink sm:text-[34px]">{t(COPY.runs.title)}</h1>
      <div class="mt-8 max-w-[420px]" role="status" aria-live="polite">
        <div class="flex items-baseline justify-between gap-4 text-[12.5px] text-ink-2">
          <span>{t(COPY.runs.loading)}</span>
          <span class="num text-ink-3">{count()}</span>
        </div>
        <div class="mt-2.5 h-[2px] w-full overflow-hidden bg-[rgba(245,242,235,0.08)]">
          <div
            class="h-[2px] bg-cobalt transition-[width] duration-150"
            style={{ width: `${percent()}%` }}
          />
        </div>
        <p class="mt-3 text-[12px] leading-[1.6] text-ink-3">{t(COPY.runs.loadingHint)}</p>
      </div>
    </main>
  );
};

const Routes: Component = () => {
  const manifest = createMemo(() => fetchManifest());
  const leaderboard = createMemo(() => fetchLeaderboard());
  // lazy: the home page must not download every run record
  const runIndex = createMemo(async () => fetchRunIndex(await manifest()), { lazy: true });

  const current = createMemo(() => route());
  const modelDetail = createMemo(
    () => {
      const r = current();
      return r.name === 'model' ? fetchModel(r.param) : undefined;
    },
    { lazy: true },
  );
  const runDetail = createMemo(
    () => {
      const r = current();
      return r.name === 'run' ? fetchRun(r.param) : undefined;
    },
    { lazy: true },
  );
  const compareKeys = createMemo(() =>
    current().name === 'compare' ? listParam(current().query, 'm').slice(0, 4) : [],
  );

  return (
    <Switch fallback={<NotFound />}>
      <Match when={current().name === 'home'}>
        <Hero />
        <Loading fallback={<div class="shell relative z-10 h-[420px]" />}>
          <Errored fallback={err => <LoadError message={String(err())} />}>
            <Home manifest={manifest()} leaderboard={leaderboard()} />
          </Errored>
        </Loading>
      </Match>

      <Match when={current().name === 'runs'}>
        <Loading fallback={<RunsLoading />}>
          <Errored fallback={err => <LoadError message={String(err())} />}>
            <RunsPage
              runs={runIndex()}
              seeds={manifest().seeds}
              modelNames={new Map(leaderboard().models.map(m => [m.key, m.name] as const))}
            />
          </Errored>
        </Loading>
      </Match>

      <Match when={current().name === 'compare'}>
        <Loading fallback={<div class="shell relative z-10 h-[520px] pt-[96px]" />}>
          <Errored fallback={() => <NotFound />}>
            <ComparePage keys={compareKeys()} leaderboard={leaderboard()} manifest={manifest()} />
          </Errored>
        </Loading>
      </Match>

      <Match when={current().name === 'deck-preview'}>
        <DeckPreview />
      </Match>

      <Match when={current().name === 'model'}>
        <Loading fallback={<div class="shell relative z-10 h-[520px] pt-[96px]" />}>
          <Errored fallback={() => <NotFound />}>
            <Show when={modelDetail()}>
              {model => (
                <ModelPage
                  manifest={manifest()}
                  model={model()}
                  rank={leaderboard().models.findIndex(m => m.key === model().key) + 1}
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

export const App: Component = () => {
  const routeName = createMemo(() => route().name);

  createEffect(
    () => routeName(),
    () => {
      window.scrollTo({ top: 0, behavior: 'instant' as ScrollBehavior });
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
