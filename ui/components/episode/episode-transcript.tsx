'use client';

import { InfoIcon } from 'lucide-react';
import { useCallback } from 'react';
import { useEpisodePlayer } from '@/components/player/use-episode-player';
import { useAudioPlayerTime } from '@/components/ui/audio-player';
import { copy } from '@/lib/copy/fr';
import type { EpisodeTrack } from '@/lib/player/track';
import type { TranscriptCue } from '@/lib/podcast/schemas';
import { activeCueIndex } from '@/lib/transcript/cues';
import { Transcript } from './transcript';

interface EpisodeTranscriptProps {
  track: EpisodeTrack;
  cues: TranscriptCue[];
}

/** The transcript of one episode, wired to the shared player. */
export function EpisodeTranscript({ track, cues }: EpisodeTranscriptProps) {
  const { playAt, player } = useEpisodePlayer();
  const time = useAudioPlayerTime();
  const active = player.isItemActive(track.id)
    ? activeCueIndex(cues, time * 1000)
    : -1;
  const seek = useCallback(
    (seconds: number) => playAt(track, seconds),
    [playAt, track],
  );

  return (
    <div className="flex flex-col gap-3">
      {!track.aligned && (
        <p
          data-testid="approximate-note"
          className="flex items-start gap-2 rounded-xl bg-muted px-3.5 py-2.5 text-sm text-muted-foreground"
        >
          <InfoIcon className="mt-0.5 size-4 shrink-0" aria-hidden />
          <span>
            <span className="font-medium text-foreground">
              {copy.episode.approximate}.
            </span>{' '}
            {copy.episode.approximateHint}
          </span>
        </p>
      )}
      <Transcript
        cues={cues}
        active={active}
        aligned={track.aligned}
        onSeek={seek}
      />
    </div>
  );
}
