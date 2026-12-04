import { coverGradient } from '@/lib/format';
import { cn } from '@/lib/utils';

interface CoverTileProps {
  slug: string;
  name: string;
  /** Cover image when the catalog has one. */
  imageUrl?: string | null;
  className?: string;
}

/**
 * Podcast cover. Without an image, a colour tile derived from the slug with
 * the first letter of the name.
 */
export function CoverTile({ slug, name, imageUrl, className }: CoverTileProps) {
  const shape = 'aspect-square shrink-0 rounded-2xl';
  if (imageUrl) {
    return (
      // biome-ignore lint/performance/noImgElement: covers come from arbitrary podcast hosts, which next/image would need listed one by one
      <img
        src={imageUrl}
        alt=""
        loading="lazy"
        draggable={false}
        className={cn(shape, 'bg-muted object-cover', className)}
      />
    );
  }
  return (
    <div
      aria-hidden
      style={{ backgroundImage: coverGradient(slug) }}
      className={cn(
        shape,
        'flex items-center justify-center font-semibold text-white uppercase',
        className,
      )}
    >
      {[...name.trim()][0] ?? ''}
    </div>
  );
}
