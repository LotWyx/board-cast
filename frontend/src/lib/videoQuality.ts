/**
 * Автонастройка качества видео с камеры стенда под скорость сети.
 *
 * Агент кодирует кадры под запрос (ширина, качество JPEG, кадров/с), поэтому качество —
 * это просто параметры запроса /board/video. Контроллер смотрит на каждый кадр:
 *  - отставание (по времени съёмки, LagMeter) и сколько байт реально приходит в секунду;
 *  - отставание растёт (сеть не успевает) — уровень ниже, сразу на тот, что пролезет
 *    в измеренную скорость; большое отставание — то же, плюс подсказка «перешли к живому»;
 *  - давно без отставаний — пробует уровень выше. Не вышло — следующая попытка на этот
 *    уровень позже (интервал удваивается), чтобы не дёргать качество на медленной сети.
 * Удачный уровень запоминается в браузере: следующее подключение начинается с него.
 */

export interface VideoLevel {
  /** Ширина кадра, px (высота — по пропорциям камеры) */
  width: number;
  /** Качество JPEG, 20–95 */
  quality: number;
  fps: number;
  /** Сколько КБ занимает кадр (замерено на 720p-камере, обычная сцена) — для прогноза трафика */
  kb: number;
}

/** От лучшего к худшему. Сначала жертвуем качеством, потом разрешением, частоту — в последнюю очередь */
export const VIDEO_LEVELS: VideoLevel[] = [
  { width: 1280, quality: 70, fps: 30, kb: 69 }, // ~17 Мбит/с
  { width: 1280, quality: 60, fps: 30, kb: 55 }, // ~13,5
  { width: 960, quality: 60, fps: 30, kb: 32 }, //  ~8
  { width: 960, quality: 60, fps: 15, kb: 32 }, //  ~4
  { width: 640, quality: 60, fps: 15, kb: 17 }, //  ~2,1
  { width: 640, quality: 55, fps: 10, kb: 16 }, //  ~1,3
  { width: 640, quality: 50, fps: 5, kb: 16 }, //   ~0,7
  { width: 480, quality: 50, fps: 2, kb: 10 }, //   ~0,2
];

/** «720p · 30 кадр/с» — для подписи на видео */
export function levelLabel(level: VideoLevel): string {
  return `${Math.round((level.width * 9) / 16)}p · ${level.fps.toLocaleString('ru-RU')} кадр/с`;
}

/** Отстало больше — рвём соединение, показываем живой кадр и сообщаем об этом */
export const CATCH_UP_LAG_MS = 1_500;
/** Отставание держится выше этого SLOW_FOR_MS подряд — сеть не успевает, уровень ниже */
const SLOW_LAG_MS = 500;
const SLOW_FOR_MS = 1_000;
/** Отставание ниже этого — сеть успевает */
const CALM_LAG_MS = 250;
/** Попытка поднять качество — через столько спокойной работы; неудачная — интервал до этого уровня ×2 */
const PROBE_FIRST_MS = 8_000;
const PROBE_MAX_MS = 120_000;
/** Попытка удачная, если столько продержались без снижения */
const PROBE_OK_MS = 15_000;
/** Окно, за которое считаем скорость приёма */
const RATE_WINDOW_MS = 2_000;
/** Берём уровень, которому хватает этой доли измеренной скорости (запас на колебания сети) */
const HEADROOM = 0.85;
/** Скорость приёма считаем, когда мерили хотя бы столько */
const RATE_MIN_MS = 250;

export type QualityDecision =
  | { action: 'keep' }
  /** Переподключиться с уровнем level. catchUp — видео сильно отстало, сказать об этом */
  | { action: 'switch'; level: number; reason: 'catchUp' | 'slow' | 'probe' };

export class VideoQuality {
  level: number;
  private readonly levels: VideoLevel[];
  private connectedAt = 0;
  private slowSince: number | null = null;
  private calmSince: number | null = null;
  /** Через сколько спокойной работы пробовать уровень (индекс); нет — PROBE_FIRST_MS */
  private probeDelay = new Map<number, number>();
  /** Когда последний раз пробовали уровень выше (для «неудачной попытки») */
  private probedAt: number | null = null;
  /** Принятые байты за последние RATE_WINDOW_MS: [время, байт] */
  private received: [number, number][] = [];
  /** Во сколько раз реальные кадры больше табличных (сцена сложнее/проще) */
  private sizeScale = 1;

