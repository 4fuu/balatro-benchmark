/**
 * Keep the homepage's native scrolling untouched: the wheel, keyboard, touch
 * and scrollbar all stay native. Only the root scrollbar is hidden, with its
 * measured gutter kept so the layout does not shift when the page mounts.
 */
export function attachHomeScroll(): () => void {
  const root = document.documentElement;
  const gutter = Math.max(0, window.innerWidth - root.clientWidth);
  root.style.setProperty('--home-scrollbar-gutter', `${gutter}px`);
  root.classList.add('home-scroll-hidden');

  return () => {
    root.classList.remove('home-scroll-hidden');
    root.style.removeProperty('--home-scrollbar-gutter');
  };
}
