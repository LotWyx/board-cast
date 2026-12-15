/**
 * Видео с камеры стенда: MJPEG-поток читается через fetch (токен — в заголовке, не в URL).
 * Один код для студента (/board/video) и администратора (/admin/boards/{id}/video).
 */
import { BASE, readToken } from './client';
import { LagMeter, MjpegParser } from '../lib/mjpeg';
import { VideoQuality, saveLevel, savedLevel } from '../lib/videoQuality';
import type { CameraHandlers } from './types';

/** Видео: ни байта столько времени — соединение повисло, переподключаемся */
const CAMERA_STALL_MS = 8_000;
const CAMERA_RETRY_MS = 5_000;
/** На стенде нет камеры — проверяем реже */
const CAMERA_ABSENT_RETRY_MS = 30_000;

async function errorDetail(response: Response, fallback: string): Promise<string> {
  try {
    const body: unknown = await response.json();
    if (body && typeof body === 'object' && 'detail' in body && typeof body.detail === 'string') return body.detail;
  } catch {
    /* не JSON */
  }
  return fallback;
}

/**
 * MJPEG-поток path (студенту — /board/video, администратору — /admin/boards/{id}/video);
 * headers — заголовки, кроме токена входа. Качество подстраивается под сеть (VideoQuality):
 * смена уровня — это новое соединение, накопленное в буферах при этом пропадает, и сразу
 * показывается живой кадр. Переподключается само:
 *  - видео отстало больше CATCH_UP_LAG_MS — уровень ниже + подсказка «показываем актуальное»;
 *  - ошибка камеры или сервера — через CAMERA_RETRY_MS (нет камеры — реже);
 *  - вкладка скрыта — видео на паузе, трафик не тратится.
 */
export function streamVideo(
  path: string,
  headers: () => Record<string, string>,
  { onFrame, onState, onCatchUp }: CameraHandlers,
): () => void {
  let stopped = false;
  let controller: AbortController | null = null;
  let retryTimer: number | undefined;
  const quality = new VideoQuality(savedLevel());
  let saved = quality.level;

  const schedule = (ms: number) => {
    window.clearTimeout(retryTimer);
    retryTimer = window.setTimeout(() => void connect(), ms);
  };

  const connect = async () => {
    window.clearTimeout(retryTimer);
    controller?.abort();
    if (stopped || document.hidden) return;
    const ctrl = new AbortController();
    controller = ctrl;
    const level = quality.current;
    let stallTimer: number | undefined;
    const armStall = () => {
      window.clearTimeout(stallTimer);
      stallTimer = window.setTimeout(() => ctrl.abort(), CAMERA_STALL_MS);
    };
    /** Что делать, когда это соединение закончится: через сколько мс подключиться снова */
    let next = CAMERA_RETRY_MS;
    let error: string | null = null;
    let live = false;

    onState({ kind: 'connecting' });
    try {
      armStall();
      const token = readToken();
      const query = `fps=${level.fps}&width=${level.width}&quality=${level.quality}`;
      const response = await fetch(`${BASE}${path}?${query}`, {
        headers: { ...(token ? { Authorization: `Bearer ${token}` } : {}), ...headers() },
        signal: ctrl.signal,
        cache: 'no-store',
      });
      if (!response.ok || !response.body) {
        error = await errorDetail(response, 'Камера недоступна');
        if (response.status === 404) next = CAMERA_ABSENT_RETRY_MS;
        return;
      }
      const reader = response.body.getReader();
      const parser = new MjpegParser();
      const lag = new LagMeter();
      quality.connected(Date.now());
      for (;;) {
        const { value, done } = await reader.read();
        if (done) break;
        armStall();
        quality.bytes(value.length, Date.now());
        let latest: Uint8Array | null = null;
        let latestAt = NaN;
        for (const part of parser.push(value)) {
          if (part.headers['content-type']?.startsWith('application/json')) {
            try {
              error = (JSON.parse(new TextDecoder().decode(part.body)) as { error?: string }).error ?? null;
            } catch {
              error = null;
            }
            error ??= 'Камера перестала передавать изображение';
          } else {
            // из пачки показываем только последний кадр: остальные уже устарели
            latest = part.body;
            latestAt = Number(part.headers['x-timestamp']);
          }
        }
        if (error) break;
        if (!latest) continue;

        const now = Date.now();
        const behind = Number.isFinite(latestAt) ? lag.observe(latestAt, now) : 0;
        const decision = quality.frame(latest.length, behind, now);
        if (decision.action === 'switch' && decision.reason === 'catchUp') {
          onCatchUp?.(behind / 1000, quality.current, quality.reduced);
          next = 0;
          break;
        }
        if (!live) {
          live = true;
          onState({ kind: 'live', level, reduced: quality.reduced });
        }
        onFrame(new Blob([latest as BlobPart], { type: 'image/jpeg' }));
        if (quality.settled && quality.level !== saved) {
          saved = quality.level;
          saveLevel(saved);
        }
        if (decision.action === 'switch') {
          // сеть не успевает или пробуем качество выше — новое соединение с другим уровнем
          next = 0;
          break;
        }
      }
      // поток закончился сам (сервер перезапустился, сеанс завершился) — подключимся снова
      if (!error && next !== 0) next = 1_000;
    } catch {
      if (stopped || document.hidden) return;
      // разрыв сети или зависшее соединение (abort по CAMERA_STALL_MS)
      error = 'Нет связи с камерой стенда';
    } finally {
      window.clearTimeout(stallTimer);
      ctrl.abort();
      if (!stopped && !document.hidden && controller === ctrl) {
        if (error) onState({ kind: 'error', message: error, retrying: true });
        schedule(next);
      }
    }
  };

  const onVisibility = () => {
    if (document.hidden) {
      window.clearTimeout(retryTimer);
      controller?.abort();
    } else {
      void connect();
    }
  };
  document.addEventListener('visibilitychange', onVisibility);
  void connect();

  return () => {
    stopped = true;
    document.removeEventListener('visibilitychange', onVisibility);
    window.clearTimeout(retryTimer);
    controller?.abort();
  };
}
