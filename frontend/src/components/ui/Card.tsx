import type { ComponentPropsWithoutRef, ElementType, ReactNode } from 'react';
import { cn } from '../../lib/cn';

type CardProps<T extends ElementType> = {
  as?: T;
  /** Внутренние отступы: `md` — панели, `lg` — формы входа, `none` — карточка задаёт сама */
  padding?: 'none' | 'md' | 'lg';
  elevation?: 'card' | 'pop';
  className?: string;
  children: ReactNode;
} & Omit<ComponentPropsWithoutRef<T>, 'as' | 'className' | 'children'>;

const paddings = {
  none: '',
  md: 'p-5 sm:p-6 lg:p-7',
  lg: 'p-6 sm:p-10',
};

/** Белая карточка макета: радиус 28 px, мягкая тень */
export function Card<T extends ElementType = 'section'>({
  as,
  padding = 'md',
  elevation = 'card',
  className,
  children,
  ...rest
}: CardProps<T>) {
  const Tag = as ?? 'section';
  return (
    <Tag
      className={cn('rounded-card bg-white', elevation === 'pop' ? 'shadow-pop' : 'shadow-card', paddings[padding], className)}
      {...rest}
    >
      {children}
    </Tag>
  );
}

interface CardHeaderProps {
  title: ReactNode;
  titleId?: string;
  aside?: ReactNode;
}

export function CardHeader({ title, titleId, aside }: CardHeaderProps) {
  return (
    <header className="flex flex-wrap items-center justify-between gap-2">
      <h2 id={titleId} className="text-[22px] font-bold leading-7 tracking-[-0.01em]">
        {title}
      </h2>
      {aside}
    </header>
  );
}
