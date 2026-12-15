/** Длительность сеанса работы с платой, секунды (1 ч 30 мин) */
export const SESSION_SECONDS = 90 * 60;

/** Пороги предупреждений, секунды */
export const WARN_AT = 10 * 60;
export const CRITICAL_AT = 2 * 60;

export type TimerTone = 'normal' | 'warn' | 'critical';

export function timerTone(secondsLeft: number): TimerTone {
  if (secondsLeft <= CRITICAL_AT) return 'critical';
  if (secondsLeft <= WARN_AT) return 'warn';
  return 'normal';
}
