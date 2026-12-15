import { useId, type InputHTMLAttributes, type ReactNode } from 'react';
import { Check } from 'lucide-react';
import { cn } from '../../lib/cn';

interface CheckboxProps extends Omit<InputHTMLAttributes<HTMLInputElement>, 'type' | 'id'> {
  label: ReactNode;
  /** Пояснение под подписью */
  hint?: ReactNode;
  /** box — чёрный квадрат с зелёной галочкой; line — тонкий, в паре с полями-строками: при отметке зелёный */
  variant?: 'box' | 'line';
}

/** Нативный чекбокс (доступность и клавиатура из коробки) с отрисовкой в стиле макета */
export function Checkbox({ label, hint, variant = 'box', className, disabled, ...rest }: CheckboxProps) {
  const line = variant === 'line';
  const id = useId();
  const hintId = `${id}-hint`;

  return (
    <div className={cn('flex flex-col', className)}>
      {/* вся строка кликабельна; min-h-11 — зона касания ≥ 44 px по гайду */}
      <label
        htmlFor={id}
        className={cn('group flex min-h-11 cursor-pointer items-center gap-3 self-start', disabled && 'cursor-not-allowed opacity-60')}
      >
        <span className={cn('relative inline-flex shrink-0', line ? 'size-5' : 'size-6')}>
          <input
            id={id}
            type="checkbox"
            disabled={disabled}
            aria-describedby={hint ? hintId : undefined}
            className={cn(
              'peer focus-ring cursor-pointer appearance-none border-[1.5px] transition-all duration-200 disabled:cursor-not-allowed',
              line
                ? 'size-5 rounded-md border-ink/25 bg-transparent checked:border-brand checked:bg-brand group-hover:border-ink/45 checked:group-hover:border-brand'
                : 'size-6 rounded-lg border-ink/30 bg-white checked:border-ink checked:bg-ink group-hover:border-ink/60',
            )}
            {...rest}
          />
          <Check
            aria-hidden
            strokeWidth={3}
            className={cn(
              'pointer-events-none absolute inset-0 m-auto opacity-0 transition-opacity duration-200 peer-checked:opacity-100',
              line ? 'size-3.5 text-white' : 'size-4 text-brand-light',
            )}
          />
        </span>
        <span className={cn('text-ink', line ? 'text-base font-normal' : 'text-[15px] font-medium')}>{label}</span>
      </label>
      {hint && (
        <p id={hintId} className="pl-9 text-sm leading-5 text-muted">
          {hint}
        </p>
      )}
    </div>
  );
}
