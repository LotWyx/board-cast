import { useCallback, useEffect, useState } from 'react';
import { Activity, Camera, CameraOff, DatabaseZap, Loader2, LogOut, OctagonX, Pencil, Power, PowerOff, Trash2 } from 'lucide-react';
import { ApiError, api, type AdminBoard, type AgentCheck } from '../../api';
import { ago, boardState, BOARD_STATE_LABEL, clock, type BoardState } from '../../lib/admin';
import { cn } from '../../lib/cn';
import { formatDuration } from '../../lib/format';
import { useNow } from '../../hooks/useNow';
import { Pill, type PillTone } from '../ui/Pill';
import { Button } from '../ui/Button';
import { ConfirmDialog } from '../ui/ConfirmDialog';
import { Modal } from '../ui/Modal';
import { TextField } from '../ui/TextField';
import { useToast } from '../ui/Toast';

const POLL_MS = 5000;
const CAMERA_MS = 1500;

const stateTone: Record<BoardState, PillTone> = {
  disabled: 'muted',
  unconfigured: 'muted',
  offline: 'danger',
  busy: 'ink',
  free: 'brand',
};

const flashLabel: Record<string, string> = { queued: 'в очереди', processing: 'прошивается' };

/** Платы: кто работает и сколько, связь, камера; освободить, прервать, включить/отключить, переименовать, удалить */
export function BoardsAdmin() {
  const [boards, setBoards] = useState<AdminBoard[] | null>(null);
  const [error, setError] = useState(false);
  const [confirmAll, setConfirmAll] = useState(false);
  const toast = useToast();

  const load = useCallback(async () => {
    try {
      setBoards(await api.admin.boards());
      setError(false);
    } catch {
      setError(true);
    }
  }, []);

  useEffect(() => {
    void load();
    const id = window.setInterval(() => void load(), POLL_MS);
    return () => window.clearInterval(id);
  }, [load]);

  const replace = (next: AdminBoard) => setBoards((list) => list && list.map((b) => (b.id === next.id ? next : b)));

  const disableAll = async () => {
    try {
      const { disabled, sessionsEnded } = await api.admin.disableAll();
      toast({
        tone: 'success',
        title: `Отключено плат: ${disabled}`,
        description: sessionsEnded ? `Завершено сеансов: ${sessionsEnded}.` : 'Активных сеансов не было.',
      });
    } catch (e) {
      toast({ tone: 'error', title: 'Не удалось отключить платы', description: e instanceof ApiError ? e.message : undefined });
    }
    setConfirmAll(false);
    void load();
  };

  const enableAll = async () => {
    try {
      const { enabled } = await api.admin.enableAll();
      toast({ tone: 'success', title: enabled ? `Включено плат: ${enabled}` : 'Все платы уже включены' });
    } catch (e) {
      toast({ tone: 'error', title: 'Не удалось включить платы', description: e instanceof ApiError ? e.message : undefined });
    }
    void load();
  };

  const sync = async () => {
    try {
      const { configured, added } = await api.admin.syncBoards();
      toast({
        tone: added.length ? 'success' : 'info',
        title: added.length ? `Добавлено стендов: ${added.length}` : 'Новых стендов нет',
        description: `В hosts.json описано ${configured.length}. Доступными они станут после проверки связи.`,
      });
      void load();
    } catch (e) {
      toast({ tone: 'error', title: 'Не удалось добавить стенды', description: e instanceof ApiError ? e.message : undefined });
    }
  };

  if (!boards) {
    return error ? (
      <p className="py-10 text-center text-base text-muted">Не удалось загрузить стенды</p>
    ) : (
      <div aria-busy className="grid gap-4 lg:grid-cols-2 2xl:grid-cols-3">
        {[0, 1, 2].map((i) => (
          <div key={i} className="h-72 animate-pulse rounded-card bg-white/70" />
        ))}
      </div>
    );
  }

  const counts = boards.reduce<Record<BoardState, number>>(
    (acc, b) => ({ ...acc, [boardState(b)]: acc[boardState(b)] + 1 }),
    { free: 0, busy: 0, offline: 0, disabled: 0, unconfigured: 0 },
  );
  const activeSessions = boards.filter((b) => b.session).length;

  return (
    <div className="flex flex-col gap-5">
      <div className="flex flex-wrap items-center gap-2">
        {(['busy', 'free', 'offline', 'disabled', 'unconfigured'] as BoardState[])
          .filter((s) => counts[s] > 0 || s === 'busy' || s === 'free')
          .map((s) => (
            <Pill key={s} tone={stateTone[s]} className="px-3.5 py-2 text-[15px]">
              {BOARD_STATE_LABEL[s]}: {counts[s]}
            </Pill>
          ))}
        <span className="flex-1" />
        {error && <span className="text-sm font-medium text-danger">Нет связи с сервером, данные могут быть устаревшими</span>}
        <Button variant="outline" size="sm" onClick={sync} leftIcon={<DatabaseZap className="size-[18px]" />}>
          Добавить из hosts.json
        </Button>
        {counts.disabled > 0 && (
          <Button variant="outline" size="sm" onClick={enableAll} leftIcon={<Power className="size-[18px]" />}>
            Включить все
          </Button>
        )}
        <Button variant="dark" size="sm" onClick={() => setConfirmAll(true)} disabled={counts.disabled === boards.length}
          leftIcon={<PowerOff className="size-[18px]" />}>
          Отключить все
        </Button>
      </div>
      <ConfirmDialog
        open={confirmAll}
        title="Отключить все платы?"
        description={`Студенты перестанут видеть платы и не смогут подключиться, пока вы их не включите.${
          activeSessions ? ` Сеансов будет завершено: ${activeSessions}.` : ''
        }`}
        confirmLabel="Отключить все"
        onCancel={() => setConfirmAll(false)}
        onConfirm={disableAll}
      />
      {boards.length === 0 ? (
        <p className="py-10 text-center text-base text-muted">
          Стендов в базе нет. Опишите их в hosts.json и нажмите «Добавить из hosts.json».
        </p>
      ) : (
        <ul className="grid gap-4 lg:grid-cols-2 2xl:grid-cols-3">
          {boards.map((b) => (
            <BoardAdminCard key={b.id} board={b} onChange={replace} reload={load} />
          ))}
        </ul>
      )}
    </div>
  );
}

