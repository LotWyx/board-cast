import { describe, expect, it } from 'vitest';
import { LagMeter, MjpegParser } from './mjpeg';

const enc = new TextEncoder();

function part(body: string, ts?: number, type = 'image/jpeg'): Uint8Array {
  const head = `--frame\r\nContent-Type: ${type}\r\nContent-Length: ${enc.encode(body).length}\r\n${
    ts === undefined ? '' : `X-Timestamp: ${ts}\r\n`
  }\r\n`;
  return enc.encode(`${head}${body}\r\n`);
}

function concat(...chunks: Uint8Array[]): Uint8Array {
  const out = new Uint8Array(chunks.reduce((n, c) => n + c.length, 0));
  let at = 0;
  for (const c of chunks) {
    out.set(c, at);
    at += c.length;
  }
  return out;
}

const text = (b: Uint8Array) => new TextDecoder().decode(b);

describe('MjpegParser', () => {
  it('разбирает несколько частей из одного куска', () => {
    const parts = new MjpegParser().push(concat(part('AAA', 1), part('BBBB', 2)));
    expect(parts.map((p) => text(p.body))).toEqual(['AAA', 'BBBB']);
    expect(parts.map((p) => p.headers['x-timestamp'])).toEqual(['1', '2']);
    expect(parts[0].headers['content-type']).toBe('image/jpeg');
  });

  it('собирает часть, разрезанную сетью в любом месте', () => {
    const stream = concat(part('кадр-1', 10), part('кадр-2', 20));
    for (let cut = 1; cut < stream.length; cut++) {
      const parser = new MjpegParser();
      const got = [...parser.push(stream.slice(0, cut)), ...parser.push(stream.slice(cut))];
      expect(got.map((p) => text(p.body))).toEqual(['кадр-1', 'кадр-2']);
    }
  });

  it('тело может содержать \\r\\n\\r\\n — читается по Content-Length', () => {
    const [p] = new MjpegParser().push(part('a\r\n\r\nb', 1));
    expect(text(p.body)).toBe('a\r\n\r\nb');
  });

  it('отдаёт ошибку камеры последней частью', () => {
    const parts = new MjpegParser().push(concat(part('JPEG', 1), part('{"error":"Камера выключена"}', undefined, 'application/json')));
    expect(parts[1].headers['content-type']).toBe('application/json');
    expect(JSON.parse(text(parts[1].body))).toEqual({ error: 'Камера выключена' });
  });

  it('не ломается на части без Content-Length', () => {
    const broken = enc.encode('--frame\r\nContent-Type: image/jpeg\r\n\r\n');
    const parts = new MjpegParser().push(concat(broken, part('OK', 5)));
    expect(parts.map((p) => text(p.body))).toEqual(['OK']);
  });
});

describe('LagMeter', () => {
  it('не зависит от расхождения часов агента и браузера', () => {
    const lag = new LagMeter();
    // часы агента отстают на 1 час, сеть — 50 мс
    const skew = 3_600_000;
    expect(lag.observe(1_000 - skew, 1_050)).toBe(0);
    expect(lag.observe(1_100 - skew, 1_150)).toBe(0);
  });

  it('растёт, когда кадры приходят всё позже', () => {
    const lag = new LagMeter();
    lag.observe(0, 50);
    expect(lag.observe(1_000, 1_550)).toBe(500);
    expect(lag.observe(2_000, 5_050)).toBe(3_000);
  });
});
