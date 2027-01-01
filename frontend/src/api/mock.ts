/**
 * Мок-реализация API для разработки без бэкенда.
 *
 * Сценарии для проверки состояний — параметр ?demo=… в адресе (запоминается до закрытия вкладки):
 *   ?demo=offline   — стенд теряет связь через 5 с после открытия
 *   ?demo=nocamera  — камера стенда недоступна
 *   ?demo=taken     — плату «перехватывают» в момент нажатия «Начать работу»
 *   ?demo=fail      — прошивка всегда заканчивается ошибкой
 *   ?demo=live      — при каждом обновлении списка у одной чужой платы меняется статус
 *   ?session=60     — длительность сеанса в секундах (проверка предупреждений таймера)
 *   ?idle=20        — через сколько секунд без прошивок спросить «Хотите продлить сеанс?»
 *   ?grace=15       — сколько секунд ждать ответа, прежде чем отключить
 */
import { mockAdmin } from './adminMock';
import { EMAIL_DOMAIN, toEmail } from '../lib/email';
import { VIDEO_LEVELS } from '../lib/videoQuality';
import { SESSION_SECONDS } from '../lib/session';
import { LOG_ERROR, LOG_PROGRESS, LOG_SUCCESS } from './mockLog';
import {
  ApiError,
  type BoardCastApi,
  type Board,
  type BoardHealth,
  type FirmwareRef,
  type SessionTiming,
  type User,
} from './types';
import { chipFamily, DEFAULT_CHIP } from '../lib/chips';

const DEMO_KEY = 'boardcast.demo';
const RECENT_KEY = 'boardcast.recentFirmware';

interface Demo {
  flags: Set<string>;
  sessionSeconds: number;
  idleSeconds: number;
  graceSeconds: number;
}

function readDemo(): Demo {
  let stored: { flags: string[]; sessionSeconds?: number; idleSeconds?: number; graceSeconds?: number } = { flags: [] };
  try {
    stored = JSON.parse(sessionStorage.getItem(DEMO_KEY) ?? '{"flags":[]}');
  } catch {
    /* хранилище недоступно */
  }
  const params = new URLSearchParams(window.location.search);
  const demo = params.get('demo');
  const session = Number(params.get('session'));
  const idle = Number(params.get('idle'));
  const grace = Number(params.get('grace'));
  if (demo) stored.flags = demo.split(',');
  if (session > 0) stored.sessionSeconds = session;
  if (idle > 0) stored.idleSeconds = idle;
  if (grace > 0) stored.graceSeconds = grace;
  try {
    sessionStorage.setItem(DEMO_KEY, JSON.stringify(stored));
  } catch {
    /* ignore */
  }
  return {
    flags: new Set(stored.flags),
    sessionSeconds: stored.sessionSeconds ?? SESSION_SECONDS,
    idleSeconds: stored.idleSeconds ?? 30 * 60,
    graceSeconds: stored.graceSeconds ?? 5 * 60,
  };
}

const demo = readDemo();
const delay = (ms: number) => new Promise((r) => setTimeout(r, ms));

/** Модель ПЛИС на всех стендах — в лаборатории один тип плат (Cyclone V GX Starter Kit) */
const CHIP = DEFAULT_CHIP;
/** В демо часть стендов — комплект Nios II на Cyclone III */
const CYCLONE3 = new Set(['05', '09', '13']);

/** Статусы 20 стендов: f — свободна, b — занята (с временем освобождения), o — не в сети,
 * d — отключена администратором (видит только администратор) */
const LAYOUT: Array<'f' | ['b', string] | 'o' | 'd'> = [
  'f',
  ['b', '14:30'],
  'f',
  'o',
  ['b', '15:10'],
  'f',
  'f',
  ['b', '14:45'],
  'f',
  ['b', '16:00'],
  'f',
  'f',
  ['b', '15:30'],
  'f',
  'o',
  ['b', '14:20'],
  'f',
  ['b', '15:50'],
  'f',
  'd',
];

const boards: Board[] = LAYOUT.map((slot, i) => {
  const id = String(i + 1).padStart(2, '0');
  const chip = CYCLONE3.has(id) ? 'EP3C25F324C8' : CHIP;
  const base = { id, name: `Стенд ${id}`, chip, family: chipFamily(chip) };
  if (slot === 'f') return { ...base, status: 'free' };
  if (slot === 'o') return { ...base, status: 'offline' };
  if (slot === 'd') return { ...base, status: 'disabled' };
  return { ...base, status: 'busy', freeAt: slot[1] };
});

let mockUser: User = {
  login: 'student@tpu.ru',
  name: 'Иванов И. И.',
  initials: 'ИИ',
  role: 'student',
  fullName: 'Иванов Иван Иванович',
};

