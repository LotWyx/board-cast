/** 5025 → «01:23:45» */
export function formatDuration(totalSeconds: number): string {
  const s = Math.max(0, Math.floor(totalSeconds));
  const hh = String(Math.floor(s / 3600)).padStart(2, '0');
  const mm = String(Math.floor((s % 3600) / 60)).padStart(2, '0');
  const ss = String(s % 60).padStart(2, '0');
  return `${hh}:${mm}:${ss}`;
}

/** 1572864 → «1,5 МБ» */
export function formatMb(bytes: number): string {
  const mb = bytes / 1024 / 1024;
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
