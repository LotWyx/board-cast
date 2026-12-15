import { useEffect } from 'react';
import { Link, useMatch } from 'react-router-dom';
import { ArrowRight, CircleHelp, LayoutGrid, ScrollText, X, type LucideIcon } from 'lucide-react';
import { BoardCastWordmark, TpuMark } from '../ui/Logo';
import { Button, IconButton } from '../ui/Button';
import { Avatar } from '../ui/Avatar';
import { Modal } from '../ui/Modal';
import { useCountdown } from '../../hooks/useCountdown';
import { formatDuration } from '../../lib/format';
import { sessionBackground, timerTextColor, timerTone } from '../../lib/session';
import { cn } from '../../lib/cn';
import type { Board, Session, User } from '../../api';

interface MobileMenuProps {
  open: boolean;
  user: User;
  session: Session | null;
  sessionBoard: Board | undefined;
  onBoardsList: boolean;
  onClose: () => void;
  onLogout: () => void;
  /** Показать обучение ещё раз */
  onShowTour: () => void;
}

export function MobileMenu({ open, user, session, sessionBoard, onBoardsList, onClose, onLogout, onShowTour }: MobileMenuProps) {
  // меню только для узких экранов: при расширении окна закрываем
  useEffect(() => {
    if (!open) return;
    const mq = window.matchMedia('(min-width: 1024px)');
    const onChange = () => mq.matches && onClose();
    mq.addEventListener('change', onChange);
    return () => mq.removeEventListener('change', onChange);
  }, [open, onClose]);

  return (
    <Modal
      open={open}
      onClose={onClose}
      label="Меню"
      closeOnBackdrop={false}
      className="m-0 h-dvh max-h-none w-full max-w-none bg-surface bg-[radial-gradient(60%_30%_at_100%_0%,rgb(40_190_70/0.14),transparent)] lg:hidden"
    >
      <div className="flex h-full flex-col gap-3 p-3 sm:p-4">
        <div className="flex items-center justify-between rounded-[24px] bg-white py-2 pl-4 pr-2 shadow-nav">
          <span className="flex items-center gap-3">
            <TpuMark />
            <BoardCastWordmark />
          </span>
          <IconButton label="Закрыть меню" tone="dark" onClick={onClose}>
            <X className="size-5" />
          </IconButton>
        </div>

        <nav aria-label="Мобильная навигация" className="flex flex-col gap-3">
          <Link
            to="/boards"
            onClick={onClose}
            aria-current={onBoardsList ? 'page' : undefined}
            className="focus-ring flex min-h-20 items-center gap-4 rounded-[24px] bg-white px-5 py-4 shadow-card transition-all duration-200 hover:bg-white/80 active:scale-[0.99]"
          >
            <span className="inline-flex size-12 items-center justify-center rounded-2xl bg-surface">
              <LayoutGrid className="size-5" />
            </span>
            <span className="flex-1 text-2xl font-bold tracking-[-0.01em]">Стенды</span>
            {onBoardsList && <span aria-hidden className="size-2.5 rounded-full bg-brand" />}
          </Link>

          {user.role === 'admin' && <MenuLink to="/journal" icon={ScrollText} label="Журнал" onClick={onClose} />}

          {session && <SessionLink session={session} board={sessionBoard} onClick={onClose} />}

          <button
            type="button"
            onClick={onShowTour}
            className="focus-ring flex min-h-20 cursor-pointer items-center gap-4 rounded-[24px] bg-white px-5 py-4 text-left shadow-card transition-all duration-200 hover:bg-white/80 active:scale-[0.99]"
          >
            <span className="inline-flex size-12 items-center justify-center rounded-2xl bg-surface">
              <CircleHelp className="size-5" />
            </span>
            <span className="flex-1 text-2xl font-bold tracking-[-0.01em]">Как пользоваться</span>
          </button>
        </nav>

        <div className="mt-auto flex items-center gap-3 rounded-[24px] bg-white p-3 shadow-card">
          <Avatar initials={user.initials} size="lg" />
          <span className="min-w-0 flex-1 truncate text-base font-semibold text-ink">{user.name}</span>
          <Button variant="muted" size="sm" onClick={onLogout}>
            Выйти
          </Button>
        </div>
      </div>
    </Modal>
  );
}

function MenuLink({ to, icon: Icon, label, onClick }: { to: string; icon: LucideIcon; label: string; onClick: () => void }) {
  const active = useMatch(to) !== null;
  return (
    <Link
      to={to}
      onClick={onClick}
      aria-current={active ? 'page' : undefined}
      className="focus-ring flex min-h-20 items-center gap-4 rounded-[24px] bg-white px-5 py-4 shadow-card transition-all duration-200 hover:bg-white/80 active:scale-[0.99]"
    >
      <span className="inline-flex size-12 items-center justify-center rounded-2xl bg-surface">
        <Icon className="size-5" />
      </span>
      <span className="flex-1 text-2xl font-bold tracking-[-0.01em]">{label}</span>
      {active && <span aria-hidden className="size-2.5 rounded-full bg-brand" />}
    </Link>
  );
}

function SessionLink({ session, board, onClick }: { session: Session; board: Board | undefined; onClick: () => void }) {
  const seconds = useCountdown(session.endsAt);
  const tone = timerTone(seconds, session.totalSeconds);
  return (
    <Link
      to={`/boards/${session.boardId}`}
      onClick={onClick}
      className={cn(
        'focus-ring group flex items-center gap-4 rounded-[24px] px-5 py-5 text-white shadow-dark transition-all duration-200 hover:brightness-110 active:scale-[0.99]',
        sessionBackground[tone],
      )}
    >
      <span className="flex flex-1 flex-col gap-1.5">
        <span className="flex items-center gap-2.5 text-2xl font-bold tracking-[-0.01em]">
          <span aria-hidden className="size-2.5 rounded-full bg-brand shadow-[0_0_0_4px_rgb(40_190_70/0.25)]" />
          {board?.name ?? `Стенд ${session.boardId}`}
        </span>
        <span
          className={cn(
            'font-mono text-base tabular-nums',
            timerTextColor[tone],
          )}
        >
          {formatDuration(seconds)}
        </span>
      </span>
      <span className="inline-flex size-12 items-center justify-center rounded-full bg-white/10 transition-all duration-200 group-hover:bg-white/20">
        <ArrowRight className="size-5" />
      </span>
    </Link>
  );
}
