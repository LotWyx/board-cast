import { useRef, type KeyboardEvent } from 'react';
import { cn } from '../../lib/cn';

export interface TabOption<T extends string> {
  value: T;
  label: string;
  /** Число рядом с подписью, например количество плат */
  count?: number;
}

interface SegmentedTabsProps<T extends string> {
  options: TabOption<T>[];
  value: T;
  onChange: (value: T) => void;
  label: string;
  className?: string;
}

export function SegmentedTabs<T extends string>({
  options,
  value,
  onChange,
  label,
  className,
}: SegmentedTabsProps<T>) {
  const refs = useRef<(HTMLButtonElement | null)[]>([]);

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
      className={cn('grid auto-cols-fr grid-flow-col gap-1 rounded-full bg-white p-1.5 shadow-card', className)}
    >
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
              'focus-ring min-h-12 cursor-pointer rounded-full px-6 text-base font-semibold transition-all duration-200 active:scale-[0.98]',
              selected ? 'bg-ink text-white' : 'text-ink hover:bg-surface',
            )}
          >
            {opt.label}
            {opt.count !== undefined && (
              <span className={cn('ml-1.5 tabular-nums', selected ? 'text-white/60' : 'text-muted')}>{opt.count}</span>
            )}
          </button>
        );
      })}
    </div>
  );
}
