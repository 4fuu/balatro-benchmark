const NAV = 60;

/**
 * Keeps a table header pinned under the nav while its table scrolls past, and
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
    const offset = Math.max(0, Math.min(offsetPx - rect.top, max));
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

  update();
  window.addEventListener('scroll', schedule, { passive: true });
  window.addEventListener('resize', schedule);

  const observer = new ResizeObserver(schedule);
  observer.observe(table);

  return () => {
    if (raf) cancelAnimationFrame(raf);
    window.removeEventListener('scroll', schedule);
    window.removeEventListener('resize', schedule);
    observer.disconnect();
  };
}
