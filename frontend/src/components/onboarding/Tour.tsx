import { useCallback, useEffect, useId, useLayoutEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { Button } from '../ui/Button';
import { cn } from '../../lib/cn';

/**
 * Обучение «прожектором» (spotlight onboarding): страница затемняется, нужный элемент
 * подсвечивается вырезом, рядом — карточка с пояснением и кнопками «Назад / Далее».
 *
 * Элементы помечаются атрибутом data-tour="…". Шаги, чьих элементов на странице нет
 * (например, у занятых стендов нет кнопки «Начать работу»), пропускаются.
 * Обучение показывается один раз для каждого пользователя: пройденным оно считается, как
 * только показан первый шаг — перезагрузка или уход со страницы посередине не запускают
 * его заново. Повторить — replayTour() (кнопка «Как пользоваться»).
 */
export interface TourStep {
  /** значение атрибута data-tour у подсвечиваемого элемента */
  target: string;
  title: string;
  text: string;
}

interface TourProps {
  /** имя обучения: свой прогресс у каждой страницы */
  id: string;
  /** логин пользователя: у каждого пользователя обучение показывается отдельно */
  user: string;
  steps: TourStep[];
}

const REPLAY_EVENT = 'boardcast:tour-replay';
const storageKey = (id: string, user: string) => `boardcast.tour.${id}.${user}`;

/** Показать обучение текущей страницы ещё раз */
export function replayTour() {
  window.dispatchEvent(new Event(REPLAY_EVENT));
}

/** Первый видимый элемент с нужной меткой (у шапки, например, есть отдельные версии для телефона и компьютера) */
function findTarget(target: string): HTMLElement | null {
  for (const el of document.querySelectorAll<HTMLElement>(`[data-tour="${target}"]`)) {
    const r = el.getBoundingClientRect();
    if (r.width > 0 && r.height > 0) return el;
  }
  return null;
}

interface Box {
  top: number;
  left: number;
  width: number;
  height: number;
  radius: number;
}

const PAD = 8; // отступ подсветки вокруг элемента
const GAP = 14; // расстояние от подсветки до карточки
const CARD_W = 360;

export function Tour({ id, user, steps }: TourProps) {
  const titleId = useId();
  const [active, setActive] = useState<{ steps: TourStep[]; index: number } | null>(null);
  const [box, setBox] = useState<Box | null>(null);
  const [cardH, setCardH] = useState(0);
  const cardRef = useRef<HTMLDivElement>(null);
  const nextRef = useRef<HTMLButtonElement>(null);
  const stepsRef = useRef(steps);
  stepsRef.current = steps;
  const markSeen = useCallback(() => {
    try {
      localStorage.setItem(storageKey(id, user), '1');
    } catch {
      /* приватный режим — обучение просто покажется ещё раз */
    }
  }, [id, user]);
  const markSeenRef = useRef(markSeen);
  markSeenRef.current = markSeen;
  // запуск, который ещё ждёт элементов страницы: автоматический или по кнопке — один на всех
  const pendingRef = useRef<(() => void) | null>(null);

  /** Ждём, пока на странице появятся элементы (данные загружаются), и запускаем */
  const start = useCallback(() => {
    pendingRef.current?.();
    let tries = 0;
    let timer = 0;
    const attempt = () => {
      const available = stepsRef.current.filter((s) => findTarget(s.target));
      if (available.length > 0) {
        // небольшая пауза — пусть страница доиграет анимацию появления
        timer = window.setTimeout(() => {
          markSeenRef.current();
          setActive({ steps: available, index: 0 });
        }, 500);
        return;
      }
      if (++tries < 30) timer = window.setTimeout(attempt, 300);
    };
    attempt();
    const cancel = () => window.clearTimeout(timer);
    pendingRef.current = cancel;
    return cancel;
  }, []);

  // автоматический запуск — один раз для пользователя
  useEffect(() => {
    if (!user) return;
    try {
      if (localStorage.getItem(storageKey(id, user))) return;
    } catch {
      return;
    }
    return start();
  }, [id, user, start]);

  // повтор по кнопке «Как пользоваться»
  useEffect(() => {
    let cancel: (() => void) | undefined;
    const onReplay = () => {
      cancel?.();
      cancel = start();
    };
    window.addEventListener(REPLAY_EVENT, onReplay);
    return () => {
      cancel?.();
      window.removeEventListener(REPLAY_EVENT, onReplay);
    };
  }, [start]);

  const finish = useCallback(() => {
    markSeen();
    setActive(null);
    setBox(null);
  }, [markSeen]);

  const step = active ? active.steps[active.index] : null;

  const go = (dir: 1 | -1) => {
    if (!active) return;
    const index = active.index + dir;
    if (index >= active.steps.length) return finish();
    if (index < 0) return;
    setActive({ ...active, index });
  };

  // прокрутить к элементу и следить за его положением (прокрутка, изменение размеров)
  useEffect(() => {
    if (!step) return;
    const el = findTarget(step.target);
    if (!el) {
      finish();
      return;
    }
    el.scrollIntoView({ block: 'center', behavior: 'smooth' });
    const radius = parseFloat(getComputedStyle(el).borderTopLeftRadius) || 16;
    let frame = 0;
    const track = () => {
      const r = el.getBoundingClientRect();
      setBox((prev) =>
        prev && prev.top === r.top && prev.left === r.left && prev.width === r.width && prev.height === r.height
          ? prev
          : { top: r.top, left: r.left, width: r.width, height: r.height, radius },
      );
      frame = requestAnimationFrame(track);
    };
    track();
    return () => cancelAnimationFrame(frame);
  }, [step, finish]);

  useLayoutEffect(() => {
    if (cardRef.current) setCardH(cardRef.current.offsetHeight);
  });

  useEffect(() => {
    if (step) nextRef.current?.focus({ preventScroll: true });
  }, [step]);

  // клавиатура: Esc — закрыть, ←/→ — листать
  useEffect(() => {
    if (!active) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') finish();
      if (e.key === 'ArrowRight') go(1);
      if (e.key === 'ArrowLeft') go(-1);
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  });

  if (!active || !step) return null;

  const last = active.index === active.steps.length - 1;

  // где поставить карточку: под элементом, если там хватает места, иначе над ним
  const vw = window.innerWidth;
  const vh = window.innerHeight;
  const cardW = Math.min(CARD_W, vw - 24);
  let cardTop = vh / 2 - cardH / 2;
  let cardLeft = vw / 2 - cardW / 2;
  if (box) {
    const below = box.top + box.height + PAD + GAP;
    const above = box.top - PAD - GAP - cardH;
    cardTop = below + cardH <= vh - 12 ? below : above >= 12 ? above : Math.max(12, vh - cardH - 12);
    cardLeft = Math.min(Math.max(12, box.left + box.width / 2 - cardW / 2), vw - cardW - 12);
  }

  return createPortal(
    <div className="fixed inset-0 z-[70]" role="presentation">
      {/* затемнение с вырезом: огромная тень вокруг подсвеченного прямоугольника */}
      <div
        aria-hidden
        className="pointer-events-auto fixed rounded-[20px] ring-2 ring-brand-light/80 transition-all duration-500 ease-smooth animate-[fade-in_0.3s_ease-out_both]"
        style={
          box
            ? {
                top: box.top - PAD,
                left: box.left - PAD,
                width: box.width + PAD * 2,
                height: box.height + PAD * 2,
                borderRadius: box.radius + PAD,
                boxShadow: '0 0 0 9999px rgb(14 18 14 / 0.66), 0 0 40px 4px rgb(61 212 102 / 0.25)',
              }
            : { inset: '50%', boxShadow: '0 0 0 9999px rgb(14 18 14 / 0.66)' }
        }
      />

      <div
        ref={cardRef}
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        className="fixed rounded-[24px] bg-white p-5 text-ink shadow-pop transition-[top,left] duration-500 ease-smooth"
        style={{ top: cardTop, left: cardLeft, width: cardW }}
      >
        <div key={active.index} className="animate-[fade-in_0.35s_ease-out_both]">
          <div className="flex items-center justify-between gap-3">
            <span className="text-[13px] font-semibold text-muted tabular-nums">
              Шаг {active.index + 1} из {active.steps.length}
            </span>
            <span aria-hidden className="flex gap-1">
              {active.steps.map((s, i) => (
                <span
                  key={s.target}
                  className={cn(
                    'h-1.5 rounded-full transition-all duration-300',
                    i === active.index ? 'w-5 bg-brand' : 'w-1.5 bg-ink/15',
                  )}
                />
              ))}
            </span>
          </div>
          <h2 id={titleId} className="mt-3 text-lg font-bold leading-6 tracking-[-0.01em]">
            {step.title}
          </h2>
          <p className="mt-1.5 text-[15px] leading-6 text-muted">{step.text}</p>
        </div>

        <div className="mt-5 flex items-center gap-2">
          <button
            type="button"
            onClick={finish}
            className="focus-ring mr-auto cursor-pointer rounded-full px-2 py-2 text-[15px] font-semibold text-muted transition-colors hover:text-ink"
          >
            Пропустить
          </button>
          {active.index > 0 && (
            <Button variant="outline" size="sm" onClick={() => go(-1)}>
              Назад
            </Button>
          )}
          <Button ref={nextRef} size="sm" onClick={() => go(1)}>
            {last ? 'Готово' : 'Далее'}
          </Button>
        </div>
      </div>
    </div>,
    document.body,
  );
}
