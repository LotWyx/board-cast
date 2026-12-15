import { useId, useState, type InputHTMLAttributes, type KeyboardEvent } from 'react';
import { ArrowBigUp, Eye, EyeOff } from 'lucide-react';
import { cn } from '../../lib/cn';

interface TextFieldProps extends Omit<InputHTMLAttributes<HTMLInputElement>, 'id'> {
  label: string;
  error?: string;
  /** Подсветить поле как ошибочное без текста ошибки */
  invalid?: boolean;
  /** Для type="password" — кнопка «глаз» */
  revealable?: boolean;
  /** Предупреждать о включённом Caps Lock (для пароля) */
  capsLockHint?: boolean;
}

export function TextField({
  label,
  error,
  invalid = false,
  revealable = false,
  capsLockHint = false,
  type = 'text',
  disabled,
  className,
  onKeyDown,
  onKeyUp,
  onBlur,
  ...rest
}: TextFieldProps) {
  const id = useId();
  const errorId = `${id}-error`;
  const [revealed, setRevealed] = useState(false);
  const hasError = Boolean(error) || invalid;
  // Caps Lock можно узнать только из события клавиатуры — проверяем на каждое нажатие
  const [capsOn, setCapsOn] = useState(false);
  const checkCaps = (e: KeyboardEvent<HTMLInputElement>) => {
    if (capsLockHint) setCapsOn(e.getModifierState('CapsLock'));
  };
  const capsId = `${id}-caps`;
  const describedBy = [error && errorId, capsOn && capsId].filter(Boolean).join(' ') || undefined;

  return (
    <div className={cn('flex flex-col gap-2', className)}>
      <label htmlFor={id} className={cn('text-[15px] font-semibold leading-5', disabled ? 'text-muted' : 'text-ink')}>
        {label}
      </label>

      <div className="relative">
        <input
          id={id}
          type={revealable && revealed ? 'text' : type}
          disabled={disabled}
          aria-invalid={hasError}
          aria-describedby={describedBy}
          onKeyDown={(e) => {
            checkCaps(e);
            onKeyDown?.(e);
          }}
          onKeyUp={(e) => {
            checkCaps(e);
            onKeyUp?.(e);
          }}
          onBlur={(e) => {
            setCapsOn(false);
            onBlur?.(e);
          }}
          className={cn(
            'h-14 w-full rounded-2xl border bg-white px-4 text-base text-ink outline-none transition-all duration-200 placeholder:text-muted/60',
            // Одна рамка 2 px: 1 px border + 1 px inset-тень — без внешнего кольца и без сдвига вёрстки
            hasError
              ? 'border-danger shadow-[inset_0_0_0_1px_var(--color-danger)]'
              : 'border-ink/25 hover:border-ink/50 focus:border-ink focus:shadow-[inset_0_0_0_1px_var(--color-ink)]',
            'disabled:cursor-not-allowed disabled:border-[#e2e4e2] disabled:bg-surface disabled:shadow-none',
            revealable && 'pr-16',
          )}
          {...rest}
        />

        {revealable && (
          <button
            type="button"
            onClick={() => setRevealed((v) => !v)}
            aria-label={revealed ? 'Скрыть пароль' : 'Показать пароль'}
            aria-pressed={revealed}
            disabled={disabled}
            className="focus-ring absolute right-1.5 top-1/2 inline-flex size-11 -translate-y-1/2 cursor-pointer items-center justify-center rounded-xl text-muted transition-all duration-200 hover:text-ink active:scale-95 disabled:opacity-50"
          >
            {revealed ? <EyeOff className="size-5" /> : <Eye className="size-5" />}
          </button>
        )}
      </div>

      {capsOn && (
        <p id={capsId} role="status" className="flex items-center gap-1.5 text-sm font-medium text-busy">
          <ArrowBigUp className="size-4" aria-hidden />
          Включён Caps Lock
        </p>
      )}

      {error && (
        <p id={errorId} className="text-sm font-medium text-danger">
          {error}
        </p>
      )}
    </div>
  );
}
