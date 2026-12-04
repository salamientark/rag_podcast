import { ChevronRightIcon } from 'lucide-react';
import Link from 'next/link';
import { copy } from '@/lib/copy/fr';
import { formatDate } from '@/lib/format';
import { episodeHref } from '@/lib/player/track';
import type { EpisodeListItem } from '@/lib/podcast/schemas';

interface EpisodeListProps {
  slug: string;
  episodes: EpisodeListItem[];
}

export function EpisodeList({ slug, episodes }: EpisodeListProps) {
  if (episodes.length === 0) {
    return <p className="text-muted-foreground">{copy.podcast.empty}</p>;
  }
  return (
    <ul className="divide-y overflow-hidden rounded-2xl border">
      {episodes.map((episode) => (
        <li key={episode.number}>
          <Link
            href={episodeHref(slug, episode.number)}
            data-testid="episode-row"
            className="flex items-center gap-4 px-4 py-3.5 hover:bg-muted/60 sm:px-5"
          >
            <span className="w-9 shrink-0 text-sm font-semibold text-brand tabular-nums">
              {episode.number}
            </span>
            <span className="flex min-w-0 flex-1 flex-col gap-0.5">
              <span className="text-[15px] leading-snug font-medium">
                {episode.title}
              </span>
              <span className="flex flex-wrap items-center gap-x-2 text-xs text-muted-foreground">
                {formatDate(episode.published_date)}
                {!episode.has_transcript && (
                  <span className="rounded-full bg-muted px-2 py-0.5">
                    {copy.podcast.noTranscript}
                  </span>
                )}
              </span>
            </span>
            <ChevronRightIcon
              className="size-4 shrink-0 text-muted-foreground"
              aria-hidden
            />
          </Link>
        </li>
      ))}
    </ul>
  );
}
