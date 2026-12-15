import { describe, expect, it } from 'vitest';
import { timerTone } from './session';
import { formatLeft } from './format';

describe('timerTone — по доле оставшегося времени', () => {
  it('сеанс 90 минут: оранжевый с 13,5 минуты, красный с 4,5', () => {
    const total = 90 * 60;
    expect(timerTone(total, total)).toBe('normal');
    expect(timerTone(13.5 * 60 + 1, total)).toBe('normal');
    expect(timerTone(13.5 * 60, total)).toBe('warn');
    expect(timerTone(4.5 * 60 + 1, total)).toBe('warn');
    expect(timerTone(4.5 * 60, total)).toBe('critical');
    expect(timerTone(0, total)).toBe('critical');
  });

  it('сеанс 5 минут: в начале зелёный, оранжевый с 45 секунд, красный с 15', () => {
    expect(timerTone(4 * 60, 300)).toBe('normal');
    expect(timerTone(45, 300)).toBe('warn');
    expect(timerTone(15, 300)).toBe('critical');
  });

  it('без длительности — 90 минут по умолчанию', () => {
    expect(timerTone(10 * 60)).toBe('warn');
  });
});

describe('formatLeft', () => {
  it('минуты вверх, секунды — когда меньше минуты', () => {
    expect(formatLeft(810)).toBe('14 минут');
    expect(formatLeft(61)).toBe('2 минуты');
    expect(formatLeft(60)).toBe('1 минута');
    expect(formatLeft(45)).toBe('45 секунд');
    expect(formatLeft(21)).toBe('21 секунда');
    expect(formatLeft(12)).toBe('12 секунд');
  });
});
