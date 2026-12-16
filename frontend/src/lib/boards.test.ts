import { describe, expect, it } from 'vitest';
import { pickAnyFree } from './boards';
import type { Board } from '../api/types';

const b = (id: string, status: Board['status']): Board => ({ id, name: `Стенд ${id}`, chip: 'X', family: null, status });

describe('pickAnyFree', () => {
  it('берёт свободную плату с наименьшим номером', () => {
    expect(pickAnyFree([b('07', 'free'), b('02', 'busy'), b('03', 'free'), b('10', 'free')])?.id).toBe('03');
  });

  it('сравнивает номера как числа', () => {
    expect(pickAnyFree([b('10', 'free'), b('9', 'free')])?.id).toBe('9');
  });

  it('возвращает null, если свободных нет', () => {
    expect(pickAnyFree([b('01', 'busy'), b('02', 'offline')])).toBeNull();
    expect(pickAnyFree([])).toBeNull();
  });
});
