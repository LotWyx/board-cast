import { describe, expect, it } from 'vitest';
import { firstError } from './log';
import type { LogLine } from '../api/types';

const info = (text: string): LogLine => ({ text, tone: 'muted' });
const err = (text: string): LogLine => ({ text, tone: 'error' });

describe('firstError', () => {
  it('находит первую ошибку и убирает префикс с кодом', () => {
    const lines = [info('Info: Running'), err('Error (209053): Unexpected JTAG ID code for device 1'), err('Error (209012): Operation failed')];
    expect(firstError(lines)).toEqual({ index: 1, code: '209053', message: 'Unexpected JTAG ID code for device 1' });
  });

  it('понимает ошибку без кода', () => {
    expect(firstError([err('Error: Programmer was unsuccessful')])).toEqual({ index: 0, code: undefined, message: 'Programmer was unsuccessful' });
  });

  it('оставляет текст как есть, если формат другой', () => {
    expect(firstError([err('USB-Blaster not found')])).toEqual({ index: 0, message: 'USB-Blaster not found' });
  });

  it('null, если ошибок нет', () => {
    expect(firstError([info('Info: ok')])).toBeNull();
  });
});
