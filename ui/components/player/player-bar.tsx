'use client';

import Link from 'next/link';
import {
  AudioPlayerButton,
  AudioPlayerDuration,
  AudioPlayerProgress,
  AudioPlayerSpeed,
  AudioPlayerTime,
  useAudioPlayer,
} from '@/components/ui/audio-player';
import { copy } from '@/lib/copy/fr';
import { type EpisodeTrack, episodeHref } from '@/lib/player/track';

export function PlayerBar() {
  const player = useAudioPlayer<EpisodeTrack>();
  const track = player.activeItem?.data;
  if (!track) {
    return null;
  }

  return (
    <section
      aria-label={copy.player.regionLabel}
      data-testid="player-bar"
      className="fixed inset-x-0 bottom-0 z-30 border-t bg-background/95 backdrop-blur"
    >
      <div className="mx-auto flex max-w-5xl flex-col gap-1 px-4 py-2 sm:h-16 sm:flex-row sm:items-center sm:gap-4 sm:px-6 sm:py-0">
        <Link
          href={episodeHref(track.slug, track.number)}
          title={copy.player.openEpisode}
          className="flex min-w-0 flex-col hover:underline sm:order-2 sm:w-56"
        >
          <span className="truncate text-sm font-medium">{track.title}</span>
          <span className="hidden truncate text-xs text-muted-foreground sm:block">
            {track.podcast}
          </span>
        </Link>
        <div className="flex min-w-0 flex-1 items-center gap-3 sm:contents">
          <AudioPlayerButton className="shrink-0 rounded-full sm:order-1" />
          <AudioPlayerTime
            className="text-xs text-muted-foreground tabular-nums sm:order-3"
            data-testid="player-time"
          />
          <AudioPlayerProgress className="min-w-0 flex-1 sm:order-4" />
          <AudioPlayerDuration className="hidden text-xs text-muted-foreground tabular-nums sm:order-5 sm:block" />
          <AudioPlayerSpeed className="sm:order-6" />
        </div>
      </div>
      {player.error && (
        <p role="alert" className="pb-2 text-center text-xs text-destructive">
          {copy.player.error}
        </p>
      )}
    </section>
  );
}
