'use client';

import { useEffect, useRef } from 'react';
import { useEpisodePlayer } from '@/components/player/use-episode-player';
import { claimDeepLink, currentEntryKey } from '@/lib/player/deep-link';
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
    // Coming back with the Back button must not take over what is playing.
    if (claimDeepLink(currentEntryKey(), key)) {
      playAt(track, startAt);
    }
  }, [track, startAt, playAt]);

  return null;
}
