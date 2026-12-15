interface BoardIllustrationProps {
  /** Зелёный кристалл — плата свободна / в работе */
  active?: boolean;
  /** Цвет кристалла по состоянию стенда (важнее active): зелёный, оранжевый, приглушённый */
  chip?: 'free' | 'busy' | 'off';
  /** Ряд светодиодов (как на экране входа) */
  leds?: boolean;
  /** Ножки у кристалла */
  pins?: boolean;
  /** dark — светлые линии для тёмной подложки, light — тёмные для светлой */
  tone?: 'dark' | 'light';
  /** Контрастнее и толще линии — для маленьких рисунков (карточки стендов) */
  bright?: boolean;
  className?: string;
}

const LED_PATTERN = [1, 1, 0, 1, 0, 0, 1, 1];
const PIN_OFFSETS = [-12, -6, 0, 6, 12];

export function BoardIllustration({
  active = false,
  chip: chipState,
  leds = false,
  pins = true,
  tone = 'dark',
  bright = false,
  className = '',
}: BoardIllustrationProps) {
  const light = tone === 'light';
  const state = chipState ?? (active ? 'free' : undefined);
  const chip =
    state === 'free' ? '#3DD466' : state === 'busy' ? '#F0902E' : light ? 'rgba(20,20,20,0.28)' : bright ? 'rgba(255,255,255,0.6)' : 'rgba(255,255,255,0.4)';
  const glow =
    state === 'free' ? 'drop-shadow(0 0 8px rgba(61,212,102,0.55))' : state === 'busy' ? 'drop-shadow(0 0 8px rgba(240,144,46,0.5))' : undefined;
  const line = light ? 'rgba(20,20,20,0.16)' : bright ? 'rgba(255,255,255,0.5)' : 'rgba(255,255,255,0.22)';
  const stroke = bright ? 2.25 : 1.5;

  return (
    <svg viewBox="0 0 220 130" fill="none" shapeRendering="geometricPrecision" className={className} aria-hidden>
      {/* корпус платы */}
      <rect x="1.5" y="1.5" width="217" height="127" rx="10" stroke={line} strokeWidth={stroke} />
      {/* разъём */}
      <rect x="16" y="14" width="30" height="16" rx="4" stroke={line} strokeWidth={stroke} />
      {leds && <circle cx="196" cy="24" r="9" stroke={line} strokeWidth="1.5" />}

      {/* кристалл ПЛИС */}
      {pins &&
        PIN_OFFSETS.map((o) => (
          <g key={o} stroke={line} strokeWidth={bright ? 1.8 : 1.2}>
            <line x1={110 + o} y1="30" x2={110 + o} y2="38" />
            <line x1={110 + o} y1="92" x2={110 + o} y2="100" />
            <line x1="76" y1={65 + o} x2="84" y2={65 + o} />
            <line x1="136" y1={65 + o} x2="144" y2={65 + o} />
          </g>
        ))}
      <rect
        x="84"
        y="38"
        width="52"
        height="54"
        rx="6"
        stroke={chip}
        strokeWidth={bright ? 3.5 : 2.5}
        style={glow ? { filter: glow } : undefined}
      />

      {/* нижняя шина / светодиоды */}
      {leds ? (
        LED_PATTERN.map((on, i) => (
          <rect
            key={i}
            x={20 + i * 14}
            y="108"
            width="9"
            height="9"
            rx="1.5"
            fill={on ? '#3DD466' : 'rgba(255,255,255,0.2)'}
          />
        ))
      ) : (
        // шина — отдельные сегменты с явными зазорами (пунктир со скруглёнными концами слипался)
        Array.from({ length: 9 }, (_, i) => (
          <rect
            key={i}
            x={20 + i * 11.5}
            y="110.5"
            width="7"
            height="3"
            rx="1.5"
            fill={light ? 'rgba(20,20,20,0.2)' : bright ? 'rgba(255,255,255,0.6)' : 'rgba(255,255,255,0.35)'}
          />
        ))
      )}
      {/* разъём справа от светодиодов — четыре отдельных контакта */}
      {leds &&
        Array.from({ length: 4 }, (_, i) => (
          <rect key={i} x={140 + i * 16} y="110" width="12" height="4" rx="2" fill="rgba(255,255,255,0.3)" />
        ))}
    </svg>
  );
}
