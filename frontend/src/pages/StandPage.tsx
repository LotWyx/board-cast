import { useEffect, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { ArrowRight, Clock, RotateCw, WifiOff } from 'lucide-react';
import { VideoPanel } from '../components/stand/VideoPanel';
import { SessionTimerCard } from '../components/stand/SessionTimerCard';
import { FirmwarePanel } from '../components/stand/FirmwarePanel';
import { ResultPanel } from '../components/stand/ResultPanel';
import { ConfirmDialog } from '../components/ui/ConfirmDialog';
import { EmptyState } from '../components/ui/EmptyState';
import { Button } from '../components/ui/Button';
import { TpuMark } from '../components/ui/Logo';
import { useToast } from '../components/ui/Toast';
import { useBoards } from '../hooks/useBoards';
import { useFlash } from '../session/FlashProvider';
import { PageFileDrop } from '../components/stand/PageFileDrop';
import { firstError } from '../lib/log';
import { validateFirmware } from '../lib/firmware';
import { useSession } from '../session/SessionProvider';
import { Tour } from '../components/onboarding/Tour';
import { STAND_TOUR } from '../components/onboarding/steps';
import { useStartSession } from '../session/useStartSession';
import { api, type Board, type BoardHealth, type Session } from '../api';
import { cn } from '../lib/cn';

const linkButton =
  'focus-ring inline-flex min-h-12 items-center justify-center gap-2.5 rounded-full px-6 text-base font-semibold transition-all duration-200 active:scale-[0.98]';
const primaryLink = cn(linkButton, 'bg-brand-gradient text-ink shadow-brand hover:brightness-105 hover:shadow-brand-hover');
const outlineLink = cn(linkButton, 'border border-ink/25 bg-white text-ink hover:border-ink');

/** /boards/:id — экран стенда. Без своего сеанса показывает одно из состояний-заглушек макета. */
export function StandPage() {
  const { id = '' } = useParams();
  const { boards, loading } = useBoards();
  const { session } = useSession();
  const { start, startingId, switchDialog } = useStartSession();
  const board = boards.find((b) => b.id === id);
  return (
    <>
      <StandScreen board={board} loading={loading} session={session} starting={startingId !== null} onStart={start} />
      {switchDialog}
    </>
  );
}

interface StandScreenProps {
  board: Board | undefined;
  loading: boolean;
  session: Session | null;
  starting: boolean;
  onStart: (board: Board) => void;
}

function StandScreen({ board, loading, session, starting, onStart }: StandScreenProps) {
  if (loading) return <div aria-busy className="h-[560px] animate-pulse rounded-card bg-white/70" />;

  // Экран 12 — «Плата не выбрана»
  if (!board) {
    return (
      <EmptyState
        iconTone="none"
        icon={<TpuMark className="size-16" />}
        title="Стенд не найден"
        description="Выберите стенд из списка."
        action={
          <Link to="/boards" className={primaryLink}>
            Выбрать стенд <ArrowRight className="size-[18px]" />
          </Link>
        }
      />
    );
  }

  if (session?.boardId === board.id) return <ActiveStand board={board} session={session} />;

  if (session && board.status === 'free') {
    return (
      <EmptyState
        icon={<Clock className="size-6" />}
        title={`У вас открыт сеанс со стендом ${session.boardId}`}
        description={`Одновременно можно работать только с одной платой. При переходе на ${board.name.toLowerCase()} текущий сеанс будет завершён.`}
        action={
          <>
            <Link to={`/boards/${session.boardId}`} className={outlineLink}>
              Вернуться к своему стенду
            </Link>
            <Button onClick={() => onStart(board)} disabled={starting} rightIcon={<ArrowRight className="size-[18px]" />}>
              {starting ? 'Подключение…' : 'Перейти на стенд'}
            </Button>
          </>
        }
      />
    );
  }

  if (board.mine) {
    return (
      <EmptyState
        iconTone="amber"
        icon={<Clock className="size-6" />}
        title="Сеанс открыт на другом устройстве"
        description="Продолжите работу на том устройстве или завершите сеанс на нём."
        action={
          <Link to="/boards" className={primaryLink}>
            К списку стендов
          </Link>
        }
      />
    );
  }

  // Экран 08 — «Занята другим»
  if (board.status === 'busy') {
    return (
      <EmptyState
        iconTone="amber"
        icon={<Clock className="size-6" />}
        title={`${board.name} используется`}
        description={
          <>
            Ожидаемое время освобождения: <span className="font-semibold tabular-nums text-ink">{board.freeAt ?? '—'}</span>
          </>
        }
        action={
          <Link to="/boards" className={primaryLink}>
            Выбрать другой стенд
          </Link>
        }
      />
    );
  }

  if (board.status === 'disabled') {
    return (
      <EmptyState
        icon={<WifiOff className="size-6" />}
        title={`${board.name} отключён`}
        description="Плата отключена администратором. Подключение временно недоступно."
        action={
          <Link to="/boards" className={primaryLink}>
            Выбрать другой стенд
          </Link>
        }
      />
    );
  }

  // Экран 09 — «Стенд не в сети»
  if (board.status === 'offline') {
    return (
      <EmptyState
        variant="darkGreen"
        iconTone="glass"
        icon={<WifiOff className="size-6" />}
        title="Связь со стендом отсутствует"
        description="Прошивка и видеотрансляция временно недоступны."
        action={
          <Link to="/boards" className={cn(linkButton, 'border border-white/20 text-white hover:bg-white/10')}>
            Выбрать другой стенд
          </Link>
        }
      />
    );
  }

  if (board.cooldownUntil) {
    return (
      <EmptyState
        icon={<Clock className="size-6" />}
        title="Повторное подключение временно недоступно"
        description={
          <>
            Повторно подключиться к стенду можно через 20 минут после завершения сеанса. Стенд будет доступен вам с{' '}
            <span className="font-semibold tabular-nums text-ink">{board.cooldownUntil}</span>. Другие стенды доступны сразу.
          </>
        }
        action={
          <Link to="/boards" className={outlineLink}>
            Выбрать другой стенд
          </Link>
        }
      />
    );
  }

  return (
    <EmptyState
      iconTone="none"
      icon={<TpuMark className="size-16" />}
      title={`${board.name} доступен`}
      description={
        <>
          {board.family && `${board.family} · `}
          <span className="font-mono">{board.chip}</span>
        </>
      }
      action={
        <>
          <Link to="/boards" className={outlineLink}>
            К списку стендов
          </Link>
          <Button onClick={() => onStart(board)} disabled={starting} rightIcon={<ArrowRight className="size-[18px]" />}>
            {starting ? 'Подключение…' : 'Начать работу'}
          </Button>
        </>
      }
    />
  );
}

function ActiveStand({ board, session }: { board: Board; session: Session }) {
  const { releaseSession, user } = useSession();
  const { reload } = useBoards();
  const toast = useToast();
  const navigate = useNavigate();
  const flash = useFlash();
  const [health, setHealth] = useState<BoardHealth>({ online: true });
  const [confirmOpen, setConfirmOpen] = useState(false);
  const [reconnecting, setReconnecting] = useState(false);

  useEffect(() => api.watchBoard(board.id, setHealth), [board.id]);

  const release = async () => {
    await releaseSession(reload);
    setConfirmOpen(false);
    toast({
      tone: 'success',
      title: `${board.name} освобождён`,
      description: 'Сеанс завершён. Повторное подключение к этому стенду возможно через 20 минут.',
    });
    navigate('/boards');
  };

  const flashError = flash.status === 'error' ? firstError(flash.lines) : null;

  /** Прокрутить к логу; если передан номер строки — к ней, с короткой подсветкой */
  const showLog = (lineIndex?: number) => {
    const panel = document.getElementById('flash-result');
    const line = lineIndex === undefined ? null : panel?.querySelector<HTMLElement>(`[data-line="${lineIndex}"]`);
    if (line) {
      line.scrollIntoView({ behavior: 'smooth', block: 'center' });
      line.classList.add('bg-white/15');
      window.setTimeout(() => line.classList.remove('bg-white/15'), 1600);
    } else {
      panel?.scrollIntoView({ behavior: 'smooth', block: 'start' });
    }
  };

  /** Файл, брошенный на любое место страницы */
  const dropOnPage = (file: File) => {
    const err = validateFirmware(file);
    if (err) {
      toast({ tone: 'error', title: err });
      return;
    }
    void flash.upload(file).then((ok) => {
      if (!ok) toast({ tone: 'error', title: 'Не удалось загрузить файл. Повторите попытку.' });
    });
  };

  const reconnect = async () => {
    setReconnecting(true);
    try {
      await api.reconnectBoard(board.id);
    } catch {
      toast({ tone: 'error', title: 'Стенд не отвечает. Попробуйте позже.' });
    } finally {
      setReconnecting(false);
    }
  };

  return (
    <>
      <Tour id="stand" user={user?.login ?? ''} steps={STAND_TOUR} />
      <PageFileDrop enabled={health.online && flash.status !== 'flashing' && flash.status !== 'uploading'} onFile={dropOnPage} />
      <div className="flex flex-wrap items-center gap-3">
        <h1 className="mr-1 text-[40px] font-bold leading-none tracking-[-0.04em] sm:text-[52px]">{board.name}</h1>
      </div>

      <div className="mt-5 grid grid-cols-1 gap-3 sm:mt-7 sm:gap-5 lg:grid-cols-[minmax(0,1fr)_minmax(340px,440px)] lg:gap-6">
        <div data-tour="video" className="min-w-0 rounded-card lg:col-start-1 lg:row-start-1">
          {health.online ? (
            <VideoPanel boardId={board.id} />
          ) : (
            // Экран 09 — связь со стендом потеряна во время сеанса
            <EmptyState
              variant="darkGreen"
              iconTone="glass"
              icon={<WifiOff className="size-6" />}
              title="Связь со стендом отсутствует"
              description="Прошивка и видеотрансляция временно недоступны."
              className="aspect-video w-full sm:min-h-[220px]"
              action={
                <Button
                  variant="onDark"
                  onClick={reconnect}
                  disabled={reconnecting}
                  leftIcon={<RotateCw className={cn('size-[18px]', reconnecting && 'animate-spin')} />}
                >
                  {reconnecting ? 'Подключение…' : 'Подключиться повторно'}
                </Button>
              }
            />
          )}
        </div>

        {/* Правая колонка закреплена: таймер и прошивка видны, пока листаешь лог */}
        <aside className="flex flex-col gap-3 sm:gap-5 lg:sticky lg:top-24 lg:col-start-2 lg:row-span-2 lg:row-start-1 lg:gap-6 lg:self-start">
          <div data-tour="timer" className="rounded-card">
            <SessionTimerCard
              endsAt={session.endsAt}
              totalSeconds={session.totalSeconds}
              onRelease={() => setConfirmOpen(true)}
            />
          </div>
          <div data-tour="firmware" className="rounded-card">
            <FirmwarePanel
              status={flash.status}
              firmware={flash.firmware}
              recent={flash.recent}
              onUpload={flash.upload}
              onSelect={flash.select}
              onClear={flash.clear}
              onFlash={flash.flash}
              error={flashError}
              onShowLog={showLog}
              disabled={!health.online}
            />
          </div>
        </aside>

        <div data-tour="log" className="rounded-card lg:col-start-1 lg:row-start-2">
          <ResultPanel status={flash.status} progress={flash.progress} lines={flash.lines} boardId={board.id} />
        </div>
      </div>

      <ConfirmDialog
        open={confirmOpen}
        title={`Освободить ${board.name.toLowerCase()}?`}
        description={
          flash.status === 'flashing'
            ? 'Текущая прошивка будет прервана. Плата станет доступна другим пользователям.'
            : 'Сеанс будет завершён. Плата станет доступна другим пользователям.'
        }
        confirmLabel="Освободить"
        onCancel={() => setConfirmOpen(false)}
        onConfirm={release}
      />
    </>
  );
}
