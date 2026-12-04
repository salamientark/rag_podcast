import { describe, expect, it } from 'vitest';
import {
  EPISODE_CATALOGS,
  EPISODE_DETAILS,
  EPISODE_TRANSCRIPTS,
  PODCAST_CATALOG,
  SEARCH_RESULT,
} from './fixtures';
import {
  episodeCatalogSchema,
  episodeDetailSchema,
  episodeTranscriptSchema,
  podcastCatalogSchema,
  searchResultSchema,
} from './schemas';

describe('fixtures match the tool schemas', () => {
  it('podcast catalog', () => {
    expect(podcastCatalogSchema.parse(PODCAST_CATALOG)).toEqual(
      PODCAST_CATALOG,
    );
  });

  it('episode catalogs', () => {
    for (const catalog of Object.values(EPISODE_CATALOGS)) {
      expect(episodeCatalogSchema.parse(catalog)).toEqual(catalog);
    }
  });

  it('episode details', () => {
    expect(EPISODE_DETAILS.length).toBeGreaterThan(0);
    for (const detail of EPISODE_DETAILS) {
      expect(episodeDetailSchema.parse(detail)).toEqual(detail);
    }
  });

  it('episode transcripts', () => {
    for (const transcript of Object.values(EPISODE_TRANSCRIPTS)) {
      expect(episodeTranscriptSchema.parse(transcript)).toEqual(transcript);
    }
  });

  it('search result', () => {
    expect(searchResultSchema.parse(SEARCH_RESULT)).toEqual(SEARCH_RESULT);
  });
});

describe('fixtures keep the UI podcast-agnostic', () => {
  it('holds at least two podcasts with several episodes each', () => {
    expect(PODCAST_CATALOG.podcasts.length).toBeGreaterThanOrEqual(2);
    for (const podcast of PODCAST_CATALOG.podcasts) {
      const catalog = EPISODE_CATALOGS[podcast.slug];
      expect(catalog.episodes.length).toBeGreaterThanOrEqual(3);
      expect(podcast.episode_count).toBe(catalog.episodes.length);
    }
  });

  it('lists episodes newest first', () => {
    for (const catalog of Object.values(EPISODE_CATALOGS)) {
      const dates = catalog.episodes.map((episode) => episode.published_date);
      expect(dates).toEqual([...dates].sort().reverse());
    }
  });

  it('has a transcript of 60 cues or more', () => {
    const longest = Math.max(
      ...Object.values(EPISODE_TRANSCRIPTS).map((t) => t.cues.length),
    );
    expect(longest).toBeGreaterThanOrEqual(60);
  });

  it('has search hits citing two different podcasts', () => {
    const slugs = new Set(SEARCH_RESULT.hits.map((hit) => hit.slug));
    expect(slugs.size).toBeGreaterThanOrEqual(2);
  });

  it('has a detail for every listed episode', () => {
    for (const catalog of Object.values(EPISODE_CATALOGS)) {
      for (const episode of catalog.episodes) {
        expect(
          EPISODE_DETAILS.some(
            (detail) =>
              detail.slug === catalog.slug && detail.number === episode.number,
          ),
        ).toBe(true);
      }
    }
  });
});

describe('schemas reject broken payloads', () => {
  it('podcast catalog without a slug', () => {
    const broken = { podcasts: [{ name: 'X', episode_count: 1 }] };
    expect(podcastCatalogSchema.safeParse(broken).success).toBe(false);
  });

  it('episode catalog with a text episode number', () => {
    const [catalog] = Object.values(EPISODE_CATALOGS);
    const broken = {
      ...catalog,
      episodes: [{ ...catalog.episodes[0], number: 'douze' }],
    };
    expect(episodeCatalogSchema.safeParse(broken).success).toBe(false);
  });

  it('episode detail with an unknown audio source', () => {
    const [detail] = EPISODE_DETAILS;
    const broken = { ...detail, audio: { ...detail.audio, source: 'ftp' } };
    expect(episodeDetailSchema.safeParse(broken).success).toBe(false);
  });

  it.each([
    'javascript:alert(1)',
    'data:audio/mp3;base64,AAAA',
    'file:///etc/passwd',
    '//evil.example/a.mp3',
    '/\\evil.example/a.mp3',
    'ftp://example.com/a.mp3',
  ])('episode detail with the audio url %s', (url) => {
    const [detail] = EPISODE_DETAILS;
    const broken = { ...detail, audio: { ...detail.audio, url } };
    expect(episodeDetailSchema.safeParse(broken).success).toBe(false);
  });

  it.each([
    'https://bucket.example/a.mp3?X-Amz-Signature=abc',
    'http://localhost:9000/a.mp3',
    '/fixtures/episode.mp3',
  ])('accepts the audio url %s', (url) => {
    const [detail] = EPISODE_DETAILS;
    const ok = { ...detail, audio: { ...detail.audio, url } };
    expect(episodeDetailSchema.safeParse(ok).success).toBe(true);
  });

  it('episode detail without audio', () => {
    const { audio: _audio, ...broken } = EPISODE_DETAILS[0];
    expect(episodeDetailSchema.safeParse(broken).success).toBe(false);
  });

  it('transcript cue with a negative start', () => {
    const [transcript] = Object.values(EPISODE_TRANSCRIPTS);
    const broken = {
      ...transcript,
      cues: [{ ...transcript.cues[0], start_ms: -5 }],
    };
    expect(episodeTranscriptSchema.safeParse(broken).success).toBe(false);
  });

  it('search hit whose segment has no text', () => {
    const [hit] = SEARCH_RESULT.hits;
    const { text: _text, ...segment } = hit.segments[0];
    const broken = {
      ...SEARCH_RESULT,
      hits: [{ ...hit, segments: [segment] }],
    };
    expect(searchResultSchema.safeParse(broken).success).toBe(false);
  });
});

describe('podcast cover', () => {
  const [podcast] = PODCAST_CATALOG.podcasts;
  const withCover = (cover_url: unknown) => ({
    podcasts: [{ ...podcast, cover_url }],
  });

  it('is optional', () => {
    const { cover_url: _cover, ...bare } = podcast;
    expect(podcastCatalogSchema.safeParse({ podcasts: [bare] }).success).toBe(
      true,
    );
    expect(podcastCatalogSchema.safeParse(withCover(null)).success).toBe(true);
  });

  it('accepts an http(s) url or a site path', () => {
    for (const url of ['https://cdn.example/c.jpg', '/fixtures/c.svg']) {
      expect(podcastCatalogSchema.safeParse(withCover(url)).success).toBe(true);
    }
  });

  it('rejects other schemes', () => {
    for (const url of ['javascript:alert(1)', 'data:image/svg+xml,<svg/>']) {
      expect(podcastCatalogSchema.safeParse(withCover(url)).success).toBe(
        false,
      );
    }
  });
});

describe('schemas accept the documented null fields', () => {
  it('summary_markdown and end_ms may be null', () => {
    const [detail] = EPISODE_DETAILS;
    expect(
      episodeDetailSchema.safeParse({ ...detail, summary_markdown: null })
        .success,
    ).toBe(true);
    const [transcript] = Object.values(EPISODE_TRANSCRIPTS);
    expect(
      episodeTranscriptSchema.safeParse({
        ...transcript,
        cues: [{ ...transcript.cues[0], end_ms: null }],
      }).success,
    ).toBe(true);
  });
});
