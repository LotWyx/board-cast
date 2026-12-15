import { useRef, useState } from 'react';
import { Maximize, RotateCw, VideoOff } from 'lucide-react';
import { StatusBadge } from '../ui/StatusBadge';
import { BoardIllustration } from '../ui/BoardIllustration';
import { Button, IconButton } from '../ui/Button';
import { cn } from '../../lib/cn';

interface VideoPanelProps {
  /** Камера отдаёт поток */
  live: boolean;
  /** Последний кадр с камеры; без него — иллюстрация платы (демо-режим) */
  frameUrl?: string;
  onRefresh: () => Promise<unknown>;
}

const surface =
  'relative flex aspect-[4/3] min-h-[220px] flex-col items-center justify-center overflow-hidden rounded-card text-white sm:aspect-video lg:aspect-auto lg:min-h-[560px]';

export function VideoPanel({ live, frameUrl, onRefresh }: VideoPanelProps) {
  const ref = useRef<HTMLDivElement>(null);
  const [refreshing, setRefreshing] = useState(false);

  const refresh = async () => {
    setRefreshing(true);
    try {
      await onRefresh();
    } finally {
      setRefreshing(false);
    }
  };

  const toggleFullscreen = () => {
    if (document.fullscreenElement) void document.exitFullscreen();
    else void ref.current?.requestFullscreen?.();
  };

  const spin = cn('size-5', refreshing && 'animate-spin');

  return (
    <section
      ref={ref}
      aria-label="Видеопоток со стенда"
      className={cn(
        surface,
        live
          ? 'bg-[radial-gradient(60%_60%_at_50%_45%,#1d3a24_0%,#121612_55%,#0b0d0b_100%)]'
          : 'bg-[radial-gradient(120%_100%_at_50%_0%,#1e211e_0%,#0e100e_100%)]',
      )}
    >
      <StatusBadge kind={live ? 'live' : 'noSignal'} className="absolute left-4 top-4 z-10 sm:left-5 sm:top-5" />

      {live ? (
        <>
          {frameUrl ? (
            // кадры приходят раз в секунду — подменяем картинку без мигания
            <img src={frameUrl} alt="Плата на стенде, кадр с камеры" className="absolute inset-0 size-full object-contain" />
          ) : (
            <>
              <BoardIllustration pins={false} active className="w-[40%] max-w-[330px] opacity-90 max-sm:hidden" />
              <p className="mt-5 font-mono text-[13px] text-white/60 sm:text-sm">[видеопоток с камеры]</p>
            </>
          )}

          <div className="absolute bottom-4 right-4 flex gap-1 rounded-full border border-white/10 bg-black/40 p-1 backdrop-blur sm:bottom-5 sm:right-5">
            <IconButton label="Обновить поток" tone="ghostDark" className="max-sm:hidden" onClick={refresh} disabled={refreshing}>
              <RotateCw className={spin} />
            </IconButton>
            <IconButton label="На весь экран" tone="ghostDark" onClick={toggleFullscreen}>
              <Maximize className="size-5" />
            </IconButton>
          </div>
        </>
      ) : (
        // Макет, экран 10 — «Камера недоступна»
        <div className="flex flex-col items-center px-6 text-center">
          <VideoOff className="size-10 text-white/80" aria-hidden />
          <h2 className="mt-5 text-[22px] font-bold">Камера недоступна</h2>
          <p className="mt-2 text-base text-white/70">Плата работает, смотрите лог</p>
          <Button
            variant="onDark"
            size="sm"
            className="mt-6"
            onClick={refresh}
            disabled={refreshing}
            leftIcon={<RotateCw className={cn('size-[18px]', refreshing && 'animate-spin')} />}
          >
            {refreshing ? 'Подключаем…' : 'Обновить поток'}
          </Button>
        </div>
      )}
    </section>
  );
}
