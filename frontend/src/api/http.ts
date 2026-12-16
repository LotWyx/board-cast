/**
 * Реализация BoardCastApi поверх REST + WebSocket бэкенда (backend/app).
 *
 * Запросы идут на `VITE_API_URL` (по умолчанию `/api`); в разработке Vite проксирует
 * `/api` на бэкенд (vite.config.ts), в Docker — nginx (frontend/nginx.conf).
 *
 * Прошивка: POST /board/jobs ставит её в очередь и возвращает job_id, ход прошивки
 * (строки quartus_pgm и итог) приходит по WebSocket /ws/jobs/{job_id}.
 *
 * Камера: MJPEG-поток GET /board/video — api/video.ts.
 */
import { toEmail } from '../lib/email';
import { loadAuth } from '../lib/authStorage';
import { HttpError, readToken, request, writeToken, wsUrl } from './client';
import { httpAdmin } from './adminHttp';
import { toLogLine, toLogLines } from '../lib/log';
import { streamVideo } from './video';
import {
  ApiError,
  type Board,
  type BoardCastApi,
  type CameraHandlers,
  type FirmwareRef,
  type FlashStatus,
  type LogLine,
  type SessionTiming,
  type User,
} from './types';
import { chipFamily, DEFAULT_CHIP } from '../lib/chips';

/** Как часто страница стенда проверяет связь со стендом, мс */
const HEALTH_POLL_MS = 10_000;
/** Подписки «сообщить, когда освободится» */
const NOTIFY_POLL_MS = 30_000;
const RECENT_LIMIT = 3;

// ---------- Преобразование ответов бэкенда ----------

export { toLogLine, toLogLines };

export interface BoardOut {
  board_id: number;
  board_code: string;
  is_enabled: boolean;
  is_available: boolean;
  /** mine — занята мной (возможно, с другого устройства); disabled — видит только администратор */
  status: 'free' | 'busy' | 'mine' | 'unavailable' | 'disabled';
  seconds_left: number | null;
  /** через сколько секунд мне можно снова занять плату (после своего сеанса) */
  cooldown_seconds?: number | null;
  /** маркировка ПЛИС и её семейство (старый сервер их не присылает) */
  chip?: string;
  family?: string | null;
}

export const uiId = (boardId: number) => String(boardId).padStart(2, '0');

/** Плата бэкенда → плата интерфейса */
export function toBoard(b: BoardOut, now = Date.now()): Board {
  const id = uiId(b.board_id);
  const status = { free: 'free', busy: 'busy', mine: 'busy', unavailable: 'offline', disabled: 'disabled' } as const;
  const chip = b.chip ?? DEFAULT_CHIP;
  const board: Board = {
    id,
    name: `Стенд ${id}`,
    chip,
    family: b.family ?? chipFamily(chip),
    status: status[b.status],
    mine: b.status === 'mine',
  };
  if ((b.status === 'busy' || b.status === 'mine') && b.seconds_left !== null) {
    board.freeAt = new Date(now + b.seconds_left * 1000).toLocaleTimeString('ru-RU', {
      hour: '2-digit',
      minute: '2-digit',
    });
  }
  if (b.cooldown_seconds) {
    board.cooldownUntil = new Date(now + b.cooldown_seconds * 1000).toLocaleTimeString('ru-RU', {
      hour: '2-digit',
      minute: '2-digit',
    });
  }
  return board;
}

export interface TimingOut {
  seconds_to_end: number;
  seconds_left: number;
  seconds_to_idle_warning: number | null;
  session_seconds?: number;
}

/** Сроки сеанса по часам браузера: сервер отдаёт «через сколько секунд», так не мешает расхождение часов */
export function toTiming(t: TimingOut, now = Date.now()): SessionTiming {
  return {
    endsAt: now + t.seconds_to_end * 1000,
    expiresAt: now + t.seconds_left * 1000,
    idleWarningAt: t.seconds_to_idle_warning === null ? null : now + t.seconds_to_idle_warning * 1000,
    ...(t.session_seconds ? { totalSeconds: t.session_seconds } : {}),
  };
}

export function initialsOf(name: string): string {
  const parts = name.split(/[^\p{L}\p{N}]+/u).filter(Boolean);
  const letters = parts.length > 1 ? parts[0][0] + parts[1][0] : name.slice(0, 2);
  return letters.toUpperCase();
}

interface MeOut {
  login: string;
  role: User['role'];
  full_name: string;
}

