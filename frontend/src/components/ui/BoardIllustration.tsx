interface BoardIllustrationProps {
  /** Зелёный кристалл — плата свободна / в работе */
  active?: boolean;
  /** Ряд светодиодов (как на экране входа) */
  leds?: boolean;
  /** Ножки у кристалла */
  pins?: boolean;
  /** dark — светлые линии для тёмной подложки, light — тёмные для светлой */
  tone?: 'dark' | 'light';
  className?: string;
}

const LED_PATTERN = [1, 1, 0, 1, 0, 0, 1, 1];
const PIN_OFFSETS = [-12, -6, 0, 6, 12];

export function BoardIllustration({
  active = false,
  leds = false,
  pins = true,
  tone = 'dark',
  className = '',
}: BoardIllustrationProps) {
  const light = tone === 'light';
  const chip = active ? '#3DD466' : light ? 'rgba(20,20,20,0.28)' : 'rgba(255,255,255,0.55)';
  const line = light ? 'rgba(20,20,20,0.16)' : 'rgba(255,255,255,0.22)';

  return (
    <svg viewBox="0 0 220 130" fill="none" className={className} aria-hidden>
      {/* корпус платы */}
      <rect x="1" y="1" width="218" height="128" rx="10" stroke={line} strokeWidth="1.5" />
      {/* разъём */}
      <rect x="16" y="14" width="30" height="16" rx="4" stroke={line} strokeWidth="1.5" />
      {leds && <circle cx="196" cy="24" r="9" stroke={line} strokeWidth="1.5" />}

      {/* кристалл ПЛИС */}
      {pins &&
        PIN_OFFSETS.map((o) => (
          <g key={o} stroke={line} strokeWidth="1.2">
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
        strokeWidth="2.5"
        style={active ? { filter: 'drop-shadow(0 0 8px rgba(61,212,102,0.55))' } : undefined}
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
        <line
          x1="20"
          y1="112"
          x2="122"
          y2="112"
          stroke={light ? 'rgba(20,20,20,0.2)' : 'rgba(255,255,255,0.35)'}
          strokeWidth="3"
          strokeDasharray="6 3"
          strokeLinecap="round"
        />
      )}
      {leds && (
        <line
          x1="140"
          y1="112"
          x2="200"
          y2="112"
          stroke="rgba(255,255,255,0.3)"
          strokeWidth="4"
          strokeDasharray="12 3"
          strokeLinecap="round"
        />
      )}
    </svg>
  );
}
