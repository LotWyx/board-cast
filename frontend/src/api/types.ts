import type { VideoLevel } from '../lib/videoQuality';

export type { VideoLevel };

/** disabled — отключена администратором (такие платы видит только администратор) */
export type BoardStatus = 'free' | 'busy' | 'offline' | 'disabled';

export interface Board {
  id: string;
  name: string;
  /** Маркировка ПЛИС, например 5CGXFC5C6F27C7 */
  chip: string;
  /** Семейство ПЛИС («Cyclone V», «Cyclone III»); null — не определено */
  family: string | null;
  status: BoardStatus;
  /** Когда освободится занятая плата, «чч:мм» */
  freeAt?: string;
  /** Последний кадр с камеры стенда (если камера отдаёт снимки) */
  snapshotUrl?: string;
  /** Сервер считает плату занятой мной (сеанс может быть открыт на другом устройстве) */
  mine?: boolean;
  /** После своего сеанса снова занять эту плату можно не сразу: с какого времени, «чч:мм» */
  cooldownUntil?: string;
}

/** student — обычный аккаунт, admin — ещё и управление стендами и журнал */
export type Role = 'student' | 'admin';

export interface User {
  login: string;
  /** ФИО, если заполнено, иначе почта */
  name: string;
  initials: string;
  role: Role;
  fullName: string;
}

/** Сроки сеанса, timestamp в мс по часам браузера */
export interface SessionTiming {
  /** Жёсткий конец сеанса: подключение + 90 минут */
  endsAt: number;
  /** Фактический конец, если ничего не делать: не позже endsAt */
  expiresAt: number;
  /** Когда спросить «Хотите продлить сеанс?»; null — раньше закончится время сеанса */
  idleWarningAt: number | null;
  /** Полная длительность сеанса, с — цвет таймера зависит от доли оставшегося времени */
  totalSeconds?: number;
}

export interface Session extends SessionTiming {
  boardId: string;
  /** id сеанса на сервере (заголовок B-Session-Id); у мока его нет */
  sessionId?: number;
}

/** Ответ на подключение: сеанс и плата, с которой пришлось уйти (если была) */
export interface StartedSession {
  session: Session;
  switchedFrom: string | null;
}

export interface BoardHealth {
  online: boolean;
}

/** Состояние видео с камеры стенда */
export type CameraState =
  | { kind: 'connecting' }
  /** level — разрешение, качество и частота видео; reduced — снижено, потому что сеть не успевает */
  | { kind: 'live'; level: VideoLevel; reduced: boolean }
  /** retrying — подключимся снова сами; иначе только по кнопке */
  | { kind: 'error'; message: string; retrying: boolean };

export interface CameraHandlers {
  /** Новый кадр (JPEG). Без кадров при kind = live (демо) — показываем иллюстрацию */
  onFrame(frame: Blob): void;
  onState(state: CameraState): void;
  /** Видео отстало на lagSeconds и переподключено к живому кадру; level — новое качество */
  onCatchUp?(lagSeconds: number, level: VideoLevel, reduced: boolean): void;
}

/** Файл прошивки, уже загруженный на сервер */
export interface FirmwareRef {
  id: string;
  name: string;
  sizeBytes: number;
  uploadedAt: number;
}

export type LogTone = 'muted' | 'default' | 'success' | 'error';

export interface LogLine {
  text: string;
  tone: LogTone;
}

export type FlashResult = 'success' | 'error';

export interface FlashHandlers {
  onLine: (line: LogLine, progress: number) => void;
  onDone: (result: FlashResult) => void;
}

export type FlashStatus = 'queued' | 'processing' | 'done' | 'failed' | 'aborted';

export interface Person {
  id: number;
  login: string;
  fullName: string;
}

export interface BoardCastApi {
  /**
   * Вход по почте ТПУ (можно без @tpu.ru) и паролю (самостоятельной регистрации нет).
   * remember — «Запомнить меня»: токен хранится в localStorage, а не до закрытия вкладки (срок задаёт сервер).
   */
  login(login: string, password: string, remember: boolean): Promise<User>;
  /** Выход: токен входа перестаёт действовать */
  logout(): Promise<void>;
  /** Профиль и роль с сервера (могли измениться с прошлого входа) */
  currentUser(): Promise<User>;

  getBoards(): Promise<Board[]>;
  /** Подключиться. Если я подключён к другой плате, тот сеанс завершится (switchedFrom). */
  startSession(boardId: string): Promise<StartedSession>;
  releaseSession(boardId: string): Promise<void>;
  /** «Продлить сеанс» в окне неактивности: отсчёт 30 минут начинается заново */
  extendSession(boardId: string): Promise<SessionTiming>;
  /**
   * Сроки моего сеанса с сервера. Сеанса нет — ApiError('not_found') с причиной
   * (истекло время, администратор освободил плату, подключился к другой с другого устройства…).
   */
  sessionTiming(): Promise<SessionTiming & { boardId: string }>;
  notifyWhenFree(boardId: string): Promise<void>;

  /** Подписка на состояние стенда (связь, камера). Возвращает функцию отписки. */
  watchBoard(boardId: string, cb: (health: BoardHealth) => void): () => void;
  reconnectBoard(boardId: string): Promise<BoardHealth>;
  /** Видео с камеры стенда, пока к нему подключены. Возвращает функцию остановки. */
  openCamera(boardId: string, handlers: CameraHandlers): () => void;

