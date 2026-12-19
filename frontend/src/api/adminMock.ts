/** Панель администратора на моках (VITE_API=mock, почта admin). Данные живут до перезагрузки. */
import { VIDEO_LEVELS } from '../lib/videoQuality';
import { ApiError, type Account, type AdminApi, type AdminBoard, type BoardVisit, type VisitStats } from './types';
import { chipFamily, DEFAULT_CHIP } from '../lib/chips';

const delay = (ms: number) => new Promise((r) => setTimeout(r, ms));
const minutesAgo = (m: number) => new Date(Date.now() - m * 60_000).toISOString();

const PEOPLE = [
  'Иванов Иван Иванович',
  'Сидорова Анна Павловна',
  'Козлов Дмитрий Олегович',
  'Морозова Елена Сергеевна',
  'Новиков Артём Андреевич',
];

let accounts: Account[] = [
  {
    id: 1,
    login: 'admin@tpu.ru',
    role: 'admin',
    fullName: '[Администратор]',
    active: true,
    createdAt: minutesAgo(90_000),
    lastLoginAt: minutesAgo(1),
    signedIn: true,
    boardCode: null,
  },
  ...PEOPLE.map((fullName, i): Account => ({
    id: 10 + i,
    login: `student${i + 1}@tpu.ru`,
    role: 'student',
    fullName,
    active: i !== 4,
    createdAt: minutesAgo(80_000),
    lastLoginAt: i < 3 ? minutesAgo(5 + i * 40) : null,
    signedIn: i < 2,
    boardCode: i < 2 ? `board-${i + 1}` : null,
  })),
];

const person = (a: Account) => ({ id: a.id, login: a.login, fullName: a.fullName });
const rolePerson = (a: Account) => ({ ...person(a), role: a.role });

let boards: AdminBoard[] = Array.from({ length: 6 }, (_, i): AdminBoard => {
  const holder = accounts.find((a) => a.boardCode === `board-${i + 1}`);
  return {
    id: i + 1,
    uiId: String(i + 1).padStart(2, '0'),
    code: `board-${i + 1}`,
    configured: i !== 5,
    configError: null,
    enabled: i !== 4,
    agentUrl: i !== 5 ? `http://10.0.0.${11 + i}:9000` : null,
    chip: i === 4 ? 'EP3C25F324C8' : DEFAULT_CHIP,
    family: i === 4 ? 'Cyclone III' : 'Cyclone V',
    available: i !== 3 && i !== 5,
    failedChecks: i === 3 ? 3 : 0,
    lastCheckedAt: minutesAgo(0.5),
    session: holder
      ? {
          id: 100 + i,
          user: person(holder),
          startedAt: minutesAgo(23 + i * 30),
          lastActivityAt: minutesAgo(4 + i * 20),
          endsAt: new Date(Date.parse(minutesAgo(23 + i * 30)) + 90 * 60_000).toISOString(),
          expiresAt: new Date(Date.parse(minutesAgo(4 + i * 20)) + 35 * 60_000).toISOString(),
        }
      : null,
    flash:
      i === 0
        ? {
            jobId: 'b0f6c1de-0000-4000-8000-000000000001',
            status: 'processing',
            filename: 'lab1_top.sof',
            createdAt: minutesAgo(0.3),
          }
        : null,
  };
});

const reasons: BoardVisit['endReason'][] = ['released', 'expired', 'idle', 'released', 'switched', 'admin', 'board_offline'];
let visits: BoardVisit[] = [
  ...boards.flatMap((b) =>
    b.session
      ? [
          {
            id: 1000 + b.id,
            boardId: b.id,
            boardCode: b.code,
            user: { ...b.session.user, role: 'student' as const },
            startedAt: b.session.startedAt,
            lastActivityAt: b.session.lastActivityAt,
            endedAt: null,
            endReason: null,
            endedBy: null,
            active: true,
            seconds: Math.round((Date.now() - Date.parse(b.session.startedAt)) / 1000),
            flashes: 2,
          },
        ]
      : [],
  ),
  ...Array.from({ length: 24 }, (_, i): BoardVisit => {
    const a = accounts[1 + (i % PEOPLE.length)];
    const startedMin = 120 + i * 260;
    const minutes = 15 + ((i * 37) % 70);
    return {
      id: 900 - i,
      boardId: 1 + (i % 4),
      boardCode: `board-${1 + (i % 4)}`,
      user: rolePerson(a),
      startedAt: minutesAgo(startedMin),
      lastActivityAt: minutesAgo(startedMin - minutes + 2),
      endedAt: minutesAgo(startedMin - minutes),
      endReason: reasons[i % reasons.length],
      endedBy:
        reasons[i % reasons.length] === 'admin' ? 'admin@tpu.ru' : reasons[i % reasons.length] === 'released' ? a.login : null,
      active: false,
      seconds: minutes * 60,
      flashes: i % 5,
    };
  }),
];

