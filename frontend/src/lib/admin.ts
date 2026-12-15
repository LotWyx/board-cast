import type { AdminBoard, EndReason, Role } from '../api';

export const ROLE_LABEL: Record<Role, string> = { student: 'Студент', admin: 'Администратор' };

export const END_REASON_LABEL: Record<EndReason, string> = {
  released: 'Отключился сам',
  switched: 'Перешёл на другую плату',
  expired: 'Истекли 90 минут',
  idle: 'Неактивность',
  board_offline: 'Стенд потерял связь',
  board_disabled: 'Плату отключил администратор',
  board_deleted: 'Плату удалил администратор',
  admin: 'Освободил администратор',
};

export type BoardState = 'disabled' | 'unconfigured' | 'offline' | 'busy' | 'free';

/** Отключение администратором важнее всего: такую плату студенты не видят */
export function boardState(b: AdminBoard): BoardState {
  if (!b.enabled) return 'disabled';
  if (!b.configured) return 'unconfigured';
  if (!b.available) return 'offline';
  return b.session ? 'busy' : 'free';
}

export const BOARD_STATE_LABEL: Record<BoardState, string> = {
  disabled: 'Отключена',
  unconfigured: 'Нет в hosts.json',
  offline: 'Нет связи',
  busy: 'Занята',
  free: 'Свободна',
};

export const LOGIN_EVENT_LABEL = { login: 'Вход', failed: 'Неудачная попытка', logout: 'Выход' } as const;

export type Period = 'today' | 'week' | 'month' | 'all';

/** Начало периода в местном времени (сегодня — с полуночи) */
export function periodStart(period: Period, now = new Date()): string | undefined {
  if (period === 'all') return undefined;
  const d = new Date(now);
  d.setHours(0, 0, 0, 0);
  if (period === 'week') d.setDate(d.getDate() - 6);
  if (period === 'month') d.setDate(d.getDate() - 29);
  return d.toISOString();
}

/** 4500 → «1 ч 15 мин», 50 → «< 1 мин» */
export function formatSpan(totalSeconds: number): string {
  const minutes = Math.floor(Math.max(0, totalSeconds) / 60);
  if (minutes === 0) return '< 1 мин';
  const h = Math.floor(minutes / 60);
  const m = minutes % 60;
  return h ? `${h} ч${m ? ` ${m} мин` : ''}` : `${m} мин`;
}

/** Сколько прошло с момента iso: «12 с назад», «5 мин назад», «2 ч назад» */
export function ago(iso: string, now = Date.now()): string {
  const s = Math.max(0, Math.round((now - Date.parse(iso)) / 1000));
  if (s < 60) return `${s} с назад`;
  if (s < 3600) return `${Math.floor(s / 60)} мин назад`;
  if (s < 86_400) return `${Math.floor(s / 3600)} ч назад`;
  return `${Math.floor(s / 86_400)} дн назад`;
}

/** «14:05» сегодня, иначе «12 дек, 14:05» */
export function clock(iso: string, now = new Date()): string {
  const d = new Date(iso);
  const sameDay = d.toDateString() === now.toDateString();
  return d.toLocaleString('ru-RU', {
    ...(sameDay ? {} : { day: 'numeric', month: 'short' }),
    ...(d.getFullYear() !== now.getFullYear() && { year: 'numeric' }),
    hour: '2-digit',
    minute: '2-digit',
  });
}

function csvCell(value: unknown): string {
  const text = value === null || value === undefined ? '' : String(value);
  return /[";\n\r]/.test(text) ? `"${text.replace(/"/g, '""')}"` : text;
}

/** CSV для Excel: «;» и BOM, чтобы кириллица открылась без мастера импорта */
export function toCsv(header: string[], rows: unknown[][]): string {
  return '﻿' + [header, ...rows].map((r) => r.map(csvCell).join(';')).join('\r\n') + '\r\n';
}

export function downloadCsv(filename: string, header: string[], rows: unknown[][]) {
  const url = URL.createObjectURL(new Blob([toCsv(header, rows)], { type: 'text/csv;charset=utf-8' }));
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  a.click();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}
