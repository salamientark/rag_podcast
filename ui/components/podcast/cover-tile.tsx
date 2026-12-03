import { coverGradient } from '@/lib/format';
import { cn } from '@/lib/utils';

interface CoverTileProps {
  slug: string;
  name: string;
  className?: string;
}

/** Stand-in for a cover image: a colour tile derived from the slug. */
export function CoverTile({ slug, name, className }: CoverTileProps) {
  return (
    <div
      aria-hidden
      style={{ backgroundImage: coverGradient(slug) }}
      className={cn(
        'flex aspect-square shrink-0 items-center justify-center rounded-2xl font-semibold text-white uppercase',
        className,
      )}
    >
      {[...name.trim()][0] ?? ''}
    </div>
  );
}
