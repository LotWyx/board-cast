import { useRef, useState, type DragEvent } from 'react';
import { CircleAlert, FileUp, Loader2 } from 'lucide-react';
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
    if (!err && !(await onFile(file))) setError('Не удалось загрузить файл. Повторите попытку.');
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

  const choose = () => inputRef.current?.click();

  return (
    <div className="flex flex-col gap-2.5">
      {/* Вся область — одна кнопка: нажать можно где угодно, файл можно бросить сюда же */}
      <button
        type="button"
        onClick={choose}
        disabled={inactive}
        onDragOver={onDragOver}
        onDragEnter={onDragOver}
        onDragLeave={() => setDragging(false)}
        onDrop={onDrop}
        className={cn(
          'focus-ring group flex min-h-[104px] w-full cursor-pointer items-center gap-4 rounded-panel border-2 p-5 text-left transition-all duration-200',
          'disabled:cursor-not-allowed',
          dragging
            ? 'border-solid border-brand bg-brand-soft'
            : error
              ? 'border-dashed border-danger/60 bg-danger-soft/50 hover:border-danger'
              : // наведение нейтральное, как у строк «Недавние»: светло-серый фон, пунктир темнее
                'border-dashed border-ink/20 bg-white hover:border-ink/40 hover:bg-surface disabled:hover:border-ink/20 disabled:hover:bg-white',
          inactive && !uploading && 'opacity-60',
        )}
      >
        <span
          aria-hidden
          // тёмная плитка с зелёным значком — как плитка «SOF» у выбранного файла
          className="inline-flex size-12 shrink-0 items-center justify-center rounded-[14px] bg-[radial-gradient(100%_100%_at_0%_0%,#245c33,var(--color-night))] text-brand-light"
        >
          {uploading ? <Loader2 className="size-6 animate-spin" /> : <FileUp className="size-6" strokeWidth={1.8} />}
        </span>
        <span className="flex min-w-0 flex-col gap-1">
          {dragging ? (
            <span className="text-[17px] font-semibold text-brand-text">Отпустите файл</span>
          ) : uploading ? (
            <span className="text-[17px] font-semibold text-ink" role="status">
              Загрузка файла…
            </span>
          ) : (
            <span className="text-[17px] font-semibold text-ink">Выберите файл прошивки</span>
          )}
        </span>
      </button>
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

      {error && (
        <p role="alert" className="flex items-center gap-2 text-[15px] font-medium text-danger">
          <CircleAlert className="size-[18px] shrink-0" aria-hidden />
          {error}
        </p>
      )}
    </div>
  );
}
