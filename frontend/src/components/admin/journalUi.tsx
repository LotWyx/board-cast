import { useEffect, useRef, useState, type KeyboardEvent as ReactKeyboardEvent, type ReactNode } from 'react';
import { Check, ChevronDown, Search, X } from 'lucide-react';
import { cn } from '../../lib/cn';
import { IconButton } from '../ui/Button';

/** Общие элементы журнала — в стиле страницы «Стенды»: белые «пилюли» с тенью на сером фоне */

const pill =
  'h-[60px] rounded-full bg-white text-base font-semibold text-ink shadow-card outline-none transition-shadow duration-200';
const focus = 'focus-visible:shadow-[0_0_0_2px_var(--color-ink)]';

/** Выбор из списка — своё меню вместо системного: системное выглядит по-разному и выбивается из стиля */
export function ToolbarSelect({
  label,
  value,
  onChange,
  options,
  className,
}: {
  label: string;
  value: string;
  onChange: (value: string) => void;
  options: [string, string][];
  className?: string;
}) {
  const [open, setOpen] = useState(false);
  const rootRef = useRef<HTMLDivElement>(null);
  const current = options.find(([v]) => v === value)?.[1] ?? options[0]?.[1];

  useEffect(() => {
    if (!open) return;
    const onPointer = (e: PointerEvent) => {
      if (!rootRef.current?.contains(e.target as Node)) setOpen(false);
    };
    const onKey = (e: KeyboardEvent) => e.key === 'Escape' && setOpen(false);
    document.addEventListener('pointerdown', onPointer);
    document.addEventListener('keydown', onKey);
    // выбранный пункт — сразу в фокусе
    rootRef.current?.querySelector<HTMLButtonElement>('[aria-selected="true"]')?.focus();
    return () => {
      document.removeEventListener('pointerdown', onPointer);
      document.removeEventListener('keydown', onKey);
    };
  }, [open]);

  // стрелки ↑/↓ — по пунктам меню
  const onMenuKey = (e: ReactKeyboardEvent) => {
    if (e.key !== 'ArrowDown' && e.key !== 'ArrowUp') return;
    e.preventDefault();
    const items = [...(rootRef.current?.querySelectorAll<HTMLButtonElement>('[role="option"]') ?? [])];
    const at = items.indexOf(document.activeElement as HTMLButtonElement);
    items[(at + (e.key === 'ArrowDown' ? 1 : -1) + items.length) % items.length]?.focus();
  };

  return (
    <div ref={rootRef} className={cn('relative', className)}>
      <button
        type="button"
        aria-label={`${label}: ${current}`}
        aria-haspopup="listbox"
        aria-expanded={open}
        onClick={() => setOpen(!open)}
        className={cn(pill, focus, 'flex w-full cursor-pointer items-center gap-3 pl-6 pr-5 text-left')}
      >
        <span className="flex-1 truncate">{current}</span>
        <ChevronDown
          className={cn('size-5 shrink-0 text-muted transition-transform duration-300', open && 'rotate-180')}
          aria-hidden
        />
      </button>
      {open && (
        <div
          role="listbox"
          aria-label={label}
          onKeyDown={onMenuKey}
          className="absolute left-0 top-[68px] z-30 max-h-[min(360px,60dvh)] w-full min-w-[220px] origin-top overflow-y-auto rounded-card bg-white p-2 shadow-pop ring-1 ring-ink/5 animate-[dialog-in_0.2s_cubic-bezier(0.22,1,0.36,1)_both]"
        >
          {options.map(([v, text]) => (
            <button
              key={v}
              type="button"
              role="option"
              aria-selected={v === value}
              onClick={() => {
                onChange(v);
                setOpen(false);
              }}
              className={cn(
                'focus-ring flex min-h-11 w-full cursor-pointer items-center gap-3 rounded-[14px] px-4 text-left text-[15px] font-semibold text-ink transition-colors duration-200 hover:bg-surface focus-visible:bg-surface',
                v === value && 'bg-surface',
              )}
            >
              <span className="flex-1">{text}</span>
              {v === value && <Check className="size-[18px] shrink-0 text-brand-text" aria-hidden />}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

const NARROW = '(max-width: 639px)';

/** Экран телефона (уже sm) */
function useNarrow() {
  const [narrow, setNarrow] = useState(() => window.matchMedia(NARROW).matches);
  useEffect(() => {
    const mq = window.matchMedia(NARROW);
    const onChange = () => setNarrow(mq.matches);
    mq.addEventListener('change', onChange);
    return () => mq.removeEventListener('change', onChange);
  }, []);
  return narrow;
}

export function ToolbarSearch({
  value,
  onChange,
  placeholder,
  shortPlaceholder,
  className,
}: {
  value: string;
  onChange: (value: string) => void;
  placeholder: string;
  /** на телефоне длинная подсказка обрезается — показываем эту */
  shortPlaceholder?: string;
  className?: string;
}) {
  const narrow = useNarrow();
  return (
    <div className={cn('relative', className)}>
      <Search className="pointer-events-none absolute left-5 top-1/2 size-5 -translate-y-1/2 text-muted" aria-hidden />
      <input
        type="search"
        value={value}
        onChange={(e) => onChange(e.target.value)}
        placeholder={narrow && shortPlaceholder ? shortPlaceholder : placeholder}
        aria-label={placeholder}
        className={cn(pill, focus, 'w-full pl-13 pr-5 font-medium placeholder:font-medium placeholder:text-muted/70')}
      />
    </div>
  );
}

export function ToolbarIcon({
  label,
  onClick,
  disabled,
  children,
}: {
  label: string;
  onClick: () => void;
  disabled?: boolean;
  children: ReactNode;
}) {
  return (
    <IconButton
      label={label}
      tone="white"
      onClick={onClick}
      disabled={disabled}
      className="size-[60px] shadow-card disabled:opacity-50"
    >
      {children}
    </IconButton>
  );
}

export type DotTone = 'brand' | 'danger' | 'muted';

/** Статус — как плашка в панели стенда: серый фон, цветная точка */
export function Dot({ tone, children, className }: { tone: DotTone; children: ReactNode; className?: string }) {
  return (
    <span
      className={cn(
        'inline-flex items-center gap-1.5 whitespace-nowrap rounded-full bg-surface px-3 py-1 text-[13px] font-semibold',
        tone === 'brand' ? 'text-brand-text' : tone === 'danger' ? 'text-danger' : 'text-muted',
        className,
      )}
    >
      <span
        aria-hidden
        className={cn(
          'size-[7px] shrink-0 rounded-full',
          tone === 'brand' ? 'bg-brand' : tone === 'danger' ? 'bg-danger' : 'bg-muted/50',
        )}
      />
      {children}
    </span>
  );
}

/** Переключатель-фильтр внутри карточки: «Только активные», выбранный пользователь */
export function Chip({
  active,
  onClick,
  onClear,
  children,
}: {
  active?: boolean;
  onClick?: () => void;
  /** крестик — сбросить фильтр */
  onClear?: () => void;
  children: ReactNode;
}) {
  return (
    <button
      type="button"
      onClick={onClear ?? onClick}
      aria-pressed={onClear ? undefined : active}
      className={cn(
        'focus-ring inline-flex min-h-10 cursor-pointer items-center gap-2 rounded-full px-4 text-sm font-semibold transition-colors duration-200',
        active || onClear ? 'bg-ink text-white hover:bg-ink/85' : 'bg-surface text-ink hover:bg-surface-strong',
      )}
    >
      {children}
      {onClear && <X className="size-4" aria-label="Сбросить фильтр" />}
    </button>
  );
}

/** Метка роли рядом с почтой — вместо «· администратор» */
export function AdminMark() {
  return <span className="rounded-full bg-surface px-2 py-0.5 text-xs font-semibold text-muted">администратор</span>;
}

export const th = 'whitespace-nowrap px-4 pb-3 text-left text-[13px] font-semibold text-muted first:pl-2 last:pr-2';
export const td = 'px-4 py-4 align-top first:pl-2 last:pr-2';
export const row = 'border-t border-ink/[0.06] transition-colors duration-200 hover:bg-surface/60';

/** Низ карточки: сколько показано и «Показать ещё» */
export function MoreFooter({ shown, total, onMore }: { shown: number; total: number; onMore: () => void }) {
  return (
    <div className="mt-4 flex flex-wrap items-center justify-between gap-3 border-t border-ink/[0.06] pt-4">
      <span className="text-sm text-muted">
        Показано {shown} из {total}
      </span>
      {shown < total && (
        <button
          type="button"
          onClick={onMore}
          className="focus-ring min-h-10 cursor-pointer rounded-full bg-surface px-5 text-sm font-semibold text-ink transition-colors duration-200 hover:bg-surface-strong"
        >
          Показать ещё
        </button>
      )}
    </div>
  );
}

export function Empty({ children }: { children: ReactNode }) {
  return <p className="py-14 text-center text-base text-muted">{children}</p>;
}
