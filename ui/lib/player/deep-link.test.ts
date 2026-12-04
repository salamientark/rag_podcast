import { afterEach, describe, expect, it, vi } from 'vitest';
import { claimDeepLink, currentEntryKey } from './deep-link';

describe('claimDeepLink', () => {
  it('plays a link once per history entry', () => {
    const seen = new Set<string>();
    expect(claimDeepLink('entry-1', 'a@600', seen)).toBe(true);
    expect(claimDeepLink('entry-1', 'a@600', seen)).toBe(false);
  });

  it('plays the same link again on a new history entry', () => {
    const seen = new Set<string>();
    claimDeepLink('entry-1', 'a@600', seen);
    expect(claimDeepLink('entry-2', 'a@600', seen)).toBe(true);
  });

  it('plays another time on the same entry', () => {
    const seen = new Set<string>();
    claimDeepLink('entry-1', 'a@600', seen);
    expect(claimDeepLink('entry-1', 'a@900', seen)).toBe(true);
  });

  it('always plays when the browser gives no entry key', () => {
    const seen = new Set<string>();
    expect(claimDeepLink(undefined, 'a@600', seen)).toBe(true);
    expect(claimDeepLink(undefined, 'a@600', seen)).toBe(true);
  });
});

describe('currentEntryKey', () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('reads the key of the current history entry', () => {
    vi.stubGlobal('navigation', { currentEntry: { key: 'entry-7' } });
    expect(currentEntryKey()).toBe('entry-7');
  });

  it('is undefined without the Navigation API', () => {
    vi.stubGlobal('navigation', undefined);
    expect(currentEntryKey()).toBeUndefined();
  });
});
