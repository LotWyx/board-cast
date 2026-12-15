import { useSyncExternalStore } from 'react';

function subscribe(onChange: () => void) {
  window.addEventListener('scroll', onChange, { passive: true });
  return () => window.removeEventListener('scroll', onChange);
}

let scrolled = false;

/**
 * true, когда страница прокручена дальше `threshold` пикселей.
 * Гистерезис: обратно в false — только выше threshold / 2, иначе у самой границы
 * (инерционная прокрутка тачпада) шапка дёргается туда-обратно.
 */
export function useScrolled(threshold = 16): boolean {
  return useSyncExternalStore(
    subscribe,
    () => {
      const y = window.scrollY;
      scrolled = scrolled ? y > threshold / 2 : y > threshold;
      return scrolled;
    },
    () => false,
  );
}
