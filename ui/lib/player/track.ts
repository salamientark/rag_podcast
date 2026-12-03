import type { EpisodeDetail } from '@/lib/podcast/schemas';

/** What the player needs to play an episode and link back to its page. */
export interface EpisodeTrack {
  /** Episode uuid: identifies the active item in the player. */
  id: string;
  slug: string;
  number: number;
  title: string;
  podcast: string;
  src: string;
  /** False when the audio file is not the one the transcript was timed on. */
  aligned: boolean;
}

export function trackFromDetail(detail: EpisodeDetail): EpisodeTrack {
  return {
    id: detail.uuid,
    slug: detail.slug,
    number: detail.number,
    title: detail.title,
    podcast: detail.podcast,
    src: detail.audio.url,
    aligned: detail.audio.timestamps_aligned,
  };
}

/** Path of an episode page, optionally starting playback at a second. */
export function episodeHref(
  slug: string,
  number: number,
  seconds?: number,
): string {
  const path = `/podcasts/${encodeURIComponent(slug)}/${number}`;
  return seconds === undefined ? path : `${path}?t=${Math.floor(seconds)}`;
}
