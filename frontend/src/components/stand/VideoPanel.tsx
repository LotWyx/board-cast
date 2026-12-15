import { useEffect, useRef, useState } from 'react';
import { FastForward, Loader2, Maximize, RotateCw, VideoOff } from 'lucide-react';
import { api, type CameraHandlers, type CameraState, type VideoLevel } from '../../api';
import { levelLabel } from '../../lib/videoQuality';
import { StatusBadge } from '../ui/StatusBadge';
import { BoardIllustration } from '../ui/BoardIllustration';
import { Button, IconButton } from '../ui/Button';
import { cn } from '../../lib/cn';

interface VideoPanelProps {
  boardId: string;
  /** Откуда брать видео; по умолчанию — поток своего сеанса (api.openCamera) */
  open?: (handlers: CameraHandlers) => () => void;
  /** admin — в панели стенда: компактно, в ошибке видна техническая причина */
  variant?: 'stand' | 'admin';
}

/** Сколько показывать подсказку «перешли к актуальному видео» */
const NOTICE_MS = 4_000;

const surface =
  // 16:9 — как кадр камеры: видео заполняет рамку без чёрных полос сверху и снизу
  'relative flex aspect-video w-full flex-col items-center justify-center overflow-hidden text-white';

/** 1,7 / 7,5 — дробные числа по-русски */
const seconds = (s: number) => s.toLocaleString('ru-RU', { maximumFractionDigits: 1 });

/**
 * Видео с камеры стенда. Кадры рисуются прямо в <img> (без перерисовки страницы на каждый кадр);
 * пока прошлый кадр декодируется, новые не копятся — показывается только самый свежий.
 */