  constructor(start = 0, levels = VIDEO_LEVELS) {
    this.levels = levels;
    this.level = Math.min(Math.max(0, Math.round(start)), levels.length - 1);
  }

  get current(): VideoLevel {
    return this.levels[this.level];
  }

  get reduced(): boolean {
    return this.level > 0;
  }

  /** Не в середине попытки поднять качество — уровень можно запомнить */
  get settled(): boolean {
    return this.probedAt === null;
  }

  /** Новое соединение (с уровнем this.level) */
  connected(now: number) {
    this.connectedAt = now;
    this.slowSince = null;
    this.calmSince = now;
    this.received = [];
  }

  /** Пришли байты потока (любой кусок, не только целый кадр) */
  bytes(n: number, now: number) {
    this.received.push([now, n]);
    while (this.received.length && this.received[0][0] < now - RATE_WINDOW_MS) this.received.shift();
  }

  /** Скорость приёма, байт/с; null — мерили слишком мало */
  rate(now: number): number | null {
    const span = Math.min(RATE_WINDOW_MS, now - this.connectedAt);
    if (span < RATE_MIN_MS) return null;
    return (this.received.reduce((sum, [, n]) => sum + n, 0) * 1000) / span;
  }

  /** Прогноз трафика уровня, байт/с */
  private cost(i: number): number {
    const l = this.levels[i];
    return l.kb * 1024 * this.sizeScale * l.fps;
  }

  /** Лучший уровень хуже текущего, который пролезет в измеренную скорость */
  private lower(now: number): number {
    const rate = this.rate(now);
    let next = this.level + 1;
    if (rate !== null) while (next < this.levels.length - 1 && this.cost(next) > rate * HEADROOM) next++;
    return Math.min(next, this.levels.length - 1);
  }

  /** Целый кадр: размер, отставание (мс). Решает, остаться или переключиться */
  frame(size: number, lagMs: number, now: number): QualityDecision {
    this.sizeScale = 0.9 * this.sizeScale + 0.1 * (size / (this.current.kb * 1024));
    const bottom = this.level >= this.levels.length - 1;

    if (lagMs > CATCH_UP_LAG_MS) return this.down(now, 'catchUp', bottom);

    if (lagMs > SLOW_LAG_MS) {
      this.calmSince = null;
      this.slowSince ??= now;
      if (now - this.slowSince >= SLOW_FOR_MS && !bottom) return this.down(now, 'slow', false);
      return { action: 'keep' };
    }
    this.slowSince = null;
    if (lagMs > CALM_LAG_MS) {
      this.calmSince = null;
      return { action: 'keep' };
    }
    this.calmSince ??= now;

    if (this.probedAt !== null && now - this.probedAt >= PROBE_OK_MS) {
      // попытка удалась — на этот уровень снова можно быстро
      this.probedAt = null;
      this.probeDelay.delete(this.level);
    }
    const up = this.level - 1;
    if (up >= 0 && now - this.calmSince >= (this.probeDelay.get(up) ?? PROBE_FIRST_MS)) {
      this.level -= 1;
      this.probedAt = now;
      return { action: 'switch', level: this.level, reason: 'probe' };
    }
    return { action: 'keep' };
  }

  private down(now: number, reason: 'catchUp' | 'slow', bottom: boolean): QualityDecision {
    if (this.probedAt !== null && now - this.probedAt < PROBE_OK_MS) {
      // только что подняли — не потянули: следующая попытка на этот уровень позже
      const delay = this.probeDelay.get(this.level) ?? PROBE_FIRST_MS;
      this.probeDelay.set(this.level, Math.min(delay * 2, PROBE_MAX_MS));
    }
    this.probedAt = null;
    if (!bottom) this.level = this.lower(now);
    return { action: 'switch', level: this.level, reason };
  }
}

const STORE_KEY = 'boardcast.videoLevel';

/** Уровень, с которого начинать: последний удачный в этом браузере */
export function savedLevel(): number {
  const n = Number(localStorage.getItem(STORE_KEY));
  return Number.isInteger(n) && n >= 0 && n < VIDEO_LEVELS.length ? n : 0;
}

export function saveLevel(level: number) {
  try {
    localStorage.setItem(STORE_KEY, String(level));
  } catch {
    /* приватный режим — не страшно */
  }
}
