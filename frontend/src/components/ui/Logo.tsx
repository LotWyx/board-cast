import tpuLogoUrl from '../../assets/tpu-logo.svg';
import tpuMarkUrl from '../../assets/tpu-mark.svg';
import { cn } from '../../lib/cn';

/**
 * Официальные файлы ТПУ из брендпака «Лого на белом»:
 *  - tpu-logo.svg — «ТПУ лого цвет14» (знак + «Томский политех» в строку)
 *  - tpu-mark.svg — «ТПУ лого цвет4» (только знак)
 * Оба рассчитаны на светлую подложку — на тёмном фоне используйте `pill`.
 */

export function TpuMark({ className }: { className?: string }) {
  return (
    <img src={tpuMarkUrl} alt="" aria-hidden draggable={false} className={cn('size-8 object-contain', className)} />
  );
}

interface TpuLogoProps {
  className?: string;
  /** Белая «пилюля» для тёмного фона */
  pill?: boolean;
}

export function TpuLogo({ className, pill = false }: TpuLogoProps) {
  return (
    <span
      className={cn(
        'inline-flex items-center',
        pill && 'rounded-full bg-white px-5 py-3 shadow-[0_8px_24px_rgb(0_0_0/0.25)]',
        className,
      )}
    >
      <img src={tpuLogoUrl} alt="Томский политех" width={124} height={32} draggable={false} className="h-8 w-auto shrink-0" />
    </span>
  );
}

export function BoardCastWordmark({ className }: { className?: string }) {
  return (
    <span className={cn('text-lg font-bold tracking-[-0.01em]', className)}>
      <span className="text-ink">Board</span>
      <span className="text-brand-text">Cast</span>
    </span>
  );
}