export function toUser(me: MeOut): User {
  const name = me.full_name.trim() || toEmail(me.login);
  return { login: toEmail(me.login), name, initials: initialsOf(name), role: me.role, fullName: me.full_name };
}

interface JobOut {
  job_id: string | null;
  status: 'queued' | 'processing' | 'done' | 'failed' | null;
  aborted?: boolean;
  flash_ok?: boolean | null;
  error_message?: string | null;
  log?: string;
}

// ---------- Платы ----------

/** id платы в интерфейсе → board_code бэкенда (для /board/sessions/{board_code}) */
const boardCodes = new Map<string, string>();

async function fetchBoards(): Promise<Board[]> {
  const { data } = await request<BoardOut[]>('/board/boards');
  const now = Date.now();
  const boards = data.map((b) => {
    boardCodes.set(uiId(b.board_id), b.board_code);
    return toBoard(b, now);
  });
  notifyFreed(boards);
  return boards;
}

async function boardCode(boardId: string): Promise<string> {
  if (!boardCodes.has(boardId)) await fetchBoards();
  const code = boardCodes.get(boardId);
  if (!code) throw new ApiError('not_found', 'Стенд не найден');
  return code;
}

/** id сеанса — заголовок B-Session-Id для /board/*; есть только у устройства, которое подключилось */
function boardSessionId(boardId: string): number {
  const session = loadAuth().session;
  if (session?.boardId !== boardId || !session.sessionId) {
    throw new ApiError('not_found', 'Сеанс не найден. Подключитесь повторно.');
  }
  return session.sessionId;
}

function sessionHeaders(boardId: string) {
  return { 'B-Session-Id': String(boardSessionId(boardId)) };
}

// ---------- «Сообщить, когда освободится» ----------

const watchedFree = new Set<string>();
let notifyTimer: number | undefined;

function notifyFreed(boards: Board[]) {
  for (const board of boards) {
    if (watchedFree.has(board.id) && board.status === 'free') {
      watchedFree.delete(board.id);
      if ('Notification' in window && Notification.permission === 'granted') {
        new Notification(`${board.name} доступен`, {
          body: 'Стенд доступен для подключения в BoardCast.',
          tag: `board-${board.id}`,
        });
      }
    }
  }
  if (watchedFree.size === 0 && notifyTimer !== undefined) {
    window.clearInterval(notifyTimer);
    notifyTimer = undefined;
  }
}

// ---------- Камера ----------

/** Видео с камеры своего стенда: GET /board/video (сеанс — в заголовке B-Session-Id) */
function openCamera(boardId: string, handlers: CameraHandlers): () => void {
  return streamVideo('/board/video', () => sessionHeaders(boardId), handlers);
}

async function boardOnline(boardId: string): Promise<boolean> {
  const board = (await fetchBoards()).find((b) => b.id === boardId);
  return board !== undefined && board.status !== 'offline' && board.status !== 'disabled';
}

// ---------- Прошивка ----------

/** Файлы, выбранные в этой вкладке (id вида local:N). На сервере прошивки не хранятся. */
const localFiles = new Map<string, File>();
let localRecent: FirmwareRef[] = [];
let localSeq = 0;
let running: { boardId: string; stop: () => void } | null = null;

async function abortFlash(boardId: string) {
  const current = running;
  if (!current || current.boardId !== boardId) return;
  running = null;
  current.stop();
  try {
    await request('/board/abort', { method: 'POST', headers: sessionHeaders(boardId) });
  } catch {
    /* прошивка уже закончилась или сеанса нет — прерывать нечего */
  }
}

interface FlashEvent {
  type: 'line' | 'status' | 'done';
  text?: string;
  status?: FlashStatus;
  flash_ok?: boolean;
  error_message?: string | null;
}

/** Ход одной прошивки: события WebSocket (или итог опроса) → строки лога, прогресс, результат */
class FlashSession {
  private lines = 0;
  private progress = 10;
  private finished = false;
  private socket: WebSocket | null = null;
  private pollTimer: number | undefined;
  stopped = false;

  constructor(
    private readonly jobId: string,
    private readonly boardId: string,
    private readonly handlers: Parameters<BoardCastApi['flash']>[2],
  ) {}

  private emit(line: LogLine, progress = this.progress) {
    this.lines += 1;
    this.progress = Math.max(this.progress, Math.min(95, progress));
    this.handlers.onLine(line, this.progress);
  }

  handle(event: FlashEvent) {
    if (this.stopped || this.finished) return;
    if (event.type === 'line' && event.text !== undefined) {
      // строк quartus_pgm обычно около десятка: прогресс растёт быстро, но не доходит до конца
      this.emit(toLogLine(event.text), this.progress + 7);
    } else if (event.type === 'done') {
      this.finish(event);
    }
  }

