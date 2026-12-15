import { useSyncExternalStore } from 'react';

/*
 * Общие «часы» приложения: один setInterval на всех подписчиков,
 * поэтому таймер в навбаре, в меню и на карточке стенда тикают синхронно.
 */
let now = Date.now();
const listeners = new Set<() => void>();
let timer: number | undefined;

function subscribe(listener: () => void) {
  listeners.add(listener);
  if (listeners.size === 1) {
    now = Date.now();
    timer = window.setInterval(() => {
      now = Date.now();
      listeners.forEach((l) => l());
    }, 1000);
  }
  return () => {
    listeners.delete(listener);
    if (listeners.size === 0) window.clearInterval(timer);
  };
}

const getNow = () => now;

/** Сверить часы немедленно (например, сразу после старта сеанса), не дожидаясь тика */
export function syncClock() {
  now = Date.now();
  listeners.forEach((l) => l());
}

/** Секунды до `endsAt` (timestamp, мс), обновляются раз в секунду. null — таймер не запущен. */
export function useCountdown(endsAt: number | null): number {
  const current = useSyncExternalStore(subscribe, getNow);
  // ceil: пока не прошла полная секунда, показываем её целиком (старт — ровно 01:30:00)
  return endsAt === null ? 0 : Math.max(0, Math.ceil((endsAt - current) / 1000 - 0.05));
}