  uploadFirmware(file: File): Promise<FirmwareRef>;
  /** Файлы, выбранные в этой вкладке (на сервере прошивки не хранятся) */
  recentFirmware(): Promise<FirmwareRef[]>;
  /** Запускает прошивку; строки лога приходят потоком. Возвращает функцию отмены. */
  flash(boardId: string, firmwareId: string, handlers: FlashHandlers): () => void;

  /** Панель администратора (роль admin) */
  admin: AdminApi;
}

// ---------- Панель администратора ----------

export interface AdminBoard {
  /** board_id бэкенда */
  id: number;
  /** id в интерфейсе («01») — как в списке плат */
  uiId: string;
  code: string;
  /** boards.is_enabled: включена администратором */
  enabled: boolean;
  /** Можно использовать: есть адрес агента и его ключ в hosts.json */
  configured: boolean;
  /** Почему плату нельзя использовать (например, агент не привязан — нет ключа) */
  configError?: string | null;
  agentUrl: string | null;
  /** Маркировка ПЛИС и её семейство */
  chip: string;
  family: string | null;
  /** Проверка связи board-worker проходит */
  available: boolean;
  failedChecks: number;
  lastCheckedAt: string | null;
  session: {
    id: number;
    user: Person;
    startedAt: string;
    /** Последняя прошивка или подтверждение «я здесь» */
    lastActivityAt: string;
    /** Жёсткий конец (подключение + 90 минут) */
    endsAt: string;
    /** Фактический конец, если ничего не делать */
    expiresAt: string;
  } | null;
  flash: { jobId: string; status: 'queued' | 'processing'; filename: string; createdAt: string } | null;
}

export interface AgentCheck {
  ok: boolean;
  latencyMs?: number;
  cables?: string[];
  /** ПЛИС, ответившие на опрос JTAG; null/undefined — агент не опрашивал (идёт прошивка, старая версия) */
  devices?: { id: string; name: string }[] | null;
  camera?: boolean | null;
  error: string | null;
}

export type EndReason =
  'released' | 'switched' | 'expired' | 'idle' | 'board_offline' | 'board_disabled' | 'board_deleted' | 'admin';

/** Один сеанс работы с платой */
export interface BoardVisit {
  id: number;
  boardId: number | null;
  boardCode: string;
  user: Person & { role: Role };
  startedAt: string;
  lastActivityAt: string;
  endedAt: string | null;
  endReason: EndReason | null;
  /** Почта того, кто завершил сеанс (администратор или сам пользователь) */
  endedBy: string | null;
  active: boolean;
  /** Длительность на момент ответа сервера */
  seconds: number;
  flashes: number;
}

export interface VisitFilter {
  userId?: number;
  boardId?: number;
  /** ISO, сеансы, попадающие в период хотя бы частью */
  from?: string;
  to?: string;
  active?: boolean;
  /** ФИО, почта или код платы */
  q?: string;
  limit?: number;
  offset?: number;
}

export interface VisitStats {
  user: Person & { role: Role };
  sessions: number;
  seconds: number;
  flashes: number;
  lastStartedAt: string;
  active: boolean;
}

export interface Account {
  id: number;
  login: string;
  role: Role;
  fullName: string;
  active: boolean;
  createdAt: string;
  lastLoginAt: string | null;
  /** Есть действующий вход */
  signedIn: boolean;
  /** Код платы, которая сейчас занята */
  boardCode: string | null;
}

export interface AdminApi {
  /** Все платы, включая отключённые */
  boards(): Promise<AdminBoard[]>;
  /** Включить или отключить плату; отключение завершает сеанс на ней */
  setEnabled(boardId: number, enabled: boolean): Promise<AdminBoard>;
  /** Поменять модель ПЛИС и (или) адрес агента; код платы не меняется — он связывает плату с ключом */
  updateBoard(boardId: number, changes: { chip?: string; url?: string }): Promise<AdminBoard>;
  deleteBoard(boardId: number): Promise<void>;
  /** Отключить все платы разом; возвращает, сколько сеансов завершено */
  disableAll(): Promise<{ disabled: number; sessionsEnded: number }>;
  enableAll(): Promise<{ enabled: number }>;
  /** Завершить сеанс того, кто занимает плату */
  releaseBoard(boardId: number): Promise<AdminBoard>;
  /** Проверить связь с компьютером стенда прямо сейчас */
  checkBoard(boardId: number): Promise<AgentCheck>;
  abortFlash(boardId: number): Promise<void>;
  /** Видео с камеры стенда — тот же поток, что у студента, но без сеанса. Возвращает «остановить» */
  openCamera(boardId: number, handlers: CameraHandlers): () => void;
  /** Добавить стенд: сервер привязывает агента по коду с экрана стенда стенд — в базу, ключ — в hosts.json */
  /** chip — маркировка ПЛИС; пусто — чип по умолчанию на сервере */
  addBoard(code: string, url: string, pairCode: string, chip?: string): Promise<AdminBoard>;

  visits(filter: VisitFilter): Promise<{ items: BoardVisit[]; total: number }>;
  visitStats(filter: VisitFilter): Promise<VisitStats[]>;
}

export class ApiError extends Error {
  constructor(
    public readonly code: 'auth' | 'not_found' | 'board_taken' | 'board_offline' | 'conflict' | 'invalid',
    message: string,
  ) {
    super(message);
  }
}
