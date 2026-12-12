/** The floating capsule's 16px inset plus its 44px height. */
const NAV = 60;

/** 0 while the home nav is shown, 1 while it has slid away. */
let navCollapse = 0;
const stickyHeads = new Set<() => void>();

export function syncStickyHeads(): void {
  for (const update of stickyHeads) update();
}

export function setNavCollapseProgress(progress: number): void {
  const next = Math.max(0, Math.min(1, progress));
  if (next === navCollapse) return;
  navCollapse = next;
  syncStickyHeads();
}

/**
 * Keeps a table header under the nav while its table scrolls past, and
 * publishes the measured width of the first pinned column as `--rank-w` so the
 * second pinned column can offset itself exactly.
 *
 * The horizontal scroll wrapper would capture `position: sticky`, so the
 * vertical offset is published as the `--stick` custom property instead.
 */
export function attachStickyHead(wrapper: HTMLElement, offsetPx = NAV): () => void {
  const table = wrapper.querySelector('table');
  if (!table) return () => {};

  let raf = 0;
  const update = () => {
    raf = 0;
    const rect = table.getBoundingClientRect();
    const head = table.tHead;
    const headHeight = head ? head.getBoundingClientRect().height : 0;
    const max = Math.max(0, rect.height - headHeight);
    const pinOffset = Math.max(0, offsetPx - NAV * navCollapse);
    const clip = Math.max(0, Math.min(pinOffset - rect.top, rect.height));
    wrapper.style.setProperty('--table-clip', `${clip.toFixed(2)}px`);
    wrapper.style.setProperty('--stick', `${Math.min(clip, max).toFixed(2)}px`);

    const pinned = head?.querySelectorAll('th.sticky-col');
    if (pinned && pinned.length > 0) {
      const first = pinned[0].getBoundingClientRect().width;
      wrapper.style.setProperty('--rank-w', `${first.toFixed(2)}px`);
    }
  };
  const schedule = () => {
    if (!raf) raf = requestAnimationFrame(update);
  };
  const sync = () => {
    if (raf) cancelAnimationFrame(raf);
    update();
  };

  update();
  stickyHeads.add(sync);
  window.addEventListener('scroll', schedule, { passive: true });
  window.addEventListener('resize', schedule);

  const observer = new ResizeObserver(schedule);
  observer.observe(table);

  return () => {
    if (raf) cancelAnimationFrame(raf);
    stickyHeads.delete(sync);
    window.removeEventListener('scroll', schedule);
    window.removeEventListener('resize', schedule);
    observer.disconnect();
  };
}
