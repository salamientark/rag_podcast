'use client';

import { useCallback, useRef } from 'react';
import { useAudioPlayer } from '@/components/ui/audio-player';
import type { EpisodeTrack } from '@/lib/player/track';

const HAVE_METADATA = 1;

/** Play an episode from a given second, whether or not it is loaded yet. */
export function useEpisodePlayer() {
  const player = useAudioPlayer<EpisodeTrack>();
  const pendingSeek = useRef<(() => void) | null>(null);

  const playAt = useCallback(
    (track: EpisodeTrack, seconds: number) => {
      const audio = player.ref.current;
      if (!audio) {
        return;
      }
      // A newer request replaces a seek that is still waiting.
      if (pendingSeek.current) {
        audio.removeEventListener('loadedmetadata', pendingSeek.current);
        pendingSeek.current = null;
      }

      if (player.isItemActive(track.id) && audio.readyState >= HAVE_METADATA) {
        audio.currentTime = seconds;
      } else {
        // play(item) resets currentTime and reloads: seek once the new file
        // has its metadata. Another file may still be loading and fire the
        // event first, so wait for the one that belongs to this track.
        const expected = new URL(track.src, window.location.href).href;
        const seek = () => {
          if (audio.currentSrc !== expected) {
            return;
          }
          audio.currentTime = seconds;
          audio.removeEventListener('loadedmetadata', seek);
          pendingSeek.current = null;
        };
        pendingSeek.current = seek;
        audio.addEventListener('loadedmetadata', seek);
      }
      // A browser may refuse to start audio without a click (deep link on a
      // cold load). The file is then loaded at the right second, paused.
      void player
        .play({ id: track.id, src: track.src, data: track })
        .catch(() => undefined);
    },
    [player],
  );

  return { playAt, player };
}
