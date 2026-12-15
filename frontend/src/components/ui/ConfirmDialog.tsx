import { useId, useState, type ReactNode } from 'react';
import { Loader2, TriangleAlert } from 'lucide-react';
import { Modal } from './Modal';
import { Button } from './Button';
import { cn } from '../../lib/cn';

interface ConfirmDialogProps {
  open: boolean;
  title: string;
  description?: ReactNode;
  confirmLabel: string;
  cancelLabel?: string;
  /** danger — необратимое действие (по умолчанию), primary — обычное подтверждение */
  tone?: 'danger' | 'primary';
  /** Значок в плитке над заголовком; по умолчанию у danger — предупреждение, у primary — без значка */
  icon?: ReactNode;
  onCancel: () => void;
  onConfirm: () => Promise<void> | void;
}

/** Подтверждение необратимого действия (макет, экран 13) */
export function ConfirmDialog({
  open,
  title,
  description,
  confirmLabel,
  cancelLabel = 'Отмена',
  tone = 'danger',
  icon,
  onCancel,
  onConfirm,
}: ConfirmDialogProps) {
  const titleId = useId();
  const [busy, setBusy] = useState(false);

  const confirm = async () => {
    setBusy(true);
    try {
      await onConfirm();
    } finally {
      setBusy(false);
    }
  };

  return (
    <Modal
      open={open}
      onClose={busy ? () => {} : onCancel}
      labelledBy={titleId}
      role="alertdialog"
      // на телефоне — у нижнего края (под большой палец), с sm — по центру экрана
      className="w-[calc(100%-24px)] max-w-[440px] max-sm:mt-auto max-sm:mb-3"
    >
      <div className="rounded-card bg-white p-6 shadow-pop sm:p-7">
        {(icon ?? tone === 'danger') && (
          <span
            aria-hidden
            className={cn(
              'mb-5 inline-flex size-12 items-center justify-center rounded-[14px]',
              tone === 'danger'
                ? 'bg-danger-soft text-danger'
                : 'bg-[radial-gradient(100%_100%_at_0%_0%,#245c33,var(--color-night))] text-brand-light',
            )}
          >
            {icon ?? <TriangleAlert className="size-6" />}
          </span>
        )}
        <h2 id={titleId} className="text-[22px] font-bold leading-7 tracking-[-0.01em] sm:text-2xl">
          {title}
        </h2>
        {description && <p className="mt-2.5 text-[15px] leading-6 text-muted">{description}</p>}
        <div className="mt-7 grid grid-cols-2 gap-3">
          {/* autofocus внутри <dialog> — рекомендованный спецификацией способ задать начальный фокус */}
          {/* oxlint-disable-next-line jsx-a11y/no-autofocus */}
          <Button variant="outline" onClick={onCancel} disabled={busy} autoFocus>
            {cancelLabel}
          </Button>
          <Button
            variant={tone}
            onClick={confirm}
            disabled={busy}
            leftIcon={busy ? <Loader2 className="size-[18px] animate-spin" /> : undefined}
          >
            {confirmLabel}
          </Button>
        </div>
      </div>
    </Modal>
  );
}
