import { useRef, useState, type DragEvent } from 'react';
import { ArrowUp, CircleAlert, Loader2 } from 'lucide-react';
import { Button } from '../ui/Button';
import { FIRMWARE_EXT, validateFirmware } from '../../lib/firmware';
import { cn } from '../../lib/cn';

interface FileDropzoneProps {
  /** Возвращает false, если загрузка на сервер не удалась */
  onFile: (file: File) => Promise<boolean>;
  uploading?: boolean;
  disabled?: boolean;
}

export function FileDropzone({ onFile, uploading = false, disabled = false }: FileDropzoneProps) {
  const inputRef = useRef<HTMLInputElement>(null);
  const [dragging, setDragging] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const inactive = disabled || uploading;

  const accept = async (file: File | undefined) => {
    if (!file) return;
    const err = validateFirmware(file);
    setError(err);
    if (!err && !(await onFile(file))) setError('Не удалось загрузить файл, попробуйте ещё раз');
  };

  const onDragOver = (e: DragEvent) => {
    e.preventDefault();
    if (!inactive) setDragging(true);
  };
  const onDrop = (e: DragEvent) => {
    e.preventDefault();
    setDragging(false);
    if (!inactive) void accept(e.dataTransfer.files[0]);
  };

  return (
    <div className="flex flex-col gap-2.5">
      <div
        onDragOver={onDragOver}
        onDragEnter={onDragOver}
        onDragLeave={() => setDragging(false)}
        onDrop={onDrop}
        className={cn(
          'flex min-h-[148px] flex-col items-center justify-center gap-4 rounded-panel border-2 border-dashed p-5 transition-all duration-200',
          dragging
            ? 'border-solid border-brand bg-brand-soft'
            : error
              ? 'border-danger/50 bg-white'
              : 'border-ink/15 bg-surface/40 hover:border-ink/30',
        )}
      >
        {dragging ? (
          <>
            <ArrowUp className="size-7 text-brand-text" aria-hidden />
            <p className="text-[17px] font-semibold text-brand-text">Отпустите файл</p>
          </>
        ) : uploading ? (
          <>
            <Loader2 className="size-7 animate-spin text-brand-text" aria-hidden />
            <p className="text-[15px] font-semibold text-ink" role="status">
              Загружаем файл…
            </p>
          </>
        ) : (
          <>
            {!error && (
              <span aria-hidden className="inline-flex size-12 items-center justify-center rounded-full bg-ink text-brand-light">
                <ArrowUp className="size-5" />
              </span>
            )}
            <Button variant="outline" size="sm" disabled={inactive} onClick={() => inputRef.current?.click()}>
              Выбрать файл
            </Button>
            <p className="text-sm text-muted max-sm:hidden">или перетащите его сюда</p>
          </>
        )}
        <input
          ref={inputRef}
          type="file"
          accept={FIRMWARE_EXT}
          className="sr-only"
          tabIndex={-1}
          aria-hidden
          onChange={(e) => {
            void accept(e.target.files?.[0]);
            e.target.value = '';
          }}
        />
      </div>

      {error && (
        <p role="alert" className="flex items-center gap-2 text-[15px] font-medium text-danger">
          <CircleAlert className="size-[18px] shrink-0" aria-hidden />
          {error}
        </p>
      )}
    </div>
  );
}
