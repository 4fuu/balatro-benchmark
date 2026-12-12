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
