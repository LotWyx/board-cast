/** Панель администратора поверх /admin/* бэкенда (backend/app/routes/admin.py). */
import { chipFamily, DEFAULT_CHIP } from '../lib/chips';
import { toEmail } from '../lib/email';
import { HttpError, request } from './client';
import { streamVideo } from './video';
import {
  ApiError,
  type AdminApi,
  type AdminBoard,
  type AgentCheck,
  type BoardVisit,
  type Person,
  type Role,
  type VisitFilter,
  type VisitStats,
} from './types';

interface PersonOut {
  user_id: number;
  login: string;
  full_name: string;
  role?: Role;
}

const toPerson = (u: PersonOut): Person => ({ id: u.user_id, login: toEmail(u.login), fullName: u.full_name });
const toRolePerson = (u: PersonOut) => ({ ...toPerson(u), role: u.role ?? 'student' });

interface AdminBoardOut {
  board_id: number;
  board_code: string;
  is_enabled: boolean;
  is_available: boolean;
  configured: boolean;
  config_error?: string | null;
  agent_url: string | null;
  chip?: string;
  family?: string | null;
  failed_checks: number;
  last_checked_at: string | null;
  session: {
    board_session_id: number;
    started_at: string;
    ends_at: string;
    expires_at: string;
    last_activity_at: string;
    user: PersonOut;
  } | null;
  flash: { job_id: string; status: 'queued' | 'processing'; filename: string; created_at: string } | null;
}

export function toAdminBoard(b: AdminBoardOut): AdminBoard {
  const s = b.session;
  return {
    id: b.board_id,
    uiId: String(b.board_id).padStart(2, '0'),
    code: b.board_code,
    enabled: b.is_enabled,
    configured: b.configured,
    configError: b.config_error ?? null,
    agentUrl: b.agent_url,
    chip: b.chip ?? DEFAULT_CHIP,
    family: b.family ?? chipFamily(b.chip ?? DEFAULT_CHIP),
    available: b.is_available,
    failedChecks: b.failed_checks,
    lastCheckedAt: b.last_checked_at,
    session: s && {
      id: s.board_session_id,
      user: toPerson(s.user),
      startedAt: s.started_at,
      lastActivityAt: s.last_activity_at,
      endsAt: s.ends_at,
      expiresAt: s.expires_at,
    },
    flash: b.flash && {
      jobId: b.flash.job_id,
      status: b.flash.status,
      filename: b.flash.filename,
      createdAt: b.flash.created_at,
    },
  };
}

interface VisitOut {
  log_id: number;
  board_id: number | null;
  board_code: string;
  user: PersonOut;
  started_at: string;
  last_activity_at: string;
  ended_at: string | null;
  end_reason: BoardVisit['endReason'];
  ended_by: string | null;
  active: boolean;
  seconds: number;
  flashes: number;
}

export const toVisit = (v: VisitOut): BoardVisit => ({
  id: v.log_id,
  boardId: v.board_id,
  boardCode: v.board_code,
  user: toRolePerson(v.user),
  startedAt: v.started_at,
  lastActivityAt: v.last_activity_at,
  endedAt: v.ended_at,
  endReason: v.end_reason,
  endedBy: v.ended_by && toEmail(v.ended_by),
  active: v.active,
  seconds: v.seconds,
  flashes: v.flashes,
});

function query(values: Record<string, unknown>): string {
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(values)) {
    if (value !== undefined && value !== null && value !== '') params.set(key, String(value));
  }
  const text = params.toString();
  return text ? `?${text}` : '';
}

const visitQuery = (f: VisitFilter) =>
  query({
    user_id: f.userId,
    board_id: f.boardId,
    date_from: f.from,
    date_to: f.to,
    active: f.active,
    q: f.q?.trim(),
    limit: f.limit,
    offset: f.offset,
  });

/** 409/404/422 бэкенда — понятные пользователю ошибки с его текстом */
async function call<T>(path: string, opts: Parameters<typeof request>[1] = {}): Promise<T> {
  try {
    return (await request<T>(path, opts)).data;
  } catch (e) {
    if (e instanceof HttpError && [404, 409, 422].includes(e.status)) {
      throw new ApiError(e.status === 404 ? 'not_found' : e.status === 409 ? 'conflict' : 'invalid', e.message);
    }
    throw e;
  }
}

const patchBoard = async (boardId: number, json: Record<string, unknown>) =>
  toAdminBoard(await call<AdminBoardOut>(`/admin/boards/${boardId}`, { method: 'PATCH', json }));

export const httpAdmin: AdminApi = {
  async boards() {
    return (await call<AdminBoardOut[]>('/admin/boards')).map(toAdminBoard);
  },

  setEnabled: (boardId, enabled) => patchBoard(boardId, { is_enabled: enabled }),

  updateBoard: (boardId, { chip, url }) => patchBoard(boardId, { chip, board_url: url }),

  async deleteBoard(boardId) {
    await call(`/admin/boards/${boardId}`, { method: 'DELETE' });
  },

  async disableAll() {
    const data = await call<{ disabled: number; sessions_ended: number }>('/admin/boards/disable-all', { method: 'POST' });
    return { disabled: data.disabled, sessionsEnded: data.sessions_ended };
  },

  async enableAll() {
    return call<{ enabled: number }>('/admin/boards/enable-all', { method: 'POST' });
  },

  async releaseBoard(boardId) {
    return toAdminBoard(await call<AdminBoardOut>(`/admin/boards/${boardId}/release`, { method: 'POST' }));
  },

  async checkBoard(boardId) {
    const data = await call<{
      ok: boolean;
      latency_ms?: number;
      cables?: string[];
      devices?: { id: string; name: string }[] | null;
      camera?: boolean | null;
      error: string | null;
    }>(`/admin/boards/${boardId}/check`, { method: 'POST' });
    const check: AgentCheck = {
      ok: data.ok,
      latencyMs: data.latency_ms,
      cables: data.cables,
      devices: data.devices,
      camera: data.camera,
      error: data.error,
    };
    return check;
  },

  async abortFlash(boardId) {
    await call(`/admin/boards/${boardId}/abort`, { method: 'POST' });
  },

  openCamera: (boardId, handlers) => streamVideo(`/admin/boards/${boardId}/video`, () => ({}), handlers),

  async addBoard(code, url, pairCode, chip) {
    return toAdminBoard(
      await call<AdminBoardOut>('/admin/boards', {
        method: 'POST',
        json: { board_code: code, board_url: url, pair_code: pairCode, chip: chip || null },
      }),
    );
  },

  async visits(filter) {
    const data = await call<{ items: VisitOut[]; total: number }>(`/admin/sessions${visitQuery(filter)}`);
    return { items: data.items.map(toVisit), total: data.total };
  },

  async visitStats(filter) {
    const data = await call<
      { user: PersonOut; sessions: number; seconds: number; flashes: number; last_started_at: string; active: boolean }[]
    >(`/admin/sessions/stats${visitQuery({ ...filter, limit: undefined, offset: undefined, active: undefined })}`);
    return data.map((s): VisitStats => ({
      user: toRolePerson(s.user),
      sessions: s.sessions,
      seconds: s.seconds,
      flashes: s.flashes,
      lastStartedAt: s.last_started_at,
      active: s.active,
    }));
  },
};
