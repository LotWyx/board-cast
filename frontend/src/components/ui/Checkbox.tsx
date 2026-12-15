import { useId, type InputHTMLAttributes, type ReactNode } from 'react';
import { Check } from 'lucide-react';
import { cn } from '../../lib/cn';

interface CheckboxProps extends Omit<InputHTMLAttributes<HTMLInputElement>, 'type' | 'id'> {
  label: ReactNode;
  /** Пояснение под подписью */
  hint?: ReactNode;
}

/** Нативный чекбокс (доступность и клавиатура из коробки) с отрисовкой в стиле макета */
export function Checkbox({ label, hint, className, disabled, ...rest }: CheckboxProps) {
  const id = useId();
  const hintId = `${id}-hint`;

  return (
    <div className={cn('flex flex-col', className)}>
      {/* вся строка кликабельна; min-h-11 — зона касания ≥ 44 px по гайду */}
      <label
        htmlFor={id}
        className={cn('group flex min-h-11 cursor-pointer items-center gap-3 self-start', disabled && 'cursor-not-allowed opacity-60')}
      >
        <span className="relative inline-flex size-6 shrink-0">
          <input
            id={id}
            type="checkbox"
            disabled={disabled}
            aria-describedby={hint ? hintId : undefined}
            className="peer focus-ring size-6 cursor-pointer appearance-none rounded-lg border-[1.5px] border-ink/30 bg-white transition-all duration-200 checked:border-ink checked:bg-ink group-hover:border-ink/60 disabled:cursor-not-allowed"
            {...rest}
          />
          <Check
            aria-hidden
            strokeWidth={3}
            className="pointer-events-none absolute inset-0 m-auto size-4 text-brand-light opacity-0 transition-opacity duration-200 peer-checked:opacity-100"
          />
        </span>
        <span className="text-[15px] font-medium text-ink">{label}</span>
      </label>
      {hint && (
        <p id={hintId} className="pl-9 text-sm leading-5 text-muted">
          {hint}
        </p>
      )}
    </div>
  );
}
