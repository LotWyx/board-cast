import { createContext, useCallback, useContext, useRef, useState, type ReactNode } from 'react';
import { CircleAlert, CircleCheck, Clock, Info, X } from 'lucide-react';
import { cn } from '../../lib/cn';
import { sessionBackground } from '../../lib/session';

type ToastTone = 'info' | 'success' | 'warn' | 'error';

interface ToastItem {
  id: number;
  title: string;
  description?: string;
  tone: ToastTone;
}

type ShowToast = (toast: Omit<ToastItem, 'id' | 'tone'> & { tone?: ToastTone }) => void;

const ToastContext = createContext<ShowToast | null>(null);

/** Фон — тот же градиент, что у таймера сеанса: зелёный, оранжевый или красный из левого верхнего угла */
const toneStyle: Record<ToastTone, { icon: ReactNode; className: string; bar: string }> = {
  // сведения без успеха или ошибки — нейтрально, как недоступный стенд
  info: {
    icon: <Info className="size-5 text-white/80" />,
    className: 'bg-[radial-gradient(120%_160%_at_0%_0%,#3a3e3a_0%,#222522_35%,var(--color-night)_100%)]',
    bar: 'bg-white/60',
  },
  success: {
    icon: <CircleCheck className="size-5 text-brand-light" />,
    className: sessionBackground.normal,
    bar: 'bg-brand-light',
  },
  warn: { icon: <Clock className="size-5 text-[#ffb35c]" />, className: sessionBackground.warn, bar: 'bg-[#ffb35c]' },
  error: { icon: <CircleAlert className="size-5 text-[#ff7a6e]" />, className: sessionBackground.critical, bar: 'bg-[#ff7a6e]' },
};

const LIFETIME_MS = 6000;

export function ToastProvider({ children }: { children: ReactNode }) {
  const [items, setItems] = useState<ToastItem[]>([]);
  const nextId = useRef(1);

  const dismiss = useCallback((id: number) => setItems((list) => list.filter((t) => t.id !== id)), []);

  const show = useCallback<ShowToast>(
    ({ tone = 'info', ...rest }) => {
      const id = nextId.current++;
      setItems((list) => [...list.slice(-2), { id, tone, ...rest }]);
      window.setTimeout(() => dismiss(id), LIFETIME_MS);
    },
    [dismiss],
  );

  return (
    <ToastContext.Provider value={show}>
      {children}
      <div
        aria-live="polite"
        // телефон — снизу по центру; компьютер — в правом нижнем углу, чтобы не закрывать карточки
        className="pointer-events-none fixed inset-x-0 bottom-0 z-[60] flex flex-col items-center gap-2 p-3 sm:bottom-2 sm:items-end sm:p-4"
      >
        {items.map((t) => (
          <div
            key={t.id}
            role={t.tone === 'error' || t.tone === 'warn' ? 'alert' : 'status'}
            className={cn(
              'pointer-events-auto relative flex w-full max-w-[420px] items-start gap-3 overflow-hidden rounded-panel p-3 pr-2 text-white shadow-dark ring-1 ring-white/10 animate-toast-in',
              toneStyle[t.tone].className,
            )}
          >
            <span className="inline-flex size-10 shrink-0 items-center justify-center rounded-[12px] bg-white/10">
              {toneStyle[t.tone].icon}
            </span>
            <div className="min-w-0 flex-1 self-center py-0.5">
              <p className="text-[15px] font-semibold leading-5">{t.title}</p>
              {t.description && <p className="mt-1 text-sm leading-5 text-white/70">{t.description}</p>}
            </div>
            {/* сколько осталось до автоматического закрытия */}
            <span
              aria-hidden
              className={cn(
                'absolute inset-x-0 bottom-0 h-[3px] origin-left opacity-70 animate-toast-timer',
                toneStyle[t.tone].bar,
              )}
              style={{ animationDuration: `${LIFETIME_MS}ms` }}
            />
            <button
              type="button"
              onClick={() => dismiss(t.id)}
              aria-label="Закрыть уведомление"
              className="focus-ring inline-flex size-9 shrink-0 cursor-pointer items-center justify-center rounded-full text-white/60 transition-all duration-200 hover:bg-white/10 hover:text-white"
            >
              <X className="size-4" />
            </button>
          </div>
        ))}
      </div>
    </ToastContext.Provider>
  );
}

export function useToast(): ShowToast {
  const ctx = useContext(ToastContext);
  if (!ctx) throw new Error('useToast вызван вне ToastProvider');
  return ctx;
}
