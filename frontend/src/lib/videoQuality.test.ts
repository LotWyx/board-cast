import { beforeEach, describe, expect, it, vi } from 'vitest';
import { VIDEO_LEVELS, VideoQuality, levelLabel, saveLevel, savedLevel } from './videoQuality';

/**
 * Симуляция: сеть пропускает `capacity` байт/с, поток идёт на уровне q.level.
 * Кадры каждые 1000/fps мс; если поток толще сети, отставание растёт.
 * Возвращает решения контроллера (переключения) за `ms` миллисекунд.
 */
function simulate(q: VideoQuality, capacity: number, ms: number, start = 0) {
  const switches: { at: number; level: number; reason: string }[] = [];
  let now = start;
  const end = start + ms;
  while (now < end) {
    q.connected(now);
    let lag = 0;
    let t = now;
    for (;;) {
      const level = VIDEO_LEVELS[q.level];
      const size = level.kb * 1024;
      const gap = 1000 / level.fps;
      // сколько времени этот кадр идёт по сети сверх интервала между кадрами
      lag = Math.max(0, lag + (size / capacity) * 1000 - gap);
      t += gap;
      const received = Math.min(size, (capacity * gap) / 1000);
      q.bytes(received, t);
      const d = q.frame(size, lag, t);
      if (d.action === 'switch') {
        switches.push({ at: t, level: d.level, reason: d.reason });
        break;
      }
      if (t >= end) break;
    }
    now = t;
  }
  return switches;
}

const MBIT = 1_000_000 / 8;

describe('VideoQuality', () => {
  it('на быстрой сети остаётся на 720p 30 кадр/с', () => {
    const q = new VideoQuality(0);
    expect(simulate(q, 100 * MBIT, 60_000)).toEqual([]);
    expect(q.level).toBe(0);
  });

  it('на медленной сети сразу опускается до уровня, который пролезает', () => {
    const q = new VideoQuality(0);
    const switches = simulate(q, 3 * MBIT, 5_000);
    expect(switches.length).toBeGreaterThan(0);
    expect(switches.length).toBeLessThanOrEqual(2);
    const kbps = (l: number) => VIDEO_LEVELS[l].kb * 1024 * VIDEO_LEVELS[l].fps;
    expect(kbps(q.level)).toBeLessThanOrEqual(3 * MBIT);
    expect(q.level).toBeLessThanOrEqual(4); // не проваливается ниже нужного
  });

  it('большое отставание — переход к живому кадру с подсказкой', () => {
    const q = new VideoQuality(0);
    q.connected(0);
    expect(q.frame(69 * 1024, 2_000, 1_000)).toMatchObject({ action: 'switch', reason: 'catchUp' });
    expect(q.level).toBeGreaterThan(0);
  });

  it('короткий всплеск отставания не снижает качество', () => {
    const q = new VideoQuality(0);
    q.connected(0);
    expect(q.frame(69 * 1024, 700, 100).action).toBe('keep');
    expect(q.frame(69 * 1024, 700, 600).action).toBe('keep');
    expect(q.frame(69 * 1024, 100, 700).action).toBe('keep');
    expect(q.frame(69 * 1024, 700, 1_300).action).toBe('keep');
    expect(q.level).toBe(0);
  });

  it('сеть стала быстрее — поднимается обратно до 720p 30', () => {
    const q = new VideoQuality(5);
    simulate(q, 100 * MBIT, 120_000);
    expect(q.level).toBe(0);
  });

  it('неудачные попытки поднять качество становятся реже', () => {
    // 5 Мбит/с: уровень 3 (~4 Мбит/с) пролезает, уровень 2 (~8) — нет
    const q = new VideoQuality(3);
    const switches = simulate(q, 5 * MBIT, 600_000);
    const probes = switches.filter((s) => s.reason === 'probe').map((s) => s.at);
    const gaps = probes.slice(1).map((at, i) => at - probes[i]);
    expect(probes.length).toBeGreaterThan(2);
    expect(probes.length).toBeLessThan(15);
    expect(gaps[gaps.length - 1]).toBeGreaterThan(gaps[0] * 3);
    expect(q.level).toBeGreaterThanOrEqual(3);
  });

  it('подпись уровня', () => {
    expect(levelLabel(VIDEO_LEVELS[0])).toBe('720p · 30 кадр/с');
    expect(levelLabel(VIDEO_LEVELS[3])).toBe('540p · 15 кадр/с');
  });
});

describe('запомненный уровень', () => {
  beforeEach(() => {
    const map = new Map<string, string>();
    vi.stubGlobal('localStorage', {
      getItem: (k: string) => map.get(k) ?? null,
      setItem: (k: string, v: string) => void map.set(k, v),
    });
  });

  it('по умолчанию — лучший, иначе — последний удачный', () => {
    expect(savedLevel()).toBe(0);
    saveLevel(3);
    expect(savedLevel()).toBe(3);
    localStorage.setItem('boardcast.videoLevel', '99');
    expect(savedLevel()).toBe(0);
  });
});