/** Сеанс текущего пользователя — «другие студенты» его плату не трогают */
let mine: { boardId: string; startedAt: number; lastActivity: number } | null = null;
let myBoardId: string | null = null;
let lastEnd = 'Вы не подключены к плате';
/** Как на сервере: после своего сеанса ту же плату можно снова занять через 20 минут */
const COOLDOWN_MS = 20 * 60 * 1000;
const cooldowns = new Map<string, number>();

function timing(): SessionTiming {
  const s = mine!;
  const endsAt = s.startedAt + demo.sessionSeconds * 1000;
  const warn = s.lastActivity + demo.idleSeconds * 1000;
  return {
    endsAt,
    expiresAt: Math.min(endsAt, warn + demo.graceSeconds * 1000),
    idleWarningAt: warn < endsAt ? warn : null,
    totalSeconds: demo.sessionSeconds,
  };
}

function freeMine(reason: string) {
  if (myBoardId) cooldowns.set(myBoardId, Date.now() + COOLDOWN_MS);
  const board = boards.find((b) => b.id === myBoardId);
  if (board) {
    board.status = 'free';
    board.freeAt = undefined;
  }
  mine = null;
  myBoardId = null;
  lastEnd = reason;
}

/** Сеанс, который истёк, пока никто не смотрел (как задача expire_board_sessions) */
function expireMine() {
  if (mine && timing().expiresAt <= Date.now()) {
    freeMine(timing().expiresAt < timing().endsAt ? 'Сеанс завершён из-за неактивности' : 'Время сеанса истекло');
  }
}

/** ?demo=live: другие студенты занимают и освобождают платы */
function simulateOtherStudents() {
  const candidates = boards.filter((b) => (b.status === 'free' || b.status === 'busy') && b.id !== myBoardId);
  const board = candidates[Math.floor(Math.random() * candidates.length)];
  if (!board) return;
  if (board.status === 'free') {
    board.status = 'busy';
    board.freeAt = new Date(Date.now() + SESSION_SECONDS * 1000).toLocaleTimeString('ru-RU', {
      hour: '2-digit',
      minute: '2-digit',
    });
  } else {
    board.status = 'free';
    board.freeAt = undefined;
  }
}

const health = new Map<string, BoardHealth>();
const listeners = new Map<string, Set<(h: BoardHealth) => void>>();

function getHealth(id: string): BoardHealth {
  if (!health.has(id)) {
    const board = boards.find((b) => b.id === id);
    health.set(id, { online: board?.status !== 'offline' });
  }
  return health.get(id)!;
}

function setHealth(id: string, next: BoardHealth) {
  health.set(id, next);
  listeners.get(id)?.forEach((cb) => cb(next));
}

function readRecent(): FirmwareRef[] {
  try {
    return JSON.parse(localStorage.getItem(RECENT_KEY) ?? '[]');
  } catch {
    return [];
  }
}

function writeRecent(list: FirmwareRef[]) {
  try {
    localStorage.setItem(RECENT_KEY, JSON.stringify(list));
  } catch {
    /* ignore */
  }
}