function BoardAdminCard({ board, onChange, reload }: { board: AdminBoard; onChange: (b: AdminBoard) => void; reload: () => Promise<void> }) {
  const now = useNow();
  const toast = useToast();
  const state = boardState(board);
  const [check, setCheck] = useState<AgentCheck | 'pending' | null>(null);
  const [camera, setCamera] = useState(false);
  const [confirm, setConfirm] = useState<'release' | 'abort' | 'disable' | 'delete' | null>(null);
  const [renameOpen, setRenameOpen] = useState(false);
  const session = board.session;
  const name = session ? session.user.fullName || session.user.login : '';

  const runCheck = async () => {
    setCheck('pending');
    try {
      setCheck(await api.admin.checkBoard(board.id));
      void reload();
    } catch (e) {
      setCheck({ ok: false, error: e instanceof ApiError ? e.message : 'Сервер не ответил' });
    }
  };

  const setEnabled = (enabled: boolean) =>
    act(
      () => api.admin.setEnabled(board.id, enabled).then(onChange),
      enabled ? `Стенд ${board.uiId} включён` : `Стенд ${board.uiId} отключён`,
    );

  const act = async (action: () => Promise<unknown>, success: string) => {
    try {
      await action();
      toast({ tone: 'success', title: success });
      await reload();
    } catch (e) {
      toast({ tone: 'error', title: 'Не получилось', description: e instanceof ApiError ? e.message : 'Сервер не ответил' });
    }
  };

  return (
    <li className="flex flex-col gap-4 rounded-card bg-white p-5 shadow-card sm:p-6">
      <div className="flex items-start gap-3">
        <div className="min-w-0 flex-1">
          <h3 className="text-[26px] font-bold leading-none tracking-[-0.02em]">Стенд {board.uiId}</h3>
          <p className="mt-1.5 truncate font-mono text-sm text-muted" title={board.agentUrl ?? undefined}>
            {board.code}
            {board.agentUrl && ` · ${board.agentUrl.replace(/^https?:\/\//, '')}`}
          </p>
        </div>
        <Pill tone={stateTone[state]}>{BOARD_STATE_LABEL[state]}</Pill>
      </div>

      {session ? (
        <div className="rounded-panel bg-surface p-4">
          <p className="text-lg font-bold leading-6">{name}</p>
          <p className="text-sm text-muted">{session.user.login}</p>
          <dl className="mt-3 grid grid-cols-2 gap-x-4 gap-y-2.5 text-[15px]">
            <Stat label="Подключился" value={clock(session.startedAt)} />
            <Stat label="Работает" value={formatDuration((now - Date.parse(session.startedAt)) / 1000)} mono />
            <Stat label="Последнее действие" value={ago(session.lastActivityAt, now)} />
            <Stat
              label={session.expiresAt < session.endsAt ? 'Отключится без действий' : 'Сеанс до'}
              value={clock(session.expiresAt)}
            />
          </dl>
        </div>
      ) : (
        <p className="rounded-panel bg-surface px-4 py-5 text-[15px] text-muted">
          {state === 'disabled' ? 'Студенты не видят плату, пока она отключена' : 'Никто не работает'}
        </p>
      )}

      {board.flash && (
        <p className="flex items-center gap-2 text-[15px]">
          <Loader2 className="size-4 animate-spin text-muted" aria-hidden />
          <span className="truncate font-semibold">{board.flash.filename}</span>
          <span className="text-muted">— {flashLabel[board.flash.status] ?? board.flash.status}</span>
        </p>
      )}

      <p className="text-sm text-muted">
        {board.lastCheckedAt ? `Фоновая проверка связи ${ago(board.lastCheckedAt, now)}` : 'Фоновой проверки связи ещё не было'}
        {board.failedChecks > 0 && ` · неудач подряд: ${board.failedChecks}`}
      </p>

      {check && <CheckResult check={check} />}
      {camera && <CameraView boardId={board.id} />}

      <div className="mt-auto flex flex-wrap gap-2 border-t border-ink/[0.07] pt-4">
        <Button variant="outline" size="sm" onClick={runCheck} disabled={check === 'pending' || !board.configured}
          leftIcon={check === 'pending' ? <Loader2 className="size-4 animate-spin" /> : <Activity className="size-4" />}>
          Проверить связь
        </Button>
        <Button variant="outline" size="sm" onClick={() => setCamera(!camera)} disabled={!board.configured}
          aria-pressed={camera} leftIcon={camera ? <CameraOff className="size-4" /> : <Camera className="size-4" />}>
          {camera ? 'Скрыть камеру' : 'Камера'}
        </Button>
        {board.flash && (
          <Button variant="outline" size="sm" onClick={() => setConfirm('abort')} leftIcon={<OctagonX className="size-4" />}>
            Прервать прошивку
          </Button>
        )}
        {session && (
          <Button variant="dark" size="sm" onClick={() => setConfirm('release')} leftIcon={<LogOut className="size-4" />}>
            Освободить
          </Button>
        )}
        {board.enabled ? (
          <Button variant="muted" size="sm" onClick={() => (session ? setConfirm('disable') : void setEnabled(false))}
            leftIcon={<PowerOff className="size-4" />}>
            Отключить
          </Button>
        ) : (
          <Button size="sm" onClick={() => void setEnabled(true)} leftIcon={<Power className="size-4" />}>
            Включить
          </Button>
        )}
        <Button variant="muted" size="sm" onClick={() => setRenameOpen(true)} leftIcon={<Pencil className="size-4" />}>
          Переименовать
        </Button>
        <Button variant="muted" size="sm" onClick={() => setConfirm('delete')} leftIcon={<Trash2 className="size-4" />}>
          Удалить
        </Button>
      </div>

      <ConfirmDialog
        open={confirm === 'release'}
        title={`Освободить стенд ${board.uiId}?`}
        description={`${name} потеряет доступ к плате. Идущая прошивка не прерывается — для этого есть отдельная кнопка.`}
        confirmLabel="Освободить"
        onCancel={() => setConfirm(null)}
        onConfirm={async () => {
          setConfirm(null);
          await act(() => api.admin.releaseBoard(board.id).then(onChange), `Стенд ${board.uiId} освобождён`);
        }}
      />
      <ConfirmDialog
        open={confirm === 'abort'}
        title="Прервать прошивку?"
        description={`Файл ${board.flash?.filename ?? ''} не будет записан в плату, работа получит статус «Прервана».`}
        confirmLabel="Прервать"
        onCancel={() => setConfirm(null)}
        onConfirm={async () => {
          setConfirm(null);
          await act(() => api.admin.abortFlash(board.id), 'Прошивка прервана');
        }}
      />
      <ConfirmDialog
        open={confirm === 'disable'}
        title={`Отключить стенд ${board.uiId}?`}
        description={`Студенты перестанут видеть плату. Сеанс ${name} завершится сразу.`}
        confirmLabel="Отключить"
        onCancel={() => setConfirm(null)}
        onConfirm={async () => {
          setConfirm(null);
          await setEnabled(false);
        }}
      />
      <ConfirmDialog
        open={confirm === 'delete'}
        title={`Удалить стенд ${board.uiId}?`}
        description={`Плата ${board.code} пропадёт из списка${session ? `, сеанс ${name} завершится` : ''}. Журнал подключений сохранится. Вернуть её можно кнопкой «Добавить из hosts.json».`}
        confirmLabel="Удалить"
        onCancel={() => setConfirm(null)}
        onConfirm={async () => {
          setConfirm(null);
          await act(() => api.admin.deleteBoard(board.id), `Стенд ${board.uiId} удалён`);
        }}
      />
      {renameOpen && (
        <RenameDialog
          board={board}
          onClose={() => setRenameOpen(false)}
          onDone={(next) => {
            onChange(next);
            setRenameOpen(false);
            toast({ tone: 'success', title: `Стенд ${board.uiId} теперь ${next.code}` });
          }}
        />
      )}
    </li>
  );
}

