import { describe, expect, it } from 'vitest';
import type { AdminBoard } from '../api';
import { ago, boardState, formatSpan, periodStart, toCsv } from './admin';

const board = (patch: Partial<AdminBoard> = {}): AdminBoard => ({
  id: 1,
  uiId: '01',
  code: 'board-1',
  configured: true,
  enabled: true,
  agentUrl: 'http://a',
  chip: 'X',
  family: null,
  available: true,
  failedChecks: 0,
  lastCheckedAt: null,
  session: null,
  flash: null,
  ...patch,
});

describe('boardState', () => {
  it('отключение и конфигурация важнее связи, занятость — только у доступной платы', () => {
    const session = {
      id: 1,
      user: { id: 1, login: 's', fullName: '' },
      startedAt: '',
      lastActivityAt: '',
      endsAt: '',
      expiresAt: '',
    };
    expect(boardState(board())).toBe('free');
    expect(boardState(board({ session }))).toBe('busy');
    expect(boardState(board({ available: false }))).toBe('offline');
    expect(boardState(board({ configured: false, available: false }))).toBe('unconfigured');
    expect(boardState(board({ enabled: false, configured: false }))).toBe('disabled');
  });
});

describe('форматирование', () => {
  it('formatSpan', () => {
    expect(formatSpan(30)).toBe('< 1 мин');
    expect(formatSpan(45 * 60)).toBe('45 мин');
    expect(formatSpan(3600)).toBe('1 ч');
    expect(formatSpan(2 * 3600 + 5 * 60 + 59)).toBe('2 ч 5 мин');
  });

  it('ago', () => {
    const now = Date.parse('2026-12-15T12:00:00Z');
    expect(ago('2026-12-15T11:59:48Z', now)).toBe('12 с назад');
    expect(ago('2026-12-15T11:30:00Z', now)).toBe('30 мин назад');
    expect(ago('2026-12-15T09:00:00Z', now)).toBe('3 ч назад');
  });

  it('periodStart считает от местной полуночи', () => {
    const now = new Date(2026, 11, 15, 14, 30);
    expect(new Date(periodStart('today', now)!).getHours()).toBe(0);
    expect(new Date(periodStart('week', now)!).getDate()).toBe(9);
    expect(periodStart('all', now)).toBeUndefined();
  });

  it('CSV для Excel: BOM, «;», кавычки', () => {
    expect(
      toCsv(
        ['a', 'b'],
        [
          ['x;y', 'say "hi"'],
          [null, 3],
        ],
      ),
    ).toBe('﻿a;b\r\n"x;y";"say ""hi"""\r\n;3\r\n');
  });
});
