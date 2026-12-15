import { describe, expect, it } from 'vitest';
import { toEmail } from './email';

describe('почта ТПУ', () => {
  it('логин показывается почтой', () => {
    expect(toEmail('ivanov')).toBe('ivanov@tpu.ru');
    expect(toEmail('ivanov@tpu.ru')).toBe('ivanov@tpu.ru');
  });
});
