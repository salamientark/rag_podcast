/**
 * Shapes returned by the MCP tools the UI reads (HANDOFF section 5).
 * If the backend changes a shape, this file is the single place to follow.
 * Field names stay as they are on the wire (snake_case).
 */
import { z } from 'zod';

const episodeNumber = z.number().int().nonnegative();

/** http(s) URL, or a path on this site (fixtures). Nothing else reaches the page. */
const mediaUrl = z
  .string()
  .refine(
    (value) => /^https?:\/\/[^/]/i.test(value) || /^\/(?![/\\])/.test(value),
    {
      message: 'url must be http(s) or a site path',
    },
  );

export const podcastCatalogSchema = z.object({
  podcasts: z.array(
    z.object({
      name: z.string().min(1),
      slug: z.string().min(1),
      episode_count: z.number().int().nonnegative(),
      latest_published: z.string().nullable(),
      // Not sent by the backend yet: a colour tile is shown without it.
      cover_url: mediaUrl.nullish(),
    }),
  ),
});

export const episodeCatalogSchema = z.object({
  podcast: z.string().min(1),
  slug: z.string().min(1),
  episodes: z.array(
    z.object({
      number: episodeNumber,
      title: z.string(),
      published_date: z.string(),
      has_transcript: z.boolean(),
    }),
  ),
});

export const episodeAudioSchema = z.object({
  url: mediaUrl,
  source: z.enum(['bucket', 'rss']),
  expires_at: z.string().nullable(),
  timestamps_aligned: z.boolean(),
});

export const episodeDetailSchema = z.object({
  uuid: z.string().min(1),
  podcast: z.string().min(1),
  slug: z.string().min(1),
  number: episodeNumber,
  title: z.string(),
  description: z.string(),
  published_date: z.string(),
  stage: z.string(),
  summary_markdown: z.string().nullable(),
  audio: episodeAudioSchema,
});

export const transcriptCueSchema = z.object({
  id: z.union([z.number(), z.string()]),
  start_ms: z.number().nonnegative(),
  end_ms: z.number().nonnegative().nullable(),
  speaker: z.string(),
  text: z.string(),
});

export const episodeTranscriptSchema = z.object({
  speakers: z.array(
    z.object({ name: z.string(), role: z.string().nullable() }),
  ),
  cues: z.array(transcriptCueSchema),
});

export const searchSegmentSchema = z.object({
  segment_id: z.string().min(1),
  start_seconds: z.number().nonnegative(),
  end_seconds: z.number().nonnegative(),
  speaker: z.string(),
  text: z.string(),
  approximate: z.boolean(),
});

export const searchHitSchema = z.object({
  hit_id: z.string().min(1),
  episode_uuid: z.string().min(1),
  podcast: z.string().min(1),
  slug: z.string().min(1),
  number: episodeNumber,
  title: z.string(),
  published_date: z.string(),
  score: z.number(),
  audio_aligned: z.boolean(),
  segments: z.array(searchSegmentSchema),
});

export const searchResultSchema = z.object({
  hits: z.array(searchHitSchema),
  notice: z.string().nullable(),
});

export type PodcastCatalog = z.infer<typeof podcastCatalogSchema>;
export type PodcastSummary = PodcastCatalog['podcasts'][number];
export type EpisodeCatalog = z.infer<typeof episodeCatalogSchema>;
export type EpisodeListItem = EpisodeCatalog['episodes'][number];
export type EpisodeAudio = z.infer<typeof episodeAudioSchema>;
export type EpisodeDetail = z.infer<typeof episodeDetailSchema>;
export type TranscriptCue = z.infer<typeof transcriptCueSchema>;
export type EpisodeTranscript = z.infer<typeof episodeTranscriptSchema>;
export type SearchSegment = z.infer<typeof searchSegmentSchema>;
export type SearchHit = z.infer<typeof searchHitSchema>;
export type SearchResult = z.infer<typeof searchResultSchema>;
