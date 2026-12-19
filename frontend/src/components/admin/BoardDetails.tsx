import { useCallback, useEffect, useRef, useState, type ReactNode } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  Activity,
  Camera,
  CameraOff,
  ChevronRight,
  CircleCheck,
  History,
  Loader2,
  LogOut,
  MoreHorizontal,
  OctagonX,
  Pencil,
  Power,
  Plus,
  PowerOff,
  TriangleAlert,
  X,
} from 'lucide-react';
import { ApiError, api, type AdminBoard, type AgentCheck, type CameraHandlers } from '../../api';
import { VideoPanel } from '../stand/VideoPanel';
import { ago, clock } from '../../lib/admin';
import { cn } from '../../lib/cn';
import { formatDuration, plural } from '../../lib/format';
import { useNow } from '../../hooks/useNow';
import { useAdminBoards } from '../../hooks/useAdminBoards';
import { useBoards } from '../../hooks/useBoards';
import { IconButton } from '../ui/Button';
import { ConfirmDialog } from '../ui/ConfirmDialog';
import { AddBoardDialog } from './AddBoardDialog';
import { EditBoardDialog } from './EditBoardDialog';
import { useToast } from '../ui/Toast';

const flashLabel: Record<string, string> = { queued: 'ожидает прошивки', processing: 'выполняется прошивка' };

const errorText = (e: unknown) => (e instanceof ApiError ? e.message : 'Сервер не отвечает. Попробуйте позже.');

/** Общие действия со всеми стендами — кнопка «⋯» рядом с фильтром на странице «Стенды» */
export function BoardsBulkMenu() {
  const admin = useAdminBoards();
  const { reload: reloadBoards } = useBoards();
  const toast = useToast();
  const [open, setOpen] = useState(false);
  const [confirmAll, setConfirmAll] = useState(false);
  const [adding, setAdding] = useState(false);
  const rootRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const onPointer = (e: PointerEvent) => {
      if (!rootRef.current?.contains(e.target as Node)) setOpen(false);
    };
    const onKey = (e: KeyboardEvent) => e.key === 'Escape' && setOpen(false);
    document.addEventListener('pointerdown', onPointer);
    document.addEventListener('keydown', onKey);
    return () => {
      document.removeEventListener('pointerdown', onPointer);
      document.removeEventListener('keydown', onKey);
    };
  }, [open]);

  if (!admin) return null;
  const boards = admin.list;
  const enabledCount = boards.filter((b) => b.enabled).length;
  const activeSessions = boards.filter((b) => b.session).length;

  const refresh = async () => {
    await Promise.all([admin.reload(), reloadBoards()]);
  };

  const run = async (action: () => Promise<void>) => {
    setOpen(false);
    await action();
    await refresh();
  };

  const enableAll = () =>
    run(async () => {
      try {
        const { enabled } = await api.admin.enableAll();
        toast({ tone: 'success', title: enabled ? `Включено стендов: ${enabled}` : 'Все стенды уже включены' });
      } catch (e) {
        toast({ tone: 'error', title: 'Не удалось включить стенды', description: errorText(e) });
      }
    });

  const disableAll = async () => {
    setConfirmAll(false);
    await run(async () => {
      try {
        const { disabled, sessionsEnded } = await api.admin.disableAll();
        toast(
          disabled
            ? {
                tone: 'success',
                title: `Отключено стендов: ${disabled}`,
                description: sessionsEnded ? `Завершено сеансов: ${sessionsEnded}.` : 'Активных сеансов не было.',
              }
            : { tone: 'success', title: 'Все стенды уже отключены' },
        );
      } catch (e) {
        toast({ tone: 'error', title: 'Не удалось отключить стенды', description: errorText(e) });
      }
    });
  };

  return (
    <div ref={rootRef} className="relative shrink-0">
      <IconButton
        label="Действия со всеми стендами"
        tone="white"
        aria-haspopup="menu"
        aria-expanded={open}
        onClick={() => setOpen(!open)}
        className="size-[60px] shadow-card"
      >
        <MoreHorizontal className="size-5" />
      </IconButton>
      {open && (
        <div
          role="menu"
          aria-label="Действия со всеми стендами"
          className="absolute right-0 top-[72px] z-30 w-[340px] origin-top-right rounded-card bg-white p-2 text-ink shadow-pop ring-1 ring-ink/5 animate-[dialog-in_0.25s_cubic-bezier(0.22,1,0.36,1)_both]"
        >
          <ActionGroup>
            <ActionRow
              role="menuitem"
              icon={<Plus className="size-[18px]" />}
              onClick={() => {
                setOpen(false);
                setAdding(true);
              }}
            >
              Добавить стенд
            </ActionRow>
            {/* оба пункта всегда: если менять нечего, сообщение скажет, что все уже включены или отключены */}
            {boards.length > 0 && (
              <>
                <ActionRow role="menuitem" icon={<Power className="size-[18px]" />} onClick={() => void enableAll()}>
                  Включить все стенды
                </ActionRow>
                <ActionRow
                  role="menuitem"
                  icon={<PowerOff className="size-[18px]" />}
                  onClick={() => {
                    if (enabledCount === 0) return void disableAll();
                    setOpen(false);
                    setConfirmAll(true);
                  }}
                >
                  Отключить все стенды
                </ActionRow>
              </>
            )}
          </ActionGroup>
        </div>
      )}
      {adding && (
        <AddBoardDialog
          codes={boards.map((b) => b.code)}
          onClose={() => setAdding(false)}
          onAdded={(board) => {
            setAdding(false);
            toast({
              tone: 'success',
              title: `Стенд ${board.uiId} добавлен`,
              description: 'Станет доступен после первой проверки связи.',
            });
            void refresh();
          }}
        />
      )}
      <ConfirmDialog
        open={confirmAll}
        title="Отключить все стенды?"
        description={`Стенды перестанут отображаться у студентов до повторного включения.${
          activeSessions ? ` Будет завершено сеансов: ${activeSessions}.` : ''
        }`}
        confirmLabel="Отключить"
        onCancel={() => setConfirmAll(false)}
        onConfirm={disableAll}
      />
    </div>
  );
}