export function VideoPanel({ boardId, open, variant = 'stand' }: VideoPanelProps) {
  const admin = variant === 'admin';
  const ref = useRef<HTMLDivElement>(null);
  const imgRef = useRef<HTMLImageElement>(null);
  const [state, setState] = useState<CameraState>({ kind: 'connecting' });
  const [hasFrame, setHasFrame] = useState(false);
  const [notice, setNotice] = useState<{ lag: number; level: VideoLevel; reduced: boolean } | null>(null);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    let queued: Blob | null = null;
    let busy = false;
    let shownUrl: string | null = null;
    let noticeTimer: number | undefined;

    const pump = () => {
      const img = imgRef.current;
      if (!queued || !img) return;
      const url = URL.createObjectURL(queued);
      queued = null;
      busy = true;
      const done = () => {
        busy = false;
        if (shownUrl && shownUrl !== url) URL.revokeObjectURL(shownUrl);
        shownUrl = url;
        pump();
      };
      img.onload = done;
      img.onerror = done;
      img.src = url;
    };

    setState({ kind: 'connecting' });
    setHasFrame(false);
    setNotice(null);
    const handlers: CameraHandlers = {
      onFrame(frame) {
        queued = frame;
        setHasFrame(true);
        if (!busy) pump();
      },
      onState(next) {
        setState(next);
        if (next.kind === 'error') {
          setHasFrame(false);
          queued = null;
        }
      },
      onCatchUp(lag, level, reduced) {
        setNotice({ lag, level, reduced });
        window.clearTimeout(noticeTimer);
        noticeTimer = window.setTimeout(() => setNotice(null), NOTICE_MS);
      },
    };
    const stop = open ? open(handlers) : api.openCamera(boardId, handlers);
    return () => {
      stop();
      window.clearTimeout(noticeTimer);
      if (shownUrl) URL.revokeObjectURL(shownUrl);
    };
  }, [boardId, attempt, open]);

  const toggleFullscreen = () => {
    if (document.fullscreenElement) void document.exitFullscreen();
    else void ref.current?.requestFullscreen?.();
  };

  const refresh = () => setAttempt((n) => n + 1);
  const connecting = state.kind === 'connecting';
  const failed = state.kind === 'error';

  return (
    <section
      ref={ref}
      aria-label="Видеопоток со стенда"
      aria-busy={connecting}
      className={cn(
        surface,
        admin ? 'rounded-panel' : 'rounded-card sm:min-h-[220px]',
        // на телефоне текст ошибки не помещается в 16:9 — рамка растёт по содержимому
        failed && !admin && 'max-sm:aspect-auto max-sm:py-16',
        failed
          ? 'bg-[radial-gradient(120%_100%_at_50%_0%,#1e211e_0%,#0e100e_100%)]'
          : 'bg-[radial-gradient(60%_60%_at_50%_45%,#1d3a24_0%,#121612_55%,#0b0d0b_100%)]',
      )}
    >
      <StatusBadge kind={failed ? 'noSignal' : 'live'} className="absolute left-4 top-4 z-10 sm:left-5 sm:top-5" />

      {/* Картинка живёт всё время: при переподключении остаётся последний кадр */}
      <img
        ref={imgRef}
        alt="Плата на стенде, видео с камеры"
        className={cn('absolute inset-0 size-full object-contain', (!hasFrame || failed) && 'invisible')}
      />

      {failed ? (
        // Макет, экран 10 — «Камера недоступна»
        admin ? (
          <div className="relative flex flex-col items-center px-5 text-center">
            <VideoOff className="size-7 text-white/80" aria-hidden />
            <p className="mt-3 text-base font-semibold">Камера недоступна</p>
            <p className="mt-1 text-[13px] leading-[18px] text-white/60">{state.message}</p>
            <Button variant="onDark" size="sm" className="mt-4" onClick={refresh} leftIcon={<RotateCw className="size-[18px]" />}>
              Обновить
            </Button>
          </div>
        ) : (
          <div className="relative flex max-w-[460px] flex-col items-center px-6 text-center">
            <VideoOff className="size-10 text-white/80" aria-hidden />
            <h2 className="mt-5 text-[22px] font-bold">Камера недоступна</h2>
            {/* техническая причина — только во всплывающей подсказке, студенту она ни к чему */}
            <p className="mt-2 text-base text-white/70" title={state.message}>
              Плата работает: прошивать можно, ход прошивки виден в журнале.
            </p>
            {state.retrying && <p className="mt-1 text-sm text-white/50">Камера переподключится сама.</p>}
            <Button variant="onDark" size="sm" className="mt-6" onClick={refresh} leftIcon={<RotateCw className="size-[18px]" />}>
              Обновить поток
            </Button>
          </div>
        )
      ) : !hasFrame ? (
        connecting ? (
          <div className="relative flex flex-col items-center gap-3 text-white/70">
            <Loader2 className="size-8 animate-spin" aria-hidden />
            <p className="text-[15px]">Включение камеры…</p>
          </div>
        ) : (
          // демо-режим: видео нет, вместо него — иллюстрация платы
          <>
            {!admin && <BoardIllustration pins={false} active className="w-[40%] max-w-[330px] opacity-90 max-sm:hidden" />}
            <p className="mt-5 font-mono text-[13px] text-white/60 sm:text-sm">[видеопоток с камеры]</p>
          </>
        )
      ) : null}

      {!failed && (
        <div className="absolute bottom-4 left-4 right-28 flex flex-wrap gap-2 sm:bottom-5 sm:left-5">
          {notice && (
            <span
              role="status"
              className="inline-flex items-center gap-2 rounded-full bg-black/60 px-3.5 py-2 text-[13px] font-medium backdrop-blur"
            >
              <FastForward className="size-4 shrink-0 text-brand-light" aria-hidden />
              Задержка видео: {seconds(notice.lag)} с. Показано актуальное изображение
              {notice.reduced && ` · ${levelLabel(notice.level)}`}
            </span>
          )}
          {hasFrame && connecting && !notice && (
            <span className="inline-flex items-center gap-2 rounded-full bg-black/60 px-3.5 py-2 text-[13px] backdrop-blur">
              <Loader2 className="size-4 animate-spin" aria-hidden /> Переподключение…
            </span>
          )}
          {!notice && state.kind === 'live' && hasFrame && state.reduced && (
            <span className="inline-flex items-center rounded-full bg-black/60 px-3.5 py-2 text-[13px] text-white/80 backdrop-blur">
              Пониженное качество: {levelLabel(state.level)}
            </span>
          )}
        </div>
      )}

      {!failed && (
        <div className="absolute bottom-4 right-4 flex gap-1 rounded-full border border-white/10 bg-black/40 p-1 backdrop-blur sm:bottom-5 sm:right-5">
          <IconButton label="Обновить поток" tone="ghostDark" className="max-sm:hidden" onClick={refresh} disabled={connecting}>
            <RotateCw className={cn('size-5', connecting && 'animate-spin')} />
          </IconButton>
          <IconButton label="Полноэкранный режим" tone="ghostDark" onClick={toggleFullscreen}>
            <Maximize className="size-5" />
          </IconButton>
        </div>
      )}
    </section>
  );
}
