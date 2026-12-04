import Link from 'next/link';
import { copy } from '@/lib/copy/fr';
import { formatDate } from '@/lib/format';
import type { PodcastSummary } from '@/lib/podcast/schemas';
import { CoverTile } from './cover-tile';

export function PodcastGrid({ podcasts }: { podcasts: PodcastSummary[] }) {
  if (podcasts.length === 0) {
    return <p className="text-muted-foreground">{copy.catalog.empty}</p>;
  }
  return (
    <ul className="grid gap-3 sm:grid-cols-2">
      {podcasts.map((podcast) => (
        <li key={podcast.slug}>
          <Link
            href={`/podcasts/${encodeURIComponent(podcast.slug)}`}
            data-testid="podcast-card"
            className="flex items-center gap-4 rounded-2xl border bg-card p-4 transition-colors hover:bg-muted/60"
          >
            <CoverTile
              slug={podcast.slug}
              name={podcast.name}
              imageUrl={podcast.cover_url}
              className="size-16 text-2xl"
            />
            <div className="flex min-w-0 flex-col gap-0.5">
              <span className="truncate font-semibold tracking-tight">
                {podcast.name}
              </span>
              <span className="text-sm text-muted-foreground">
                {copy.catalog.episodeCount(podcast.episode_count)}
              </span>
              {podcast.latest_published && (
                <span className="truncate text-xs text-muted-foreground">
                  {copy.catalog.latest(formatDate(podcast.latest_published))}
                </span>
              )}
            </div>
          </Link>
        </li>
      ))}
    </ul>
  );
}
