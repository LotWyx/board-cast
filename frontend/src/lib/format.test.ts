import { describe, expect, it } from 'vitest';
import { formatDuration, formatMb } from './format';

describe('formatDuration', () => {
  it('форматирует часы, минуты и секунды с ведущими нулями', () => {
    expect(formatDuration(90 * 60)).toBe('01:30:00');
    expect(formatDuration(2535)).toBe('00:42:15');
    expect(formatDuration(5)).toBe('00:00:05');
  });

  it('не уходит в минус и отбрасывает доли секунды', () => {
    expect(formatDuration(-10)).toBe('00:00:00');
    expect(formatDuration(59.9)).toBe('00:00:59');
  });
});

describe('formatMb', () => {
  it('показывает мегабайты с одним знаком после запятой', () => {
    expect(formatMb(1.5 * 1024 * 1024)).toBe('1,5 МБ');
    expect(formatMb(8)).toBe('1 КБ');
    expect(formatMb(20 * 1024)).toBe('20 КБ');
    expect(formatMb(50 * 1024 * 1024)).toBe('50 МБ');
  });
});
