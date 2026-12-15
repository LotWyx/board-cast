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
  /** box — поле в рамке; line — строка: только линия снизу, при фокусе зелёная */
  variant?: 'box' | 'line';
}

export function TextField({
  label,
  error,
  invalid = false,
  revealable = false,
  capsLockHint = false,
  variant = 'box',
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
      <label
        htmlFor={id}
        className={cn(variant === 'line' ? 'text-base' : 'text-[15px]', 'font-semibold leading-5', disabled ? 'text-muted' : 'text-ink')}
      >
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
            'w-full text-base text-ink outline-none transition-all duration-200 placeholder:text-muted/60 disabled:cursor-not-allowed',
            variant === 'line'
              ? [
                  // строка: линия 2 px снизу; при фокусе — зелёная
                  'h-14 rounded-none border-0 border-b-2 bg-transparent px-0 text-lg',
                  hasError ? 'border-danger' : 'border-ink/20 hover:border-ink/45 focus:border-brand',
                  'disabled:border-ink/10',
                  revealable && 'pr-10',
                ]
              : [
                  'h-14 rounded-2xl border bg-white px-4',
                  // Одна рамка 2 px: 1 px border + 1 px inset-тень — без внешнего кольца и без сдвига вёрстки
                  hasError
                    ? 'border-danger shadow-[inset_0_0_0_1px_var(--color-danger)]'
                    : 'border-ink/25 hover:border-ink/50 focus:border-ink focus:shadow-[inset_0_0_0_1px_var(--color-ink)]',
                  'disabled:border-[#e2e4e2] disabled:bg-surface disabled:shadow-none',
                  revealable && 'pr-16',
                ],
          )}
          {...rest}
        />

        {revealable && variant === 'line' && (
          // у строки — тонкая иконка без подложки, в цвет линии: ничего не выбивается из стиля
          <button
            type="button"
            onClick={() => setRevealed((v) => !v)}
            aria-label={revealed ? 'Скрыть пароль' : 'Показать пароль'}
            title={revealed ? 'Скрыть пароль' : 'Показать пароль'}
            aria-pressed={revealed}
            disabled={disabled}
            className="focus-ring absolute -right-2.5 top-1/2 inline-flex size-11 -translate-y-1/2 cursor-pointer items-center justify-center rounded-full text-ink/35 transition-colors duration-200 hover:text-ink disabled:opacity-50"
          >
            {revealed ? <EyeOff className="size-5" strokeWidth={1.6} /> : <Eye className="size-5" strokeWidth={1.6} />}
          </button>
        )}
        {revealable && variant === 'box' && (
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
