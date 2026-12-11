import type { Component } from 'solid-js';
import { createEffect, createMemo, Errored, Loading, Match, onSettled, Show, Switch } from 'solid-js';
import { BalatroStage3D } from './components/BalatroStage3D';
import { Footer } from './components/Footer';
import { TopNav } from './components/TopNav';
import { fetchLeaderboard, fetchManifest, fetchModel, fetchRun, fetchRunIndex } from './lib/data';
import { route } from './lib/router';
import { Home } from './pages/Home';
import { Hero } from './pages/Hero';
import { ModelPage } from './pages/ModelPage';
import { RunPage } from './pages/RunPage';
import { RunsPage } from './pages/RunsPage';

const NotFound: Component = () => (
  <main class="shell relative z-10 flex min-h-[60vh] flex-col items-start justify-center pt-[96px]">
    <h1 class="display text-[28px] text-ink">没有这一页</h1>
    <a href="#/" class="link-quiet mt-4 text-[13px]">
      ← 返回总榜
    </a>
  </main>
);

const LoadError: Component<{ message: string }> = props => (
  <p class="shell relative z-10 py-16 text-[13px] text-ink-2">{props.message}</p>
);

const Scrim: Component = () => {
  let el: HTMLDivElement | undefined;

  onSettled(() => {
    const update = () => {
      if (!el) return;
      const vh = window.innerHeight || 1;
      const t = Math.max(0, Math.min(1, window.scrollY / (vh * 0.62)));
      el.style.opacity = String(t);
    };
    update();
    window.addEventListener('scroll', update, { passive: true });
    return () => window.removeEventListener('scroll', update);
  });

  return (
    <div
      ref={el => (el = el)}
      aria-hidden="true"
      class="pointer-events-none fixed inset-0 z-0 opacity-0"
      style={{ 'background-color': 'var(--scrim)' }}
    />
  );
};

const Routes: Component = () => {
  const manifest = createMemo(() => fetchManifest());
  const leaderboard = createMemo(() => fetchLeaderboard());
  const models = createMemo(async () => {
    const lb = await leaderboard();
    return Promise.all(lb.models.map(m => fetchModel(m.key)));
  });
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

  return (
    <Switch fallback={<NotFound />}>
      <Match when={current().name === 'home'}>
        <Hero />
        <Loading fallback={<div class="shell relative z-10 h-[420px]" />}>
          <Errored fallback={err => <LoadError message={String(err())} />}>
            <Home manifest={manifest()} leaderboard={leaderboard()} models={models()} />
          </Errored>
        </Loading>
      </Match>

      <Match when={current().name === 'runs'}>
        <Loading fallback={<div class="shell relative z-10 h-[520px] pt-[96px]" />}>
          <Errored fallback={err => <LoadError message={String(err())} />}>
            <RunsPage
              runs={runIndex()}
              modelNames={new Map(leaderboard().models.map(m => [m.key, m.name] as const))}
            />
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
                  modelName={leaderboard().models.find(m => m.key === run().model_key)?.name ?? run().model_key}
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
    name => {
      document.title =
        name === 'home' ? 'Balatro Bench · 小丑牌大模型评测' : 'Balatro Bench · 对局';
      window.scrollTo({ top: 0, behavior: 'instant' as ScrollBehavior });
    },
  );

  return (
    <>
      <Show when={routeName() === 'home'}>
        <BalatroStage3D />
      </Show>
      <Scrim />
      <TopNav />
      <Routes />
      <Footer />
    </>
  );
};
