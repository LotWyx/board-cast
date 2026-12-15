import { useState } from 'react';
import { Link, NavLink, useMatch } from 'react-router-dom';
import { LayoutGrid, LogOut, Menu, ShieldCheck } from 'lucide-react';
import { BoardCastWordmark, TpuLogo, TpuMark } from '../ui/Logo';
import { IconButton } from '../ui/Button';
import { Avatar } from '../ui/Avatar';
import { cn } from '../../lib/cn';
import { useScrolled } from '../../hooks/useScrolled';
import type { Board, Session, User } from '../../api';
import { SessionPill } from './SessionPill';
import { MobileMenu } from './MobileMenu';

interface NavbarProps {
  user: User;
  session: Session | null;
  sessionBoard: Board | undefined;
  onLogout: () => void;
}

export function Navbar({ user, session, sessionBoard, onLogout }: NavbarProps) {
  const [menuOpen, setMenuOpen] = useState(false);
  const scrolled = useScrolled();
  const onBoardsList = useMatch('/boards') !== null;
  const onAdmin = useMatch('/admin') !== null;
  const onSessionStand = useMatch(`/boards/${session?.boardId ?? '__none__'}`) !== null;

  const pill = (compact: boolean) =>
    session && (
      <SessionPill
        compact={compact}
        boardId={session.boardId}
        boardName={sessionBoard?.name ?? `Стенд ${session.boardId}`}
        endsAt={session.endsAt}
        active={onSessionStand}
      />
    );

  return (
    <>
      {/*
        Вверху страницы шапка — парящая карточка, как в макете.
        При прокрутке она «прилипает»: белый фон растягивается на всю ширину окна,
        а содержимое остаётся выровненным по сетке страницы.
        Шапка fixed, место под неё резервирует спейсер ниже — смена вида не сдвигает страницу.
      */}
      <header
        className={cn(
          'fixed inset-x-0 top-0 z-30 transition-[padding] duration-500 ease-[cubic-bezier(0.22,1,0.36,1)]',
          scrolled ? 'pt-0' : 'pt-3 sm:pt-4',
        )}
      >
        {/*
          Белая полоса на всю ширину проявляется отдельным слоем (только opacity — это анимируется
          плавно и на GPU). Панель при этом всегда белая: два белых слоя не дают серого «провала»
          посередине анимации, как было при одновременном исчезновении одного фона и появлении другого.
        */}
        <div
          aria-hidden
          className={cn(
            'absolute inset-0 border-b border-ink/5 bg-white shadow-[0_8px_24px_-18px_rgb(20_20_20/0.35)] transition-opacity duration-500 ease-[cubic-bezier(0.22,1,0.36,1)]',
            scrolled ? 'opacity-100' : 'opacity-0',
          )}
        />
        <div className="relative mx-auto max-w-[1440px] px-3 sm:px-6 lg:px-8">
          <nav
            aria-label="Основная навигация"
            className={cn(
              'flex h-[60px] items-center justify-between gap-3 bg-white pl-4 pr-2 transition-[border-radius,box-shadow] duration-500 ease-[cubic-bezier(0.22,1,0.36,1)] sm:pl-6 lg:h-16 lg:pr-2.5',
              scrolled ? 'rounded-none shadow-none' : 'rounded-[24px] shadow-nav',
            )}
          >
            <Link
              to="/boards"
              aria-label="BoardCast — к списку плат"
              className="focus-ring flex min-h-11 items-center gap-3 rounded-xl transition-opacity duration-200 hover:opacity-80"
            >
              <TpuLogo className="max-lg:hidden" />
              <TpuMark className="lg:hidden" />
              <span aria-hidden className="h-7 w-px bg-ink/10 max-lg:hidden" />
              <BoardCastWordmark />
            </Link>

            {/* Десктоп */}
            <div className="flex items-center gap-3 max-lg:hidden">
              <NavLink
                to="/boards"
                end
                className={cn(
                  'focus-ring inline-flex min-h-11 items-center gap-2.5 rounded-full px-5 text-base font-semibold text-ink transition-all duration-200 hover:bg-surface active:scale-[0.98]',
                  onBoardsList && 'bg-surface',
                )}
              >
                <LayoutGrid className="size-[18px]" />
                Платы
              </NavLink>
              {user.role === 'admin' && (
                <NavLink
                  to="/admin"
                  className={cn(
                    'focus-ring inline-flex min-h-11 items-center gap-2.5 rounded-full px-5 text-base font-semibold text-ink transition-all duration-200 hover:bg-surface active:scale-[0.98]',
                    onAdmin && 'bg-surface',
                  )}
                >
                  <ShieldCheck className="size-[18px]" />
                  Админ
                </NavLink>
              )}

              {pill(false)}

              <span aria-hidden className="mx-1 h-8 w-px bg-ink/10" />

              <div className="flex items-center gap-3">
                <Avatar initials={user.initials} />
                <span className="max-w-[180px] truncate text-base text-muted">{user.name}</span>
                <IconButton label="Выйти" onClick={onLogout}>
                  <LogOut className="size-[18px]" />
                </IconButton>
              </div>
            </div>

            {/* Мобайл / планшет */}
            <div className="flex items-center gap-2 lg:hidden">
              {pill(true)}
              <IconButton label="Открыть меню" aria-haspopup="dialog" aria-expanded={menuOpen} onClick={() => setMenuOpen(true)}>
                <Menu className="size-5" />
              </IconButton>
            </div>
          </nav>
        </div>
      </header>
      {/* резерв высоты под fixed-шапку в её исходном виде: отступ сверху + высота панели */}
      <div aria-hidden className="h-[72px] sm:h-[76px] lg:h-20" />

      <MobileMenu
        open={menuOpen}
        user={user}
        session={session}
        sessionBoard={sessionBoard}
        onBoardsList={onBoardsList}
        onClose={() => setMenuOpen(false)}
        onLogout={() => {
          setMenuOpen(false);
          onLogout();
        }}
      />
    </>
  );
}
