import { clsx, type ClassValue } from 'clsx';
import { extendTailwindMerge } from 'tailwind-merge';

// Сообщаем tailwind-merge о наших токенах, иначе `shadow-card` он примет за цвет тени
const twMerge = extendTailwindMerge({
  extend: {
    theme: {
      shadow: ['card', 'pop', 'nav', 'brand', 'brand-hover', 'dark'],
      radius: ['card', 'panel'],
    },
    classGroups: {
      'bg-image': ['bg-brand-gradient', 'bg-forest-gradient', 'bg-page-glow'],
    },
  },
});

/** Склеивает классы и разрешает конфликты Tailwind (последний выигрывает). */
export function cn(...inputs: ClassValue[]): string {
  return twMerge(clsx(inputs));
}
