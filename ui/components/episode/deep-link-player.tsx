'use client';

import { useEffect, useRef } from 'react';
import { useEpisodePlayer } from '@/components/player/use-episode-player';
import type { EpisodeTrack } from '@/lib/player/track';

interface DeepLinkPlayerProps {
  track: EpisodeTrack;
  /** Seconds read from `?t=`. */
  startAt: number;
}

/** Starts the episode at the linked second when the page opens. */
export function DeepLinkPlayer({ track, startAt }: DeepLinkPlayerProps) {
  const { playAt } = useEpisodePlayer();
  const handled = useRef<string | null>(null);

  useEffect(() => {
    const key = `${track.id}@${startAt}`;
    if (handled.current === key) {
      return;
    }
    handled.current = key;
    playAt(track, startAt);
  }, [track, startAt, playAt]);

  return null;
}
