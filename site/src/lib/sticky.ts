const NAV = 60;
/** The floating capsule's 16px inset plus its 44px height. */
const NAV_RELEASE = 60;

/** 0 while the home nav is shown, 1 while it has slid away. */
let navCollapse = 0;
const navListeners = new Set<() => void>();

/**
 * Publishes how far the home nav has collapsed so pinned table heads can move
 * up by the same amount. The nav and the head share one progress value, which
 * keeps their gap constant while either one is moving.
 */
export function setNavCollapseProgress(progress: number): void {
  const next = Math.max(0, Math.min(1, progress));
  if (next === navCollapse) return;
  navCollapse = next;
  for (const listener of navListeners) listener();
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
    const pinOffset = Math.max(0, offsetPx - NAV_RELEASE * navCollapse);
    const offset = Math.max(0, Math.min(pinOffset - rect.top, max));
    wrapper.style.setProperty('--stick', `${offset.toFixed(2)}px`);

    const pinned = head?.querySelectorAll('th.sticky-col');
    if (pinned && pinned.length > 0) {
      const first = pinned[0].getBoundingClientRect().width;
      wrapper.style.setProperty('--rank-w', `${first.toFixed(2)}px`);
    }
  };
  const schedule = () => {
    if (!raf) raf = requestAnimationFrame(update);
  };
  // The nav tween calls this on every frame. Update in the same frame so the
  // head and capsule never occupy the same pixels mid-transition.
  const followNav = () => {
    if (raf) cancelAnimationFrame(raf);
    update();
  };

  update();
  navListeners.add(followNav);
  window.addEventListener('scroll', schedule, { passive: true });
  window.addEventListener('resize', schedule);

  const observer = new ResizeObserver(schedule);
  observer.observe(table);

  return () => {
    if (raf) cancelAnimationFrame(raf);
    navListeners.delete(followNav);
    window.removeEventListener('scroll', schedule);
    window.removeEventListener('resize', schedule);
    observer.disconnect();
  };
}
