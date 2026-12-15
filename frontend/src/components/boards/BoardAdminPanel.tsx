import { useEffect, useLayoutEffect, useRef, useState, type TouchEvent } from 'react';
import { Loader2, Settings2 } from 'lucide-react';
import type { Board } from '../../api';
import { useAdminBoards } from '../../hooks/useAdminBoards';
import { BoardControls } from '../admin/BoardDetails';
import { Modal } from '../ui/Modal';
import { cn } from '../../lib/cn';

const DESKTOP = '(min-width: 640px)';
const PANEL_W = 400;
const GAP = 14;

function useDesktop() {
  const [desktop, setDesktop] = useState(() => window.matchMedia(DESKTOP).matches);
  useEffect(() => {
    const mq = window.matchMedia(DESKTOP);
    const onChange = () => setDesktop(mq.matches);
    mq.addEventListener('change', onChange);
    return () => mq.removeEventListener('change', onChange);
  }, []);
  return desktop;
}

/**
 * Управление стендом для администратора: значок настроек на карточке сразу открывает панель.
 * Компьютер — панель рядом с карточкой (справа, у крайних справа — слева) с «хвостиком» к ней.
 * Телефон — шторка снизу: рядом с карточкой места нет.
 */
export function BoardAdminPanel({ board, onOpenChange }: { board: Board; onOpenChange?: (open: boolean) => void }) {
  const admin = useAdminBoards();
  const desktop = useDesktop();
  const [open, setOpenState] = useState(false);
  const [side, setSide] = useState<'right' | 'left'>('right');
  const [cardW, setCardW] = useState(0);
  const rootRef = useRef<HTMLDivElement>(null);
  const panelRef = useRef<HTMLDivElement>(null);
  const dragStart = useRef<number | null>(null);
  const [drag, setDrag] = useState(0);

  const setOpen = (next: boolean) => {
    setOpenState(next);
    onOpenChange?.(next);
  };

  // с какой стороны карточки поместится панель
  const toggle = () => {
    if (!open) {
      const card = rootRef.current?.closest('article')?.getBoundingClientRect();
      if (card) {
        setSide(card.right + GAP + PANEL_W <= window.innerWidth - 12 ? 'right' : 'left');
        setCardW(card.width);
      }
    }
    setOpen(!open);
  };

  // панель целиком в поле зрения
  useLayoutEffect(() => {
    if (open && desktop) panelRef.current?.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
  }, [open, desktop]);

  // компьютер: закрыть кликом мимо и по Esc (если поверх не открыт диалог подтверждения)
  useEffect(() => {
    if (!open || !desktop) return;
    const onPointer = (e: PointerEvent) => {
      if (document.querySelector('dialog[open]')) return;
      if (!rootRef.current?.contains(e.target as Node)) setOpen(false);
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape' && !document.querySelector('dialog[open]')) setOpen(false);
    };
    document.addEventListener('pointerdown', onPointer);
    document.addEventListener('keydown', onKey);
    return () => {
      document.removeEventListener('pointerdown', onPointer);
      document.removeEventListener('keydown', onKey);
    };
  });

  if (!admin) return null;
  const data = admin.byUiId.get(board.id);

  const content = !admin.loaded ? (
    <p className="flex items-center gap-2 py-6 text-[15px] text-muted">
      <Loader2 className="size-4 animate-spin" /> Загрузка…
    </p>
  ) : data ? (
    <BoardControls key={data.id} board={data} onClose={() => setOpen(false)} />
  ) : (
    <p className="py-6 text-[15px] text-muted">Не удалось загрузить данные стенда.</p>
  );

  // телефон: шторку можно смахнуть вниз за «ручку»
  const onTouchStart = (e: TouchEvent) => {
    dragStart.current = e.touches[0].clientY;
  };
  const onTouchMove = (e: TouchEvent) => {
    if (dragStart.current !== null) setDrag(Math.max(0, e.touches[0].clientY - dragStart.current));
  };
  const onTouchEnd = () => {
    if (drag > 90) setOpen(false);
    dragStart.current = null;
    setDrag(0);
  };

  return (
    // телефон: в правом верхнем углу миниатюры (88 px, по центру карточки); с sm — в углу картинки
    <div ref={rootRef} className="absolute left-[64px] top-[calc(50%-38px)] sm:left-auto sm:right-5 sm:top-5">
      <button
        type="button"
        onClick={toggle}
        aria-label={`Управление стендом ${board.id}`}
        aria-haspopup="dialog"
        aria-expanded={open}
        className={cn(
          'focus-ring inline-flex size-7 cursor-pointer items-center justify-center rounded-full transition-all duration-200 active:scale-95 sm:size-8',
          'bg-white/90 text-ink shadow-[0_2px_8px_rgb(20_20_20/0.18)] hover:bg-white',
          open && 'bg-brand-light text-ink hover:bg-brand-light',
        )}
      >
        <Settings2 className={cn('size-4 transition-transform duration-300 sm:size-[18px]', open && 'rotate-90')} />
      </button>

      {open && desktop && (
        <div
          ref={panelRef}
          role="dialog"
          aria-labelledby={data ? `board-controls-${data.id}` : undefined}
          aria-label={data ? undefined : `Управление стендом ${board.id}`}
          // панель выравнивается по верху карточки; кнопка стоит на 20 px ниже её края
          className={cn(
            'absolute -top-5 z-20 rounded-card bg-white p-5 text-ink shadow-pop ring-1 ring-ink/5',
            side === 'right' ? 'origin-top-left' : 'origin-top-right',
            'animate-[dialog-in_0.25s_cubic-bezier(0.22,1,0.36,1)_both]',
          )}
          // кнопка стоит в 20 px от правого края карточки: справа — сразу за карточкой, слева — перед ней
          style={
            side === 'right'
              ? { width: PANEL_W, left: `calc(100% + 20px + ${GAP}px)` }
              : { width: PANEL_W, right: cardW - 20 + GAP }
          }
        >
          {/* «хвостик» к карточке */}
          <span
            aria-hidden
            className={cn(
              'absolute top-9 size-4 rotate-45 bg-white',
              side === 'right'
                ? '-left-2 shadow-[-2px_2px_3px_rgb(20_20_20/0.06)]'
                : '-right-2 shadow-[2px_-2px_3px_rgb(20_20_20/0.06)]',
            )}
          />
          <div className="relative">{content}</div>
        </div>
      )}

      {!desktop && (
        <Modal
          open={open}
          onClose={() => setOpen(false)}
          labelledBy={data ? `board-controls-${data.id}` : undefined}
          label={data ? undefined : `Управление стендом ${board.id}`}
          className={cn('m-0 mt-auto w-full max-w-none', '[&[open]]:animate-[sheet-in_0.35s_cubic-bezier(0.22,1,0.36,1)_both]')}
        >
          <div
            className="max-h-[88dvh] overflow-y-auto rounded-t-[28px] bg-white px-5 pb-[max(20px,env(safe-area-inset-bottom))] text-ink"
            style={{ transform: drag ? `translateY(${drag}px)` : undefined, transition: drag ? 'none' : 'transform 0.2s' }}
          >
            {/* «ручка»: потянуть вниз — закрыть */}
            <div
              className="sticky top-0 z-10 -mx-5 flex justify-center bg-white pb-3 pt-3"
              onTouchStart={onTouchStart}
              onTouchMove={onTouchMove}
              onTouchEnd={onTouchEnd}
            >
              <span aria-hidden className="h-1.5 w-10 rounded-full bg-ink/15" />
            </div>
            {content}
          </div>
        </Modal>
      )}
    </div>
  );
}
