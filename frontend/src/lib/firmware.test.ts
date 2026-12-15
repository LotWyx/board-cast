import { describe, expect, it } from 'vitest';
import { validateFirmware } from './firmware';

const MB = 1024 * 1024;

describe('validateFirmware', () => {
  it('принимает .sof до 50 МБ, регистр расширения не важен', () => {
    expect(validateFirmware({ name: 'lab1_top.sof', size: 3 * MB })).toBeNull();
    expect(validateFirmware({ name: 'LAB1.SOF', size: 50 * MB })).toBeNull();
  });

  it('отклоняет другой формат', () => {
    expect(validateFirmware({ name: 'lab1.pof', size: MB })).toBe('.pof не подходит — нужен .sof');
    expect(validateFirmware({ name: 'firmware', size: MB })).toBe('Файл не подходит — нужен .sof');
  });

  it('отклоняет пустой и слишком большой файл', () => {
    expect(validateFirmware({ name: 'a.sof', size: 0 })).toBe('Файл пустой');
    expect(validateFirmware({ name: 'a.sof', size: 50 * MB + 1 })).toBe('Файл больше 50 МБ');
  });
});
