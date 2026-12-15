import { describe, expect, it } from 'vitest';
import { flashReducer, initialFlashState, type FlashState } from './flashReducer';
import type { FirmwareRef } from '../api/types';

const fw: FirmwareRef = { id: '1', name: 'lab1_top.sof', sizeBytes: 1024, uploadedAt: 0 };
const line = { text: 'Info: ...', tone: 'muted' as const };

function ready(): FlashState {
  return flashReducer(initialFlashState, { type: 'select', firmware: fw });
}

describe('flashReducer', () => {
  it('без файла прошивка не стартует', () => {
    expect(flashReducer(initialFlashState, { type: 'start' })).toBe(initialFlashState);
  });

  it('проходит путь: выбор → прошивка → строки → успех', () => {
    let s = ready();
    expect(s.status).toBe('ready');
    s = flashReducer(s, { type: 'start' });
    expect(s.status).toBe('flashing');
    s = flashReducer(s, { type: 'line', line, progress: 40 });
    s = flashReducer(s, { type: 'line', line, progress: 70 });
    expect(s.lines).toHaveLength(2);
    expect(s.progress).toBe(70);
    s = flashReducer(s, { type: 'done', result: 'success' });
    expect(s).toMatchObject({ status: 'success', progress: 100 });
  });

  it('при ошибке сохраняет прогресс и лог', () => {
    let s = flashReducer(ready(), { type: 'start' });
    s = flashReducer(s, { type: 'line', line, progress: 55 });
    s = flashReducer(s, { type: 'done', result: 'error' });
    expect(s).toMatchObject({ status: 'error', progress: 55 });
    expect(s.lines).toHaveLength(1);
  });

  it('во время прошивки нельзя сменить или убрать файл', () => {
    const s = flashReducer(ready(), { type: 'start' });
    const other = { ...fw, id: '2', name: 'other.sof' };
    expect(flashReducer(s, { type: 'select', firmware: other })).toBe(s);
    expect(flashReducer(s, { type: 'clear' })).toBe(s);
    expect(flashReducer(s, { type: 'start' })).toBe(s);
  });

  it('повторная прошивка очищает лог', () => {
    let s = flashReducer(ready(), { type: 'start' });
    s = flashReducer(s, { type: 'line', line, progress: 100 });
    s = flashReducer(s, { type: 'done', result: 'success' });
    s = flashReducer(s, { type: 'start' });
    expect(s).toMatchObject({ status: 'flashing', progress: 0, lines: [] });
  });

  it('строки вне прошивки игнорируются, прогресс не убывает', () => {
    expect(flashReducer(ready(), { type: 'line', line, progress: 10 }).lines).toHaveLength(0);
    let s = flashReducer(ready(), { type: 'start' });
    s = flashReducer(s, { type: 'line', line, progress: 60 });
    s = flashReducer(s, { type: 'line', line, progress: 30 });
    expect(s.progress).toBe(60);
  });

  it('reset сбрасывает даже идущую прошивку', () => {
    const s = flashReducer(ready(), { type: 'start' });
    expect(flashReducer(s, { type: 'reset' })).toEqual(initialFlashState);
  });

  it('неудачная загрузка возвращает прежнее состояние', () => {
    const uploading = flashReducer(initialFlashState, { type: 'upload' });
    expect(flashReducer(uploading, { type: 'uploadFailed' }).status).toBe('idle');
    const reUploading = flashReducer(ready(), { type: 'upload' });
    expect(flashReducer(reUploading, { type: 'uploadFailed' }).status).toBe('ready');
  });
});
