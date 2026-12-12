import type { JSX } from '@solidjs/web';
import { createSignal, Show, type Component } from 'solid-js';

const images = import.meta.glob<string>('/replay-assets/**/*.png', {
  eager: true,
  import: 'default',
  query: '?url&no-inline',
});

interface Props {
  path?: string;
  class: string;
  fallback?: JSX.Element;
}

export const ReplayArt: Component<Props> = props => {
  const [failed, setFailed] = createSignal<string>();
  const src = () => props.path && images[`/replay-assets/${props.path}`];

  return (
    <Show when={src() && src() !== failed()} fallback={props.fallback}>
      <img src={src()} alt="" class={props.class} onError={() => setFailed(src())} />
    </Show>
  );
};
