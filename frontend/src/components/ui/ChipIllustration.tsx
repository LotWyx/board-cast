interface ChipIllustrationProps {
  /** Состояние стенда: free — зелёный, busy — оранжевый, off — приглушённый серый */
  state: 'free' | 'busy' | 'off';
  className?: string;
}

// чуть приглушённые оттенки и слабое свечение, чтобы картинка не перетягивала внимание
const COLOR = { free: '#34b85a', busy: '#d98530', off: 'rgba(255,255,255,0.4)' } as const;
const GLOW = { free: 'rgba(52,184,90,0.3)', busy: 'rgba(217,133,48,0.28)', off: undefined } as const;

/** Выводы по сторонам корпуса: 6 штук с равным шагом */
const PINS = [34, 44.4, 54.8, 65.2, 75.6, 86];

/** Процессор (ПЛИС) для карточек стендов: корпус с выводами, кристалл в центре окрашен по состоянию */
export function ChipIllustration({ state, className }: ChipIllustrationProps) {
  const color = COLOR[state];
  const glow = GLOW[state];
  const pin = 'rgba(255,255,255,0.38)';

  return (
    <svg viewBox="0 0 120 120" fill="none" shapeRendering="geometricPrecision" className={className} aria-hidden>
      {/* выводы */}
      <g stroke={pin} strokeWidth="3" strokeLinecap="round">
        {PINS.map((p) => (
          <g key={p}>
            <line x1={p} y1="10" x2={p} y2="20" />
            <line x1={p} y1="100" x2={p} y2="110" />
            <line x1="10" y1={p} x2="20" y2={p} />
            <line x1="100" y1={p} x2="110" y2={p} />
          </g>
        ))}
      </g>
      {/* корпус */}
      <rect x="20" y="20" width="80" height="80" rx="12" fill="#1b1e1b" stroke={pin} strokeWidth="2.5" />
      {/* метка первого вывода */}
      <circle cx="31" cy="31" r="3" fill={pin} />
      {/* кристалл */}
      <rect
        x="40"
        y="40"
        width="40"
        height="40"
        rx="7"
        fill={state === 'off' ? 'transparent' : `${color}1a`}
        stroke={color}
        strokeWidth="3.5"
        style={glow ? { filter: `drop-shadow(0 0 6px ${glow})` } : undefined}
      />
    </svg>
  );
}