  private finish(event: FlashEvent) {
    this.finished = true;
    this.close();
    const ok = event.flash_ok === true && event.status === 'done';
    if (!ok && event.error_message && !/^error/i.test(event.error_message)) {
      this.emit({ text: `Error: ${event.error_message}`, tone: 'error' });
    }
    this.handlers.onDone(ok ? 'success' : 'error');
  }

  /** Живой лог по WebSocket; если сокет не открылся или оборвался — опрос итога */
  connect() {
    const token = readToken();
    let socket: WebSocket;
    try {
      socket = new WebSocket(wsUrl(`/ws/jobs/${this.jobId}`));
    } catch {
      this.poll();
      return;
    }
    this.socket = socket;
    socket.onopen = () => socket.send(JSON.stringify({ token }));
    socket.onmessage = (e) => {
      try {
        this.handle(JSON.parse(e.data as string) as FlashEvent);
      } catch {
        /* битое сообщение — пропускаем */
      }
    };
    socket.onclose = () => {
      this.socket = null;
      if (!this.finished && !this.stopped) this.poll();
    };
  }

  private poll() {
    const tick = async () => {
      if (this.stopped || this.finished) return;
      try {
        const { data } = await request<JobOut>('/board/jobs/status', { headers: sessionHeaders(this.boardId) });
        if (data.job_id !== this.jobId) {
          this.finish({ type: 'done', status: 'failed', error_message: 'Прошивка прервана: запущена новая прошивка.' });
          return;
        }
        if (data.status === 'done' || data.status === 'failed') {
          // строки, которых не было в живом логе
          const flashLines = toLogLines(data.log ?? '', data.flash_ok === true).slice(this.lines);
          flashLines.forEach((l) => this.emit(l));
          this.finish({
            type: 'done',
            status: data.aborted ? 'aborted' : data.status,
            flash_ok: data.flash_ok ?? false,
            error_message: data.error_message,
          });
          return;
        }
      } catch (e) {
        // сеанс закончился — итога уже не узнать
        if (e instanceof ApiError || (e instanceof HttpError && e.status === 401)) {
          this.finish({ type: 'done', status: 'failed', error_message: 'Сеанс работы с платой завершён.' });
          return;
        }
        /* сеть моргнула — попробуем ещё */
      }
      this.pollTimer = window.setTimeout(tick, 2000);
    };
    void tick();
  }

  close() {
    window.clearTimeout(this.pollTimer);
    if (this.socket && this.socket.readyState <= WebSocket.OPEN) this.socket.close();
    this.socket = null;
  }

  stop() {
    this.stopped = true;
    this.close();
  }
}

// ---------- API ----------

