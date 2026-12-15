import { useEffect, useRef, type ReactNode } from 'react';
import { cn } from '../../lib/cn';

interface ModalProps {
  open: boolean;
  onClose: () => void;
  /** id заголовка для aria-labelledby */
  labelledBy?: string;
  label?: string;
  role?: 'dialog' | 'alertdialog';
  /** Закрывать по клику на затемнение */
  closeOnBackdrop?: boolean;
  className?: string;
  children: ReactNode;
}

/**
 * Модальное окно на нативном <dialog>: браузер сам держит фокус внутри,
 * закрывает по Esc и делает страницу под окном неактивной.
 */
export function Modal({
  open,
  onClose,
  labelledBy,
  label,
  role = 'dialog',
  closeOnBackdrop = true,
  className,
  children,
}: ModalProps) {
  const ref = useRef<HTMLDialogElement>(null);
  const onCloseRef = useRef(onClose);
  useEffect(() => {
    onCloseRef.current = onClose;
  });

  useEffect(() => {
    const dialog = ref.current;
    if (!dialog) return;
    if (open && !dialog.open) dialog.showModal();
    if (!open && dialog.open) dialog.close();
  }, [open]);

  return (
    // Клик по затемнению закрывает окно; с клавиатуры закрывает Esc (onCancel)
    // oxlint-disable-next-line jsx-a11y/click-events-have-key-events, jsx-a11y/no-noninteractive-element-interactions
    <dialog
      ref={ref}
      role={role}
      aria-labelledby={labelledBy}
      aria-label={label}
      // Esc: отменяем нативное закрытие и отдаём решение родителю
      onCancel={(e) => {
        e.preventDefault();
        onCloseRef.current();
      }}
      onClick={(e) => {
        if (closeOnBackdrop && e.target === e.currentTarget) onCloseRef.current();
      }}
      className={cn(
        // m-auto возвращает браузерное центрирование модального <dialog>, которое обнуляет preflight Tailwind
        'm-auto bg-transparent p-0 text-ink backdrop:bg-ink/70 backdrop:backdrop-blur-[2px]',
        'opacity-100 transition-opacity duration-200 starting:opacity-0',
        className,
      )}
    >
      {children}
    </dialog>
  );
}