function Stat({ label, value, mono }: { label: string; value: string; mono?: boolean }) {
  return (
    <div>
      <dt className="text-sm text-muted">{label}</dt>
      <dd className={cn('font-semibold', mono && 'font-mono tabular-nums')}>{value}</dd>
    </div>
  );
}

function CheckResult({ check }: { check: AgentCheck | 'pending' }) {
  if (check === 'pending') return <p className="text-[15px] text-muted">Связываемся с компьютером стенда…</p>;
  if (!check.ok) {
    return (
      <p role="status" className="rounded-panel bg-danger-soft px-4 py-3 text-[15px] text-danger">
        {check.error ?? 'Нет связи'}
        {check.latencyMs !== undefined && ` · ${check.latencyMs} мс`}
      </p>
    );
  }
  return (
    <p role="status" className="rounded-panel bg-brand-soft px-4 py-3 text-[15px] text-brand-text">
      Связь есть · {check.latencyMs} мс · {check.cables?.join(', ') || 'кабель не найден'} ·{' '}
      {check.camera ? 'камера работает' : 'камеры нет'}
    </p>
  );
}

function CameraView({ boardId }: { boardId: number }) {
  const [frame, setFrame] = useState<string | null | undefined>(undefined);

  useEffect(() => {
    let alive = true;
    let timer: number | undefined;
    let current: string | null = null;
    const poll = async () => {
      const next = await api.admin.cameraFrame(boardId);
      if (!alive) {
        if (next) URL.revokeObjectURL(next);
        return;
      }
      if (current) URL.revokeObjectURL(current);
      current = next;
      setFrame(next);
      timer = window.setTimeout(poll, next ? CAMERA_MS : CAMERA_MS * 4);
    };
    void poll();
    return () => {
      alive = false;
      window.clearTimeout(timer);
      if (current) URL.revokeObjectURL(current);
    };
  }, [boardId]);

  return (
    <div className="flex aspect-[4/3] items-center justify-center overflow-hidden rounded-panel bg-ink text-[15px] text-white/70">
      {frame ? (
        <img src={frame} alt={`Стенд ${String(boardId).padStart(2, '0')}, кадр с камеры`} className="size-full object-cover" />
      ) : frame === null ? (
        'Камера не отдаёт кадры'
      ) : (
        <Loader2 className="size-6 animate-spin" aria-label="Загружаем кадр" />
      )}
    </div>
  );
}

