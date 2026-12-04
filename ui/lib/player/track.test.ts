import { describe, expect, it } from 'vitest';
import { EPISODE_DETAILS } from '@/lib/podcast/fixtures';
import { episodeHref, trackFromDetail } from './track';

describe('episodeHref', () => {
  it('links to the episode page', () => {
    expect(episodeHref('mon-podcast', 12)).toBe('/podcasts/mon-podcast/12');
  });

  it('adds the start second when given', () => {
    expect(episodeHref('mon-podcast', 12, 600.8)).toBe(
      '/podcasts/mon-podcast/12?t=600',
    );
    expect(episodeHref('mon-podcast', 12, 0)).toBe(
      '/podcasts/mon-podcast/12?t=0',
    );
  });

  it('encodes the slug', () => {
    expect(episodeHref('a b/c', 1)).toBe('/podcasts/a%20b%2Fc/1');
  });
});

describe('trackFromDetail', () => {
  it('keeps what the player needs', () => {
    const detail = EPISODE_DETAILS[0];
    expect(trackFromDetail(detail)).toEqual({
      id: detail.uuid,
      slug: detail.slug,
      number: detail.number,
      title: detail.title,
      podcast: detail.podcast,
      src: detail.audio.url,
      aligned: detail.audio.timestamps_aligned,
    });
  });
});