export const httpApi: BoardCastApi = {
  async login(login, password, remember) {
    let token: string;
    try {
      const { data } = await request<{ access_token: string }>('/login', {
        method: 'POST',
        json: { login, password, remember },
        anonymous: true,
      });
      token = data.access_token;
    } catch (e) {
      if (e instanceof HttpError && e.status === 422) throw new ApiError('auth', 'Введите адрес электронной почты и пароль.');
      if (e instanceof HttpError && [400, 401, 403, 429].includes(e.status)) throw new ApiError('auth', e.message);
      throw e;
    }
    writeToken(token, remember);
    const { data: me } = await request<MeOut>('/me');
    return toUser(me);
  },

  async logout() {
    try {
      if (readToken()) await request('/logout', { method: 'POST' });
    } finally {
      writeToken(null);
      localFiles.clear();
      localRecent = [];
      watchedFree.clear();
    }
  },

  async currentUser() {
    const { data } = await request<MeOut>('/me');
    return toUser(data);
  },

  getBoards: fetchBoards,

  async startSession(boardId) {
    const code = await boardCode(boardId);
    try {
      const { data } = await request<TimingOut & { board_session_id: number; switched_from: string | null }>(
        `/board/sessions/${encodeURIComponent(code)}`,
        { method: 'POST' },
      );
      const switchedFrom = data.switched_from
        ? ([...boardCodes].find(([, c]) => c === data.switched_from)?.[0] ?? data.switched_from)
        : null;
      return { session: { boardId, sessionId: data.board_session_id, ...toTiming(data) }, switchedFrom };
    } catch (e) {
      if (!(e instanceof HttpError)) throw e;
      if (e.status === 404) throw new ApiError('not_found', 'Стенд не найден');
      if (e.status === 503) throw new ApiError('board_offline', 'Стенд не в сети');
      // занята другим; занята мной с другого устройства; отключена администратором
      if (e.status === 409) throw new ApiError('board_taken', e.message);
      throw e;
    }
  },

  async releaseSession(boardId) {
    await abortFlash(boardId);
    await request(`/board/sessions/${encodeURIComponent(await boardCode(boardId))}`, { method: 'DELETE' });
  },

  async extendSession(boardId) {
    try {
      const { data } = await request<TimingOut>(`/board/sessions/${encodeURIComponent(await boardCode(boardId))}/extend`, {
        method: 'POST',
        headers: sessionHeaders(boardId),
      });
      return toTiming(data);
    } catch (e) {
      if (e instanceof HttpError && (e.status === 410 || e.status === 401)) {
        throw new ApiError('not_found', 'Сеанс уже завершён');
      }
      throw e;
    }
  },

  async sessionTiming() {
    try {
      const { data } = await request<TimingOut & { board_id: number }>('/board/sessions/current');
      return { boardId: uiId(data.board_id), ...toTiming(data) };
    } catch (e) {
      if (e instanceof HttpError && e.status === 404) throw new ApiError('not_found', e.message);
      throw e;
    }
  },

  async notifyWhenFree(boardId) {
    if (!('Notification' in window)) throw new Error('Браузер не поддерживает уведомления.');
    const permission = Notification.permission === 'default' ? await Notification.requestPermission() : Notification.permission;
    if (permission !== 'granted') throw new Error('Разрешите уведомления для сайта в настройках браузера.');
    watchedFree.add(boardId);
    notifyTimer ??= window.setInterval(() => void fetchBoards().catch(() => {}), NOTIFY_POLL_MS);
  },

  watchBoard(boardId, cb) {
    let alive = true;
    const pollOnline = () =>
      boardOnline(boardId)
        .then((online) => alive && cb({ online }))
        .catch(() => {
          /* сеть моргнула — состояние не меняем, проверим на следующем шаге */
        });

    cb({ online: true });
    void pollOnline();
    const id = window.setInterval(pollOnline, HEALTH_POLL_MS);
    return () => {
      alive = false;
      window.clearInterval(id);
    };
  },

  async reconnectBoard(boardId) {
    if (!(await boardOnline(boardId))) throw new ApiError('board_offline', 'Стенд не отвечает');
    return { online: true };
  },

  openCamera,

  async uploadFirmware(file) {
    localSeq += 1;
    const ref: FirmwareRef = { id: `local:${localSeq}`, name: file.name, sizeBytes: file.size, uploadedAt: Date.now() };
    localFiles.set(ref.id, file);
    localRecent = [ref, ...localRecent.filter((r) => r.name !== ref.name)].slice(0, RECENT_LIMIT);
    for (const id of localFiles.keys()) if (!localRecent.some((r) => r.id === id)) localFiles.delete(id);
    return ref;
  },

  async recentFirmware() {
    return localRecent;
  },

  flash(boardId, firmwareId, handlers) {
    const controller = new AbortController();
    let session: FlashSession | null = null;
    const stop = () => {
      controller.abort();
      session?.stop();
    };
    running = { boardId, stop };
    const fail = (message: string) => {
      if (controller.signal.aborted) return;
      if (running?.stop === stop) running = null;
      handlers.onLine({ text: `Error: ${message}`, tone: 'error' }, 100);
      handlers.onDone('error');
    };

    void (async () => {
      const file = localFiles.get(firmwareId);
      if (!file) {
        fail('Файл не найден. Выберите файл повторно.');
        return;
      }
      const form = new FormData();
      form.append('file', file, file.name);
      handlers.onLine({ text: 'Файл передан на стенд. Ожидание программатора…', tone: 'muted' }, 5);
      try {
        const { data } = await request<{ job_id: string }>('/board/jobs', {
          method: 'POST',
          form,
          headers: sessionHeaders(boardId),
          signal: controller.signal,
        });
        if (controller.signal.aborted) return;
        session = new FlashSession(data.job_id, boardId, {
          ...handlers,
          onDone: (result) => {
            if (running?.stop === stop) running = null;
            handlers.onDone(result);
          },
        });
        session.connect();
      } catch (e) {
        fail(e instanceof Error ? e.message : 'Сервер недоступен. Попробуйте позже.');
      }
    })();

    return () => void abortFlash(boardId);
  },

  admin: httpAdmin,
};
