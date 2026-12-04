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

      const active = player.isItemActive(track.id);
      // The file of the current track failed, typically a signed URL that
      // expired while paused. play(item) does not reload a track it already
      // holds, so load the URL of this render here.
      const failed = active && audio.error !== null;
      if (failed) {
        audio.src = track.src;
        audio.load();
      }

      if (active && !failed && audio.readyState >= HAVE_METADATA) {
        audio.currentTime = seconds;
      } else {
        // The file is loading (play(item) resets currentTime and reloads a
        // new track): seek once it has its metadata. Another file may still
        // be loading and fire the event first, so wait for the one that
        // belongs to this track. A track that is already loading keeps the
        // URL it started with, which may differ from this render's.
        const expected =
          active && !failed
            ? null
            : new URL(track.src, window.location.href).href;
        const seek = () => {
          if (expected !== null && audio.currentSrc !== expected) {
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