function liveSeconds(v: BoardVisit): number {
  return v.active ? Math.round((Date.now() - Date.parse(v.startedAt)) / 1000) : v.seconds;
}

function endVisit(boardId: number, reason: BoardVisit['endReason']) {
  visits = visits.map((v) =>
    v.boardId === boardId && v.active
      ? { ...v, active: false, endedAt: new Date().toISOString(), endReason: reason, endedBy: 'admin', seconds: liveSeconds(v) }
      : v,
  );
}

function freeBoard(board: AdminBoard, reason: BoardVisit['endReason']) {
  if (!board.session) return;
  const login = board.session.user.login;
  accounts = accounts.map((a) => (a.login === login ? { ...a, boardCode: null } : a));
  endVisit(board.id, reason);
  board.session = null;
}

function findBoard(id: number): AdminBoard {
  const board = boards.find((b) => b.id === id);
  if (!board) throw new ApiError('not_found', 'Стенд не найден');
  return board;
}

function matches(values: (string | null | undefined)[], q?: string) {
  const needle = q?.trim().toLowerCase();
  return !needle || values.some((s) => s?.toLowerCase().includes(needle));
}

export const mockAdmin: AdminApi = {
  async boards() {
    await delay(200);
    return structuredClone(boards);
  },

  async setEnabled(boardId, enabled) {
    await delay(300);
    const board = findBoard(boardId);
    board.enabled = enabled;
    if (!enabled) freeBoard(board, 'board_disabled');
    return structuredClone(board);
  },

  async updateBoard(boardId, { chip, url }) {
    await delay(300);
    const board = findBoard(boardId);
    if (url !== undefined) {
      const same = boards.find((b) => b.id !== boardId && b.agentUrl === url);
      if (same) throw new ApiError('conflict', `Этот адрес агента уже у ${same.code}.`);
      board.agentUrl = url;
    }
    if (chip !== undefined) {
      board.chip = chip;
      board.family = chipFamily(chip);
    }
    return structuredClone(board);
  },

  async deleteBoard(boardId) {
    await delay(300);
    const board = findBoard(boardId);
    freeBoard(board, 'board_deleted');
    visits = visits.map((v) => (v.boardId === boardId ? { ...v, boardId: null } : v));
    boards = boards.filter((b) => b.id !== boardId);
  },

  async disableAll() {
    await delay(400);
    let sessionsEnded = 0;
    let disabled = 0;
    for (const board of boards) {
      if (board.session) sessionsEnded += 1;
      if (board.enabled) disabled += 1;
      board.enabled = false;
      freeBoard(board, 'board_disabled');
    }
    return { disabled, sessionsEnded };
  },

  async enableAll() {
    await delay(300);
    const enabled = boards.filter((b) => !b.enabled).length;
    boards.forEach((b) => (b.enabled = true));
    return { enabled };
  },

  async releaseBoard(boardId) {
    await delay(300);
    const board = findBoard(boardId);
    if (!board.session) throw new ApiError('not_found', 'Стенд никто не занимает');
    freeBoard(board, 'admin');
    return structuredClone(board);
  },

  async checkBoard(boardId) {
    await delay(700);
    const board = findBoard(boardId);
    if (!board.configured) throw new ApiError('conflict', 'Агент не привязан: нет ключа в hosts.json');
    if (board.id === 4) return { ok: false, error: 'Компьютер стенда недоступен' };
    if (board.id === 6)
      return {
        ok: false,
        latencyMs: 20,
        cables: ['USB-Blaster [USB-0]'],
        devices: [],
        camera: true,
        error: 'Программатор подключён, но плата не отвечает. Проверьте, что у неё включено питание.',
      };
    board.available = true;
    board.failedChecks = 0;
    const devices = [
      board.chip.startsWith('EP3C') ? { id: '020F30DD', name: 'EP3C25/EP4CE22' } : { id: '02B020DD', name: '5CGXFC5' },
    ];
    return {
      ok: true,
      latencyMs: 12 + boardId * 3,
      cables: ['USB-Blaster [USB-0]'],
      devices,
      camera: boardId !== 3,
      error: null,
    };
  },

  async abortFlash(boardId) {
    await delay(300);
    const board = findBoard(boardId);
    if (!board.flash) throw new ApiError('conflict', 'На стенде сейчас ничего не прошивается');
    board.flash = null;
  },

  openCamera(_boardId, { onState }) {
    // как у студента в демо: кадров нет, VideoPanel показывает иллюстрацию платы
    onState({ kind: 'connecting' });
    const timer = window.setTimeout(() => onState({ kind: 'live', level: VIDEO_LEVELS[0], reduced: false }), 600);
    return () => window.clearTimeout(timer);
  },

  async addBoard(code, url, pairCode, chip) {
    await delay(400);
    // в моке код 000000 — «неверный», любой другой агент принимает
    if (pairCode.replace(/\D/g, '') === '000000') throw new ApiError('invalid', 'Неверный код привязки.');
    if (boards.some((b) => b.code === code)) throw new ApiError('conflict', `Плата ${code} уже есть.`);
    const address = url.replace(/\/+$/, '').toLowerCase();
    const same = boards.filter((b) => b.agentUrl?.replace(/\/+$/, '').toLowerCase() === address).map((b) => b.code);
    if (same.length) throw new ApiError('conflict', `Этот адрес агента уже у ${same.join(', ')}.`);
    const id = Math.max(0, ...boards.map((b) => b.id)) + 1;
    const board: AdminBoard = {
      id,
      uiId: String(id).padStart(2, '0'),
      code,
      configured: true,
      configError: null,
      enabled: true,
      agentUrl: url.replace(/\/+$/, ''),
      chip: chip || DEFAULT_CHIP,
      family: chipFamily(chip || DEFAULT_CHIP),
      available: false,
      failedChecks: 0,
      lastCheckedAt: null,
      session: null,
      flash: null,
    };
    boards = [...boards, board];
    return structuredClone(board);
  },

  async visits(filter) {
    await delay(250);
    const from = filter.from ? Date.parse(filter.from) : -Infinity;
    const to = filter.to ? Date.parse(filter.to) : Infinity;
    const items = visits
      .filter(
        (v) =>
          (filter.boardId === undefined || v.boardId === filter.boardId) &&
          (filter.userId === undefined || v.user.id === filter.userId) &&
          (filter.active === undefined || v.active === filter.active) &&
          Date.parse(v.endedAt ?? new Date().toISOString()) >= from &&
          Date.parse(v.startedAt) < to &&
          matches([v.user.login, v.user.fullName, v.boardCode], filter.q),
      )
      .sort((a, b) => b.startedAt.localeCompare(a.startedAt))
      .map((v) => ({ ...v, seconds: liveSeconds(v) }));
    const offset = filter.offset ?? 0;
    return { items: items.slice(offset, offset + (filter.limit ?? 100)), total: items.length };
  },

  async visitStats(filter) {
    const { items } = await mockAdmin.visits({ ...filter, limit: 10_000, offset: 0, active: undefined });
    const byUser = new Map<number, VisitStats>();
    for (const v of items) {
      const s = byUser.get(v.user.id) ?? {
        user: v.user,
        sessions: 0,
        seconds: 0,
        flashes: 0,
        lastStartedAt: v.startedAt,
        active: false,
      };
      s.sessions += 1;
      s.seconds += v.seconds;
      s.flashes += v.flashes;
      s.active ||= v.active;
      if (v.startedAt > s.lastStartedAt) s.lastStartedAt = v.startedAt;
      byUser.set(v.user.id, s);
    }
    return [...byUser.values()].sort((a, b) => b.seconds - a.seconds);
  },
};