function RenameDialog({ board, onClose, onDone }: { board: AdminBoard; onClose: () => void; onDone: (b: AdminBoard) => void }) {
  const [code, setCode] = useState(board.code);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const valid = /^[A-Za-z0-9_.-]+$/.test(code.trim());

  const save = async () => {
    setSaving(true);
    setError(null);
    try {
      onDone(await api.admin.renameBoard(board.id, code));
    } catch (e) {
      setError(e instanceof ApiError ? e.message : 'Сервер не ответил');
      setSaving(false);
    }
  };

  return (
    <Modal open onClose={onClose} labelledBy={`rename-${board.id}`} className="w-[min(520px,calc(100vw-24px))]">
      <form
        className="flex flex-col gap-5 rounded-card bg-white p-6 shadow-pop sm:p-8"
        onSubmit={(e) => {
          e.preventDefault();
          if (valid && !saving) void save();
        }}
      >
        <h2 id={`rename-${board.id}`} className="text-[28px] font-bold leading-tight tracking-[-0.02em]">
          Код стенда {board.uiId}
        </h2>
        <p className="text-base text-muted">
          По коду сервер находит компьютер стенда в hosts.json — после переименования поправьте запись там же,
          иначе плата станет «Нет в hosts.json».
        </p>
        <TextField label="Код платы" value={code} onChange={(e) => setCode(e.target.value)} maxLength={64}
          error={error ?? (valid ? undefined : 'Латиница, цифры, точка, дефис, подчёркивание')} />
        <div className="flex flex-wrap justify-end gap-2">
          <Button type="button" variant="outline" onClick={onClose} disabled={saving}>Отмена</Button>
          <Button type="submit" disabled={saving || !valid || code.trim() === board.code}>{saving ? 'Сохраняем…' : 'Сохранить'}</Button>
        </div>
      </form>
    </Modal>
  );
}
