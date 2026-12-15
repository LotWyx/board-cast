import { useEffect, useRef, useState } from 'react';
import { ArrowUp } from 'lucide-react';
import { FIRMWARE_EXT } from '../../lib/firmware';

interface PageFileDropProps {
  /** Принимать ли файлы сейчас (нет прошивки в процессе, стенд в сети) */
  enabled: boolean;
  onFile: (file: File) => void;
}

const hasFiles = (e: DragEvent) => Array.from(e.dataTransfer?.types ?? []).includes('Files');

/**
 * Файл прошивки можно бросить на любое место страницы стенда, а не только в зону загрузки.
 * Пока файл над окном — полноэкранная подложка «Отпустите файл».
 * Броски в саму зону загрузки обрабатывает FileDropzone (он вызывает preventDefault — здесь пропускаем).
 */
export function PageFileDrop({ enabled, onFile }: PageFileDropProps) {
  const [active, setActive] = useState(false);
  // dragenter/dragleave срабатывают на каждом дочернем элементе — считаем глубину
  const depth = useRef(0);
  const onFileRef = useRef(onFile);
  useEffect(() => {
    onFileRef.current = onFile;
  });

  useEffect(() => {
    const onEnter = (e: DragEvent) => {
      if (!hasFiles(e)) return;
      depth.current += 1;
      if (enabled) setActive(true);
    };
    const onLeave = (e: DragEvent) => {
      if (!hasFiles(e)) return;
      depth.current = Math.max(0, depth.current - 1);
      if (depth.current === 0) setActive(false);
    };
    const onOver = (e: DragEvent) => {
      // без preventDefault браузер откроет файл вместо страницы
      if (hasFiles(e)) e.preventDefault();
    };
    const onDrop = (e: DragEvent) => {
      if (!hasFiles(e)) return;
      depth.current = 0;
      setActive(false);
      const handledByDropzone = e.defaultPrevented;
      e.preventDefault();
      const file = e.dataTransfer?.files[0];
      if (enabled && !handledByDropzone && file) onFileRef.current(file);
    };

    window.addEventListener('dragenter', onEnter);
    window.addEventListener('dragleave', onLeave);
    window.addEventListener('dragover', onOver);
    window.addEventListener('drop', onDrop);
    return () => {
      window.removeEventListener('dragenter', onEnter);
      window.removeEventListener('dragleave', onLeave);
      window.removeEventListener('dragover', onOver);
      window.removeEventListener('drop', onDrop);
    };
  }, [enabled]);

  if (!active || !enabled) return null;

  return (
    <div aria-hidden className="pointer-events-none fixed inset-0 z-40 bg-ink/40 p-3 backdrop-blur-[2px] sm:p-6">
      <div className="flex h-full flex-col items-center justify-center gap-4 rounded-card border-[3px] border-dashed border-brand bg-brand-soft/90 text-brand-text">
        <span className="inline-flex size-16 items-center justify-center rounded-full bg-ink text-brand-light">
          <ArrowUp className="size-7" />
        </span>
        <p className="text-2xl font-bold">Отпустите файл</p>
        <p className="text-base text-ink/70">Прошивка {FIRMWARE_EXT} · загрузится в панель «Прошивка»</p>
      </div>
    </div>
  );
}
