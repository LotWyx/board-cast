import type { Board } from '../api/types';

/** Плата для «Занять любую свободную»: первая свободная по номеру стенда, иначе null */
export function pickAnyFree(boards: Board[]): Board | null {
  return [...boards].filter((b) => b.status === 'free').sort((a, b) => a.id.localeCompare(b.id, 'ru', { numeric: true }))[0] ?? null;
}
