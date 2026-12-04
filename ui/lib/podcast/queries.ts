/**
 * Request-scoped reads for server components: `cache` makes a page and its
 * `generateMetadata` share one call instead of opening two MCP connections.
 */
import 'server-only';
import { cache } from 'react';
import { getPodcastData } from './data';

export const loadPodcastCatalog = cache(() =>
  getPodcastData().getPodcastCatalog(),
);

export const loadEpisodeCatalog = cache((podcast: string) =>
  getPodcastData().getEpisodeCatalog(podcast),
);

export const loadEpisodeDetail = cache((podcast: string, number: number) =>
  getPodcastData().getEpisodeDetail(podcast, number),
);

export const loadEpisodeTranscript = cache((podcast: string, number: number) =>
  getPodcastData().getEpisodeTranscript(podcast, number),
);
