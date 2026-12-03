'use client';

import { PlayIcon } from 'lucide-react';
import { useEpisodePlayer } from '@/components/player/use-episode-player';
import { copy } from '@/lib/copy/fr';
import type { EpisodeTrack } from '@/lib/player/track';

export function ListenButton({ track }: { track: EpisodeTrack }) {
  const { playAt } = useEpisodePlayer();
  return (
    <button
      type="button"
      data-testid="listen"
      onClick={() => playAt(track, 0)}
      className="inline-flex w-fit items-center gap-2 rounded-full bg-foreground px-4 py-1.5 text-sm font-medium text-background hover:bg-foreground/85"
    >
      <PlayIcon className="size-3.5 fill-current" aria-hidden />
      {copy.episode.listen}
    </button>
  );
}
