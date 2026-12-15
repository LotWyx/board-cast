import type { ReactNode } from 'react';

/** Фон #F3F4F3 с мягким зелёным свечением в углах, как на макете */
export function PageBackground({ children }: { children: ReactNode }) {
  return <div className="min-h-dvh bg-surface bg-page-glow font-sans text-ink">{children}</div>;
}
