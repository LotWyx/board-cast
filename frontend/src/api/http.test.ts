import { describe, expect, it } from 'vitest';
import { toBoard, toLogLines, toTiming, type BoardOut } from './http';

const out = (patch: Partial<BoardOut>): BoardOut => ({
  board_id: 3, board_code: 'board-3', is_enabled: true, is_available: true, status: 'free', seconds_left: null, ...patch,
});

describe('toBoard', () => {
  it('переводит статусы бэкенда и нумерует стенд', () => {
    expect(toBoard(out({ status: 'unavailable', is_available: false }))).toMatchObject({
      id: '03',
      name: 'Стенд 03',
      status: 'offline',
      mine: false,
    });
    expect(toBoard(out({ status: 'disabled', is_enabled: false })).status).toBe('disabled');
  });

  it('у занятой платы считает время освобождения', () => {
    const now = new Date(2026, 0, 1, 14, 0).getTime();
    const board = toBoard(out({ board_id: 12, status: 'busy', seconds_left: 30 * 60 }), now);
    expect(board).toMatchObject({ id: '12', status: 'busy', freeAt: '14:30' });
  });

  it('моя плата (в том числе с другого устройства) — занята и помечена mine', () => {
    expect(toBoard(out({ status: 'mine', seconds_left: 60 }))).toMatchObject({ status: 'busy', mine: true });
  });
});

describe('toLogLines', () => {
  const output = [
    'Info: Running Quartus Prime Programmer',
    '',
    'Error (209053): Unexpected JTAG ID code',
    'Info: Quartus Prime Programmer was unsuccessful. 2 errors, 0 warnings',
  ].join('\r\n');

  it('подсвечивает ошибки и пропускает пустые строки', () => {
    expect(toLogLines(output, false).map((l) => l.tone)).toEqual(['muted', 'error', 'muted']);
  });

  it('успех отмечается только у удачной прошивки', () => {
    const ok = 'Info (209011): Successfully performed operation(s)';
    expect(toLogLines(ok, true)[0].tone).toBe('success');
    expect(toLogLines(ok, false)[0].tone).toBe('muted');
  });
});

describe('toTiming', () => {
  it('считает сроки по часам браузера из «через сколько секунд»', () => {
    const now = 1_000_000;
    expect(toTiming({ seconds_to_end: 5400, seconds_left: 2100, seconds_to_idle_warning: 1800 }, now)).toEqual({
      endsAt: now + 5_400_000,
      expiresAt: now + 2_100_000,
      idleWarningAt: now + 1_800_000,
    });
  });

  it('передаёт полную длительность сеанса', () => {
    expect(toTiming({ seconds_to_end: 60, seconds_left: 60, seconds_to_idle_warning: null, session_seconds: 300 }, 0).totalSeconds).toBe(300);
  });

  it('без окна неактивности, если раньше кончится время сеанса', () => {
    expect(toTiming({ seconds_to_end: 300, seconds_left: 300, seconds_to_idle_warning: null }, 0).idleWarningAt).toBeNull();
  });
});
