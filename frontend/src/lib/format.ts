/** 5025 → «01:23:45» */
export function formatDuration(totalSeconds: number): string {
  const s = Math.max(0, Math.floor(totalSeconds));
  const hh = String(Math.floor(s / 3600)).padStart(2, '0');
  const mm = String(Math.floor((s % 3600) / 60)).padStart(2, '0');
  const ss = String(s % 60).padStart(2, '0');
  return `${hh}:${mm}:${ss}`;
}

export function plural(n: number, one: string, few: string, many: string): string {
  const d = n % 10;
  const dd = n % 100;
  if (d === 1 && dd !== 11) return one;
  if (d >= 2 && d <= 4 && (dd < 12 || dd > 14)) return few;
  return many;
}

/** Сколько осталось, словами: 810 → «14 минут», 45 → «45 секунд» (минуты — с округлением вверх) */
export function formatLeft(seconds: number): string {
  const s = Math.max(0, Math.round(seconds));
  if (s >= 60) {
    const m = Math.ceil(s / 60);
    return `${m} ${plural(m, 'минута', 'минуты', 'минут')}`;
  }
  return `${s} ${plural(s, 'секунда', 'секунды', 'секунд')}`;
}

/** 1572864 → «1,5 МБ»; меньше 0,1 МБ — в КБ: 8 байт → «1 КБ», 20480 → «20 КБ» */
export function formatMb(bytes: number): string {
  const mb = bytes / 1024 / 1024;
  if (mb < 0.1) return `${Math.max(1, Math.round(bytes / 1024))} КБ`;
  return `${mb.toLocaleString('ru-RU', { maximumFractionDigits: 1 })} МБ`;
}

/** ISO-время → «15 дек, 14:30» (год — только если не текущий) */
export function formatDateTime(iso: string, now = new Date()): string {
  const d = new Date(iso);
  return d.toLocaleString('ru-RU', {
    day: 'numeric',
    month: 'short',
    ...(d.getFullYear() !== now.getFullYear() && { year: 'numeric' }),
    hour: '2-digit',
    minute: '2-digit',
  });
}
