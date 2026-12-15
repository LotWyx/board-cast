/**
 * Разбор MJPEG-потока (multipart/x-mixed-replace) с камеры стенда.
 *
 * Агент шлёт части вида:
 *   --frame\r\nContent-Type: image/jpeg\r\nContent-Length: N\r\nX-Timestamp: <мс>\r\n\r\n<N байт>\r\n
 * Последней частью может прийти ошибка камеры: Content-Type: application/json, {"error": "..."}.
 * Куски сети режут части где угодно — парсер копит байты до целой части.
 */

export interface MjpegPart {
  /** Заголовки части, имена в нижнем регистре */
  headers: Record<string, string>;
  body: Uint8Array;
}

const HEADER_END = [13, 10, 13, 10]; // \r\n\r\n
const decoder = new TextDecoder();

function indexOf(haystack: Uint8Array, needle: number[], from: number): number {
  outer: for (let i = from; i <= haystack.length - needle.length; i++) {
    for (let j = 0; j < needle.length; j++) if (haystack[i + j] !== needle[j]) continue outer;
    return i;
  }
  return -1;
}

export class MjpegParser {
  private buf = new Uint8Array(0);

  /** Добавляет кусок потока, возвращает части, которые пришли целиком */
  push(chunk: Uint8Array): MjpegPart[] {
    const merged = new Uint8Array(this.buf.length + chunk.length);
    merged.set(this.buf);
    merged.set(chunk, this.buf.length);
    this.buf = merged;

    const parts: MjpegPart[] = [];
    let pos = 0;
    for (;;) {
      const headEnd = indexOf(this.buf, HEADER_END, pos);
      if (headEnd < 0) break;
      const headers: Record<string, string> = {};
      for (const line of decoder.decode(this.buf.subarray(pos, headEnd)).split('\r\n')) {
        const colon = line.indexOf(':');
        if (colon > 0) headers[line.slice(0, colon).trim().toLowerCase()] = line.slice(colon + 1).trim();
      }
      const length = Number(headers['content-length']);
      if (!Number.isFinite(length) || length < 0) {
        // без длины часть не разобрать — пропускаем заголовок и ищем следующий
        pos = headEnd + HEADER_END.length;
        continue;
      }
      const start = headEnd + HEADER_END.length;
      if (this.buf.length < start + length) break; // тело ещё не пришло целиком
      parts.push({ headers, body: this.buf.slice(start, start + length) });
      pos = start + length;
    }
    this.buf = this.buf.slice(pos);
    return parts;
  }
}

/**
 * Отставание видео по времени съёмки кадров (X-Timestamp, часы агента).
 *
 * Часы агента и браузера могут расходиться, поэтому за ноль берётся самое малое
 * «сейчас − время съёмки» за это соединение: первый кадр после подключения свежий.
 * Отставание — насколько текущий кадр опаздывает сверх этого.
 */
export class LagMeter {
  private base = Infinity;

  observe(takenAt: number, now: number): number {
    const delay = now - takenAt;
    if (delay < this.base) this.base = delay;
    return delay - this.base;
  }
}