/** Всё о стенде и все действия с ним: панель у карточки (компьютер) или шторка снизу (телефон) */
export function BoardControls({ board, onClose }: { board: AdminBoard; onClose: () => void }) {
  const now = useNow();
  const toast = useToast();
  const admin = useAdminBoards()!;
  const { reload: reloadBoards } = useBoards();
  const [check, setCheck] = useState<AgentCheck | 'pending' | null>(null);
  const [camera, setCamera] = useState(false);
  const [confirm, setConfirm] = useState<'release' | 'abort' | 'disable' | null>(null);
  const [editing, setEditing] = useState(false);
  const navigate = useNavigate();
  const session = board.session;
  const name = session ? session.user.fullName || session.user.login : '';

  const refresh = async () => {
    await Promise.all([admin.reload(), reloadBoards()]);
  };

  const act = async (action: () => Promise<unknown>, success: string) => {
    try {
      await action();
      toast({ tone: 'success', title: success });
    } catch (e) {
      toast({ tone: 'error', title: 'Не удалось выполнить действие', description: errorText(e) });
    }
    await refresh();
  };

  const runCheck = async () => {
    setCheck('pending');
    try {
      setCheck(await api.admin.checkBoard(board.id));
      void refresh();
    } catch (e) {
      setCheck({ ok: false, error: errorText(e) });
    }
  };

  const setEnabled = (enabled: boolean) =>
    act(
      () => api.admin.setEnabled(board.id, enabled).then(admin.replace),
      enabled ? `Стенд ${board.uiId} включён` : `Стенд ${board.uiId} отключён`,
    );

  // доступность уже видна на карточке рядом — здесь только то, чего на ней нет: ошибка настройки и связь
  const linkNote = board.configError
    ? board.configError
    : board.failedChecks > 0
      ? `Не отвечает ${board.failedChecks} ${plural(board.failedChecks, 'проверку', 'проверки', 'проверок')} подряд`
      : board.lastCheckedAt
        ? `Связь проверена ${ago(board.lastCheckedAt, now)}`
        : null;
  const agentHost = board.agentUrl?.replace(/^https?:\/\//, '');

  return (
    <div className="flex flex-col gap-4">
      <div className="flex items-start gap-3">
        <div className="min-w-0 flex-1 pt-1">
          <h2 id={`board-controls-${board.id}`} className="text-2xl font-bold leading-none tracking-[-0.02em]">
            Стенд {board.uiId}
          </h2>
          {/* код платы и модель; доступность — на карточке */}
          <div className="mt-3 flex flex-wrap items-center gap-2">
            <span className="rounded-full bg-surface px-3 py-1 text-sm font-semibold text-ink">{board.code}</span>
            <span title={board.chip} className="rounded-full bg-surface px-3 py-1 text-sm font-semibold text-muted">
              {board.family ?? board.chip}
            </span>
          </div>
          {linkNote && (
            <p
              className={cn(
                'mt-2 text-sm',
                board.configError || board.failedChecks > 0 ? 'font-medium text-danger' : 'text-muted',
                check === 'pending' && 'animate-pulse',
              )}
            >
              {linkNote}
            </p>
          )}
        </div>
        <IconButton label="Закрыть" onClick={onClose} className="size-9">
          <X className="size-4" />
        </IconButton>
      </div>

      {/* результат ручной проверки — карточкой, как остальные блоки панели */}
      {check && check !== 'pending' && (
        <div className="flex items-start gap-3 rounded-panel bg-surface p-4 animate-[dialog-in_0.25s_cubic-bezier(0.22,1,0.36,1)_both]">
          <span
            className={cn(
              'grid size-10 shrink-0 place-items-center rounded-full',
              check.ok ? 'bg-brand/15 text-brand-text' : 'bg-danger-soft text-danger',
            )}
          >
            {check.ok ? <CircleCheck className="size-5" /> : <TriangleAlert className="size-5" />}
          </span>
          <div className="min-w-0 flex-1 pt-0.5">
            <p className="text-[15px] font-bold leading-5">
              {check.ok ? 'Связь со стендом есть' : check.latencyMs !== undefined ? 'Плата не готова' : 'Стенд не отвечает'}
            </p>
            <dl className="mt-1.5 space-y-0.5 text-sm leading-5">
              {check.ok ? (
                <>
                  <Line label="Программатор" value={check.cables?.join(', ') || 'не найден'} />
                  {check.devices && <Line label="ПЛИС" value={check.devices.map((d) => d.name).join(', ')} />}
                  <Line label="Камера" value={check.camera ? 'работает' : 'не найдена'} />
                  {check.latencyMs !== undefined && <Line label="Ответ" value={`${check.latencyMs} мс`} />}
                </>
              ) : (
                <>
                  <dd className="text-muted">{(check.error ?? 'Агент не отвечает').replace(/\.?$/, '.')}</dd>
                  {!!check.cables?.length && <Line label="Программатор" value={check.cables.join(', ')} />}
                  {agentHost && <Line label="Адрес агента" value={agentHost} />}
                </>
              )}
            </dl>
          </div>
          <IconButton label="Скрыть результат" onClick={() => setCheck(null)} className="-mr-1 -mt-1 size-8 bg-transparent">
            <X className="size-4" />
          </IconButton>
        </div>
      )}

      {/* сеанс — только если кто-то работает */}
      {session && (
        <div className="rounded-panel bg-surface p-4">
          <p className="truncate text-[15px] font-bold leading-5">{name}</p>
          <p className="truncate text-[13px] text-muted">{session.user.login}</p>
          <dl className="mt-3 grid grid-cols-2 gap-x-4 gap-y-2 text-sm">
            <Stat label="Начало" value={clock(session.startedAt)} />
            <Stat label="Длительность" value={formatDuration((now - Date.parse(session.startedAt)) / 1000)} mono />
            <Stat label="Активность" value={ago(session.lastActivityAt, now)} />
            <Stat label={session.expiresAt < session.endsAt ? 'Отключение' : 'Окончание'} value={clock(session.expiresAt)} />
          </dl>
          {board.flash && (
            <p className="mt-3 flex items-center gap-2 border-t border-ink/[0.07] pt-3 text-sm">
              <Loader2 className="size-4 shrink-0 animate-spin text-muted" aria-hidden />
              <span className="truncate font-semibold">{board.flash.filename}</span>
              <span className="shrink-0 text-muted">{flashLabel[board.flash.status] ?? board.flash.status}</span>
            </p>
          )}
        </div>
      )}

      {/* один список: сначала «посмотреть» (ничего не меняет), затем «вмешаться» */}
      <ActionGroup>
        <ActionRow
          icon={check === 'pending' ? <Loader2 className="size-[18px] animate-spin" /> : <Activity className="size-[18px]" />}
          onClick={runCheck}
          disabled={check === 'pending' || !board.configured}
        >
          Проверить связь
        </ActionRow>
        <ActionRow
          icon={camera ? <CameraOff className="size-[18px]" /> : <Camera className="size-[18px]" />}
          onClick={() => setCamera(!camera)}
          disabled={!board.configured}
          pressed={camera}
        >
          {camera ? 'Скрыть камеру' : 'Показать камеру'}
        </ActionRow>
        {camera && (
          <div className="px-3 pb-3">
            <AdminCamera boardId={board.id} />
          </div>
        )}
        {/* дальше — «вмешаться»: влияет на студента или стенд */}
        {board.flash && (
          <ActionRow icon={<OctagonX className="size-[18px]" />} onClick={() => setConfirm('abort')}>
            Прервать прошивку
          </ActionRow>
        )}
        {session && (
          <ActionRow icon={<LogOut className="size-[18px]" />} onClick={() => setConfirm('release')}>
            Освободить плату
          </ActionRow>
        )}
        {board.enabled ? (
          <ActionRow
            icon={<PowerOff className="size-[18px]" />}
            onClick={() => (session ? setConfirm('disable') : void setEnabled(false))}
          >
            Отключить стенд
          </ActionRow>
        ) : (
          <ActionRow icon={<Power className="size-[18px]" />} onClick={() => void setEnabled(true)}>
            Включить стенд
          </ActionRow>
        )}
        <ActionRow icon={<Pencil className="size-[18px]" />} onClick={() => setEditing(true)}>
          Изменить данные
        </ActionRow>
        {/* переход на другую страницу — последним */}
        <ActionRow icon={<History className="size-[18px]" />} onClick={() => navigate(`/journal?board=${board.id}`)} chevron>
          История подключений
        </ActionRow>
      </ActionGroup>

      {editing && (
        <EditBoardDialog
          board={board}
          onClose={() => setEditing(false)}
          onSaved={(saved) => {
            setEditing(false);
            admin.replace(saved);
            toast({ tone: 'success', title: `Стенд ${board.uiId} изменён` });
            void refresh();
          }}
        />
      )}
      <ConfirmDialog
        open={confirm === 'release'}
        title={`Освободить стенд ${board.uiId}?`}
        description={`Сеанс пользователя ${name} будет завершён. Текущая прошивка не прерывается: для этого предусмотрена отдельная кнопка.`}
        confirmLabel="Освободить"
        onCancel={() => setConfirm(null)}
        onConfirm={async () => {
          setConfirm(null);
          await act(() => api.admin.releaseBoard(board.id).then(admin.replace), `Стенд ${board.uiId} освобождён`);
        }}
      />
      <ConfirmDialog
        open={confirm === 'abort'}
        title="Прервать прошивку?"
        description={`Файл ${board.flash?.filename ?? ''} не будет записан в плату. Задание получит статус «Прервана».`}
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
        description={`Стенд перестанет отображаться у студентов. Сеанс пользователя ${name} будет завершён немедленно.`}
        confirmLabel="Отключить"
        onCancel={() => setConfirm(null)}
        onConfirm={async () => {
          setConfirm(null);
          await setEnabled(false);
        }}
      />
    </div>
  );
}

/** Группа действий: серая подложка, строки разделены тонкой линией */
function ActionGroup({ children }: { children: ReactNode }) {
  return <div className="divide-y divide-ink/[0.06] overflow-hidden rounded-panel bg-surface">{children}</div>;
}

function ActionRow({
  icon,
  hint,
  pressed,
  role,
  chevron,
  disabled,
  onClick,
  children,
}: {
  icon: ReactNode;
  hint?: ReactNode;
  pressed?: boolean;
  role?: 'menuitem';
  /** «›» справа — пункт ведёт на другую страницу */
  chevron?: boolean;
  disabled?: boolean;
  onClick: () => void;
  children: ReactNode;
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      disabled={disabled}
      aria-pressed={pressed}
      role={role}
      className={cn(
        'focus-ring flex min-h-12 w-full cursor-pointer items-center gap-3 px-4 text-left text-[15px] font-semibold transition-colors hover:bg-surface-strong',
        'disabled:pointer-events-none disabled:opacity-45',
        'text-ink',
      )}
    >
      <span className="shrink-0 text-muted">{icon}</span>
      <span className="flex-1 py-3 leading-5">{children}</span>
      {hint && <span className="shrink-0 text-[13px] font-medium text-muted">{hint}</span>}
      {chevron && <ChevronRight className="size-[18px] shrink-0 text-muted" aria-hidden />}
    </button>
  );
}

function Line({ label, value }: { label: string; value: string }) {
  // переносим только по пробелам: «USB-Blaster [USB-0]» не рвётся на дефисе
  return (
    <div>
      <dt className="inline text-muted">{label}: </dt>
      <dd className="inline font-semibold">
        {value.split(' ').map((word, i) => (
          <span key={i} className="whitespace-nowrap">
            {i > 0 && ' '}
            {word}
          </span>
        ))}
      </dd>
    </div>
  );
}

function Stat({ label, value, mono }: { label: string; value: string; mono?: boolean }) {
  return (
    <div>
      <dt className="text-sm text-muted">{label}</dt>
      <dd className={cn('font-semibold', mono && 'tabular-nums')}>{value}</dd>
    </div>
  );
}

/** Видео с камеры стенда — тот же поток и подстройка качества, что у студента */
function AdminCamera({ boardId }: { boardId: number }) {
  const open = useCallback((handlers: CameraHandlers) => api.admin.openCamera(boardId, handlers), [boardId]);
  return <VideoPanel boardId={String(boardId)} open={open} variant="admin" />;
}
