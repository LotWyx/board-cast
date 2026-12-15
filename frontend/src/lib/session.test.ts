import { describe, expect, it } from 'vitest';
import { timerTone } from './session';

describe('timerTone', () => {
  it('меняет цвет на 10 и 2 минутах', () => {
    expect(timerTone(90 * 60)).toBe('normal');
    expect(timerTone(10 * 60 + 1)).toBe('normal');
    expect(timerTone(10 * 60)).toBe('warn');
    expect(timerTone(2 * 60 + 1)).toBe('warn');
    expect(timerTone(2 * 60)).toBe('critical');
    expect(timerTone(0)).toBe('critical');
  });
});
