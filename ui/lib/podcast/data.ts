/**
 * The only way the UI reads podcast data: one function per MCP tool.
 * `PODCAST_DATA_SOURCE=fixtures` (default) serves the sample data,
 * `mcp` calls the FastMCP server. Server-side only.
 */
import 'server-only';
import type { z } from 'zod';
import { callMcpTool, McpToolError, type ToolCaller } from '@/lib/mcp/client';
import {
  EPISODE_CATALOGS,
  EPISODE_DETAILS,
  EPISODE_TRANSCRIPTS,
  PODCAST_CATALOG,
  SEARCH_RESULT,
  transcriptKey,
} from './fixtures';
import {
  type EpisodeCatalog,
  type EpisodeDetail,
  type EpisodeTranscript,
  episodeCatalogSchema,
  episodeDetailSchema,
  episodeTranscriptSchema,
  type PodcastCatalog,
  podcastCatalogSchema,
  type SearchResult,
  searchResultSchema,
} from './schemas';

export type DataSource = 'fixtures' | 'mcp';

export interface SearchScope {
  /** Podcast slug or name. */
  podcast?: string;
  episodeNumber?: number;
}

export interface PodcastData {
  getPodcastCatalog(): Promise<PodcastCatalog>;
  /** Null when the podcast does not exist. */
  getEpisodeCatalog(podcast: string): Promise<EpisodeCatalog | null>;
  /** Null when the episode does not exist. */
  getEpisodeDetail(
    podcast: string,
    episodeNumber: number,
  ): Promise<EpisodeDetail | null>;
  /** Null when the episode has no transcript. */
  getEpisodeTranscript(
    podcast: string,
    episodeNumber: number,
  ): Promise<EpisodeTranscript | null>;
  searchSegments(question: string, scope?: SearchScope): Promise<SearchResult>;
}

type Env = Record<string, string | undefined>;

export function resolveDataSource(env: Env = process.env): DataSource {
  const value = env.PODCAST_DATA_SOURCE?.trim() || 'fixtures';
  if (value === 'fixtures' || value === 'mcp') {
    return value;
  }
  throw new Error(
    `Invalid PODCAST_DATA_SOURCE="${value}". Expected "fixtures" or "mcp".`,
  );
}

const fixtureData: PodcastData = {
  async getPodcastCatalog() {
    return PODCAST_CATALOG;
  },
  async getEpisodeCatalog(podcast) {
    return Object.hasOwn(EPISODE_CATALOGS, podcast)
      ? EPISODE_CATALOGS[podcast]
      : null;
  },
  async getEpisodeDetail(podcast, episodeNumber) {
    return (
      EPISODE_DETAILS.find(
        (detail) => detail.slug === podcast && detail.number === episodeNumber,
      ) ?? null
    );
  },
  async getEpisodeTranscript(podcast, episodeNumber) {
    const key = transcriptKey(podcast, episodeNumber);
    return Object.hasOwn(EPISODE_TRANSCRIPTS, key)
      ? EPISODE_TRANSCRIPTS[key]
      : null;
  },
  async searchSegments(_question, scope = {}) {
    const hits = SEARCH_RESULT.hits.filter(
      (hit) =>
        (scope.podcast === undefined || hit.slug === scope.podcast) &&
        (scope.episodeNumber === undefined ||
          hit.number === scope.episodeNumber),
    );
    return { ...SEARCH_RESULT, hits };
  },
};

function createMcpData(callTool: ToolCaller): PodcastData {
  async function call<Schema extends z.ZodType>(
    tool: string,
    args: Record<string, unknown>,
    schema: Schema,
  ): Promise<z.infer<Schema>> {
    const parsed = schema.safeParse(await callTool(tool, args));
    if (!parsed.success) {
      throw new Error(
        `MCP tool ${tool} returned an unexpected shape: ${parsed.error.message}`,
      );
    }
    return parsed.data;
  }

  /**
   * A lookup the server refuses means "does not exist" for the pages. A tool
   * that crashed (database or bucket down) is not a refusal: it goes to the
   * error page, which can be retried, not to a 404.
   */
  async function lookup<T>(run: () => Promise<T>): Promise<T | null> {
    try {
      return await run();
    } catch (error) {
      if (error instanceof McpToolError && !error.crashed) {
        console.warn(error.message);
        return null;
      }
      throw error;
    }
  }

  return {
    getPodcastCatalog: () => call('podcast_catalog', {}, podcastCatalogSchema),
    getEpisodeCatalog: (podcast) =>
      lookup(() => call('episode_catalog', { podcast }, episodeCatalogSchema)),
    getEpisodeDetail: (podcast, episodeNumber) =>
      lookup(() =>
        call(
          'episode_detail',
          { podcast, episode_number: episodeNumber },
          episodeDetailSchema,
        ),
      ),
    getEpisodeTranscript: (podcast, episodeNumber) =>
      lookup(() =>
        call(
          'episode_transcript',
          { podcast, episode_number: episodeNumber },
          episodeTranscriptSchema,
        ),
      ),
    searchSegments: (question, scope = {}) =>
      call(
        'search_segments',
        {
          question,
          ...(scope.podcast !== undefined && { podcast: scope.podcast }),
          ...(scope.episodeNumber !== undefined && {
            episode_number: scope.episodeNumber,
          }),
        },
        searchResultSchema,
      ),
  };
}

export function createPodcastData(options: {
  source: DataSource;
  callTool?: ToolCaller;
}): PodcastData {
  return options.source === 'fixtures'
    ? fixtureData
    : createMcpData(options.callTool ?? callMcpTool);
}

/** Data source chosen by the environment, resolved on each call. */
export function getPodcastData(): PodcastData {
  return createPodcastData({ source: resolveDataSource() });
}
