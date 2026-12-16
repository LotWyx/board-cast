import { describe, expect, it } from 'vitest';
import { ago, formatSpan, periodStart, toCsv } from './admin';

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
