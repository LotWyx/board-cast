import { useRef, type KeyboardEvent } from 'react';
import { cn } from '../../lib/cn';

export interface TabOption<T extends string> {
  value: T;
  label: string;
  /** Подпись покороче для телефона, если основная не помещается */
  shortLabel?: string;
  /** Число рядом с подписью, например количество плат */
  count?: number;
}

interface SegmentedTabsProps<T extends string> {
  options: TabOption<T>[];
  value: T;
  onChange: (value: T) => void;
  label: string;
  /** узкий вид на телефоне — для длинных подписей; с тремя вкладками и больше включается сам */
  compact?: boolean;
  className?: string;
}

export function SegmentedTabs<T extends string>({
  options,
  value,
  onChange,
  label,
  compact: compactProp,
  className,
}: SegmentedTabsProps<T>) {
  const refs = useRef<(HTMLButtonElement | null)[]>([]);
  // три вкладки и больше на телефоне не помещаются: меньше отступы, счётчики скрыты
  const compact = compactProp ?? options.length >= 3;

  // стрелки ←/→ переключают вкладки (паттерн WAI-ARIA Tabs)
  const onKeyDown = (e: KeyboardEvent, index: number) => {
    if (e.key !== 'ArrowRight' && e.key !== 'ArrowLeft') return;
    e.preventDefault();
    const dir = e.key === 'ArrowRight' ? 1 : -1;
    const next = (index + dir + options.length) % options.length;
    onChange(options[next].value);
    refs.current[next]?.focus();
  };

  return (
    <div
      role="tablist"
      aria-label={label}
      className={cn('relative grid auto-cols-fr grid-flow-col gap-1 rounded-full bg-white p-1.5 shadow-card', className)}
    >
      {/* чёрная «таблетка» выбранной вкладки: ширина одной колонки, сдвиг на номер вкладки */}
      <span
        aria-hidden
        className="pointer-events-none absolute inset-y-1.5 left-1.5 rounded-full bg-ink transition-transform duration-[400ms]"
        style={{
          width: `calc((100% - 12px - ${(options.length - 1) * 4}px) / ${options.length})`,
          transform: `translateX(calc(${Math.max(
            0,
            options.findIndex((o) => o.value === value),
          )} * (100% + 4px)))`,
        }}
      />
      {options.map((opt, i) => {
        const selected = opt.value === value;
        return (
          <button
            key={opt.value}
            ref={(el) => {
              refs.current[i] = el;
            }}
            type="button"
            role="tab"
            aria-selected={selected}
            tabIndex={selected ? 0 : -1}
            onClick={() => onChange(opt.value)}
            onKeyDown={(e) => onKeyDown(e, i)}
            className={cn(
              'focus-ring relative min-h-12 cursor-pointer rounded-full px-6 text-base font-semibold transition-colors duration-300 active:scale-[0.98]',
              'whitespace-nowrap',
              compact && 'max-sm:px-2 max-sm:text-[15px]',
              selected ? 'text-white' : 'text-ink hover:bg-surface',
            )}
          >
            {opt.shortLabel ? (
              <>
                <span className="sm:hidden">{opt.shortLabel}</span>
                <span className="max-sm:hidden">{opt.label}</span>
              </>
            ) : (
              opt.label
            )}
            {opt.count !== undefined && (
              <span className={cn('ml-1.5 tabular-nums', compact && 'max-sm:hidden')}>{opt.count}</span>
            )}
          </button>
        );
      })}
    </div>
  );
}
