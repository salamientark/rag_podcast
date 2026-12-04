import { describe, expect, it, vi } from 'vitest';
import { McpToolError } from '@/lib/mcp/client';
import { createPodcastData, resolveDataSource } from './data';
import {
  EPISODE_CATALOGS,
  EPISODE_DETAILS,
  PODCAST_CATALOG,
  SEARCH_RESULT,
} from './fixtures';

const [FIRST, SECOND] = PODCAST_CATALOG.podcasts;

describe('resolveDataSource', () => {
  it('defaults to fixtures', () => {
    expect(resolveDataSource({})).toBe('fixtures');
    expect(resolveDataSource({ PODCAST_DATA_SOURCE: ' ' })).toBe('fixtures');
  });

  it('accepts mcp and fixtures', () => {
    expect(resolveDataSource({ PODCAST_DATA_SOURCE: 'mcp' })).toBe('mcp');
    expect(resolveDataSource({ PODCAST_DATA_SOURCE: 'fixtures' })).toBe(
      'fixtures',
    );
  });

  it('rejects an unknown value instead of guessing', () => {
    expect(() => resolveDataSource({ PODCAST_DATA_SOURCE: 'rest' })).toThrow(
      /PODCAST_DATA_SOURCE/,
    );
  });
});

describe('fixture data source', () => {
  const data = createPodcastData({ source: 'fixtures' });

  it('returns the podcast catalog', async () => {
    expect(await data.getPodcastCatalog()).toEqual(PODCAST_CATALOG);
  });

  it('returns an episode catalog by slug, null when unknown', async () => {
    expect(await data.getEpisodeCatalog(FIRST.slug)).toEqual(
      EPISODE_CATALOGS[FIRST.slug],
    );
    expect(await data.getEpisodeCatalog('inconnu')).toBeNull();
  });

  it('returns an episode detail, null when unknown', async () => {
    const [detail] = EPISODE_DETAILS;
    expect(await data.getEpisodeDetail(detail.slug, detail.number)).toEqual(
      detail,
    );
    expect(await data.getEpisodeDetail(detail.slug, 9999)).toBeNull();
    expect(await data.getEpisodeDetail('inconnu', detail.number)).toBeNull();
  });

  it('returns a transcript, null when the episode has none', async () => {
    const withTranscript = EPISODE_CATALOGS[FIRST.slug].episodes[0];
    const transcript = await data.getEpisodeTranscript(
      FIRST.slug,
      withTranscript.number,
    );
    expect(transcript?.cues.length).toBeGreaterThanOrEqual(60);

    const without = EPISODE_CATALOGS[SECOND.slug].episodes.find(
      (episode) => !episode.has_transcript,
    );
    expect(without).toBeDefined();
    expect(
      await data.getEpisodeTranscript(SECOND.slug, without?.number ?? -1),
    ).toBeNull();
  });

  it('searches every podcast by default', async () => {
    const result = await data.searchSegments('sommeil');
    expect(result).toEqual(SEARCH_RESULT);
  });

  it('narrows the search to a podcast, then to an episode', async () => {
    const byPodcast = await data.searchSegments('q', { podcast: SECOND.slug });
    expect(byPodcast.hits.length).toBeGreaterThan(0);
    expect(byPodcast.hits.every((hit) => hit.slug === SECOND.slug)).toBe(true);

    const number = byPodcast.hits[0].number;
    const byEpisode = await data.searchSegments('q', {
      podcast: SECOND.slug,
      episodeNumber: number,
    });
    expect(byEpisode.hits.every((hit) => hit.number === number)).toBe(true);
    expect(byEpisode.hits.length).toBeLessThan(byPodcast.hits.length);
  });
});

describe('mcp data source', () => {
  it('calls the tool with its arguments and validates the result', async () => {
    const callTool = vi.fn().mockResolvedValue(EPISODE_DETAILS[0]);
    const data = createPodcastData({ source: 'mcp', callTool });
    const detail = await data.getEpisodeDetail('un-slug', 7);
    expect(callTool).toHaveBeenCalledWith('episode_detail', {
      podcast: 'un-slug',
      episode_number: 7,
    });
    expect(detail).toEqual(EPISODE_DETAILS[0]);
  });

  it('calls each tool by its name', async () => {
    const callTool = vi.fn(async (name: string) => {
      if (name === 'podcast_catalog') return PODCAST_CATALOG;
      if (name === 'episode_catalog') return EPISODE_CATALOGS[FIRST.slug];
      if (name === 'search_segments') return SEARCH_RESULT;
      throw new Error(`unexpected tool ${name}`);
    });
    const data = createPodcastData({ source: 'mcp', callTool });
    await data.getPodcastCatalog();
    await data.getEpisodeCatalog('a');
    await data.searchSegments('question', { podcast: 'a', episodeNumber: 3 });
    await data.searchSegments('question');
    expect(callTool.mock.calls).toEqual([
      ['podcast_catalog', {}],
      ['episode_catalog', { podcast: 'a' }],
      [
        'search_segments',
        { question: 'question', podcast: 'a', episode_number: 3 },
      ],
      ['search_segments', { question: 'question' }],
    ]);
  });

  it('rejects a result that does not match the schema', async () => {
    const callTool = vi.fn().mockResolvedValue({ podcasts: [{ name: 'X' }] });
    const data = createPodcastData({ source: 'mcp', callTool });
    await expect(data.getPodcastCatalog()).rejects.toThrow(/podcast_catalog/);
  });

  it('maps a tool error on a lookup to null', async () => {
    const callTool = vi
      .fn()
      .mockRejectedValue(new McpToolError('episode_detail', 'introuvable'));
    const data = createPodcastData({ source: 'mcp', callTool });
    expect(await data.getEpisodeDetail('a', 1)).toBeNull();
    expect(await data.getEpisodeCatalog('a')).toBeNull();
    expect(await data.getEpisodeTranscript('a', 1)).toBeNull();
  });

  it('lets tool errors through for the catalog and the search', async () => {
    const callTool = vi
      .fn()
      .mockRejectedValue(new McpToolError('podcast_catalog', 'panne'));
    const data = createPodcastData({ source: 'mcp', callTool });
    await expect(data.getPodcastCatalog()).rejects.toThrow(McpToolError);
    await expect(data.searchSegments('q')).rejects.toThrow(McpToolError);
  });

  it('lets a crashed tool through on a lookup', async () => {
    const callTool = vi
      .fn()
      .mockRejectedValue(
        new McpToolError(
          'episode_detail',
          "Error calling tool 'episode_detail'",
        ),
      );
    const data = createPodcastData({ source: 'mcp', callTool });
    await expect(data.getEpisodeDetail('a', 1)).rejects.toThrow(McpToolError);
  });

  it('answers null for a slug that is an Object.prototype key', async () => {
    const data = createPodcastData({ source: 'fixtures' });
    expect(await data.getEpisodeCatalog('constructor')).toBeNull();
    expect(await data.getEpisodeCatalog('__proto__')).toBeNull();
  });

  it('lets transport errors through on a lookup', async () => {
    const callTool = vi.fn().mockRejectedValue(new Error('ECONNREFUSED'));
    const data = createPodcastData({ source: 'mcp', callTool });
    await expect(data.getEpisodeDetail('a', 1)).rejects.toThrow('ECONNREFUSED');
  });
});
