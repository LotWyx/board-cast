/** Длительность сеанса работы с платой по умолчанию, секунды (1 ч 30 мин); точную отдаёт сервер */
export const SESSION_SECONDS = 90 * 60;

/**
 * Пороги цвета таймера — доля оставшегося времени сеанса, а не минуты: так они работают
 * при любой длительности сеанса (90 минут: 13,5 и 4,5 минуты; 5 минут: 45 и 15 секунд).
 */
export const WARN_SHARE = 0.15;
export const CRITICAL_SHARE = 0.05;

export type TimerTone = 'normal' | 'warn' | 'critical';

export function timerTone(secondsLeft: number, totalSeconds = SESSION_SECONDS): TimerTone {
  const share = secondsLeft / Math.max(1, totalSeconds);
  if (share <= CRITICAL_SHARE) return 'critical';
  if (share <= WARN_SHARE) return 'warn';
  return 'normal';
}

/** Цвет цифр таймера — один для карточки на странице стенда, плашки в шапке и мобильного меню */
export const timerTextColor: Record<TimerTone, string> = {
  normal: 'text-brand-light',
  warn: 'text-[#ffb35c]',
  critical: 'text-[#ff7a6e] animate-pulse',
};

/** Фон плашки сеанса (шапка, мобильное меню): зелёный → оранжевый → красный, как карточка таймера */
export const sessionBackground: Record<TimerTone, string> = {
  normal: 'bg-[radial-gradient(120%_160%_at_0%_0%,#245c33_0%,var(--color-forest)_35%,var(--color-night)_100%)]',
  warn: 'bg-[radial-gradient(120%_160%_at_0%_0%,#7a4a12_0%,#3a2612_35%,var(--color-night)_100%)]',
  critical: 'bg-[radial-gradient(120%_160%_at_0%_0%,#8a1f17_0%,#3d1512_35%,var(--color-night)_100%)]',
};