export const mockApi: BoardCastApi = {
  async login(login, password) {
    await delay(600);
    // admin(@tpu.ru) — администратор (управление стендами, журнал), любой другой — обычный аккаунт
    const email = toEmail(login.trim().toLowerCase());
    if (!email.endsWith(`@${EMAIL_DOMAIN}`) || email.indexOf('@') !== email.lastIndexOf('@') || password.length < 4)
      throw new ApiError('auth', 'Неверный адрес электронной почты или пароль.');
    return (mockUser = {
      login: email,
      name: email === toEmail('admin') ? 'Петров П. П.' : 'Иванов И. И.',
      initials: email === toEmail('admin') ? 'ПП' : 'ИИ',
      role: email === toEmail('admin') ? 'admin' : 'student',
      fullName: email === toEmail('admin') ? 'Петров Пётр Петрович' : 'Иванов Иван Иванович',
    });
  },

  async logout() {},

  async currentUser() {
    return mockUser;
  },

  async getBoards() {
    await delay(250);
    if (demo.flags.has('live')) simulateOtherStudents();
    expireMine();
    return boards
      .filter((b) => b.status !== 'disabled' || mockUser.role === 'admin')
      .map((b) => {
        const until = cooldowns.get(b.id) ?? 0;
        const cooldownUntil =
          until > Date.now() && mockUser.role !== 'admin'
            ? new Date(until).toLocaleTimeString('ru-RU', { hour: '2-digit', minute: '2-digit' })
            : undefined;
        return { ...b, mine: b.id === myBoardId, cooldownUntil };
      });
  },

  async startSession(boardId) {
    await delay(400);
    const board = boards.find((b) => b.id === boardId);
    if (!board) throw new ApiError('not_found', 'Стенд не найден');
    if (board.status === 'offline') throw new ApiError('board_offline', 'Стенд не в сети');
    if (board.status === 'disabled') throw new ApiError('board_taken', 'Плата отключена администратором.');
    expireMine();
    if (board.id === myBoardId) {
      throw new ApiError('board_taken', 'Сеанс с этой платой уже открыт на другом устройстве.');
    }
    if (board.status === 'busy' || demo.flags.has('taken')) {
      board.status = 'busy';
      // «перехватили»: освободится через полный сеанс от текущего момента
      board.freeAt = new Date(Date.now() + SESSION_SECONDS * 1000).toLocaleTimeString('ru-RU', {
        hour: '2-digit',
        minute: '2-digit',
      });
      throw new ApiError('board_taken', `${board.name} уже занят другим пользователем`);
    }
    const wait = (cooldowns.get(boardId) ?? 0) - Date.now();
    if (wait > 0 && mockUser.role !== 'admin') {
      throw new ApiError(
        'board_taken',
        `Повторное подключение к плате возможно через 20 минут после завершения сеанса. Осталось: ${Math.ceil(wait / 60000)} мин.`,
      );
    }
    const switchedFrom = myBoardId;
    if (switchedFrom) freeMine('Вы подключились к другой плате');
    board.status = 'busy';
    myBoardId = boardId;
    mine = { boardId, startedAt: Date.now(), lastActivity: Date.now() };
    return { session: { boardId, ...timing() }, switchedFrom };
  },

  async releaseSession(boardId) {
    await delay(300);
    if (myBoardId === boardId) freeMine('Вы отключились от платы');
  },

  async extendSession() {
    await delay(300);
    expireMine();
    if (!mine) throw new ApiError('not_found', 'Сеанс уже завершён');
    mine.lastActivity = Date.now();
    return timing();
  },

  async sessionTiming() {
    await delay(100);
    expireMine();
    if (!mine) throw new ApiError('not_found', lastEnd);
    return { boardId: mine.boardId, ...timing() };
  },

  async notifyWhenFree() {
    await delay(300);
  },

  watchBoard(boardId, cb) {
    if (!listeners.has(boardId)) listeners.set(boardId, new Set());
    listeners.get(boardId)!.add(cb);
    cb(getHealth(boardId));

    const timer = demo.flags.has('offline')
      ? window.setTimeout(() => setHealth(boardId, { ...getHealth(boardId), online: false }), 5000)
      : undefined;

    return () => {
      listeners.get(boardId)?.delete(cb);
      window.clearTimeout(timer);
    };
  },

  async reconnectBoard(boardId) {
    await delay(1200);
    demo.flags.delete('offline');
    setHealth(boardId, { ...getHealth(boardId), online: true });
    return getHealth(boardId);
  },

  openCamera(_boardId, { onState }) {
    // Кадров в демо нет — VideoPanel показывает иллюстрацию платы.
    // ?demo=nocamera: камера недоступна; «Обновить поток» открывает её заново — уже успешно.
    onState({ kind: 'connecting' });
    const broken = demo.flags.has('nocamera');
    demo.flags.delete('nocamera');
    const timer = window.setTimeout(
      () =>
        onState(
          broken
            ? {
                kind: 'error',
                message:
                  'Не удалось открыть камеру «USB Camera». Проверьте, что она подключена и не занята другой программой (или другим стендом).',
                retrying: false,
              }
            : { kind: 'live', level: VIDEO_LEVELS[0], reduced: false },
        ),
      900,
    );
    return () => window.clearTimeout(timer);
  },

  async uploadFirmware(file) {
    await delay(300);
    const ref: FirmwareRef = {
      id: `${Date.now()}-${file.name}`,
      name: file.name,
      sizeBytes: file.size,
      uploadedAt: Date.now(),
    };
    writeRecent([ref, ...readRecent().filter((r) => r.name !== ref.name)].slice(0, 3));
    return ref;
  },

  async recentFirmware() {
    return readRecent();
  },

  flash(_boardId, _firmwareId, { onLine, onDone }) {
    if (mine) mine.lastActivity = Date.now(); // прошивка — это активность
    const fail = demo.flags.has('fail') || Math.random() < 0.2;
    const lines = [...LOG_PROGRESS, ...(fail ? LOG_ERROR : LOG_SUCCESS)];
    let step = 0;
    const id = window.setInterval(() => {
      const line = lines[step];
      step += 1;
      onLine(line, Math.round((step / lines.length) * 100));
      if (step >= lines.length) {
        window.clearInterval(id);
        onDone(fail ? 'error' : 'success');
      }
    }, 450);
    return () => window.clearInterval(id);
  },

  admin: mockAdmin,
};
