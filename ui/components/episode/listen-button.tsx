'use client';

import { PlayIcon } from 'lucide-react';
import { useEpisodePlayer } from '@/components/player/use-episode-player';
import { copy } from '@/lib/copy/fr';
import type { EpisodeTrack } from '@/lib/player/track';

export function ListenButton({ track }: { track: EpisodeTrack }) {
  const { playAt, player } = useEpisodePlayer();
  // An episode already in the player resumes where it is, not from zero.
  const listen = () => {
    const current = player.isItemActive(track.id)
      ? (player.ref.current?.currentTime ?? 0)
      : 0;
    playAt(track, current);
  };
  return (
    <button
      type="button"
      data-testid="listen"
      onClick={listen}
      className="inline-flex w-fit items-center gap-2 rounded-full bg-foreground px-4 py-1.5 text-sm font-medium text-background hover:bg-foreground/85"
    >
      <PlayIcon className="size-3.5 fill-current" aria-hidden />
      {copy.episode.listen}
    </button>
  );
}
