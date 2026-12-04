import { describe, expect, it } from 'vitest';
import { nextIndex, wrapOffset } from './rotation';

describe('nextIndex', () => {
  it('advances and wraps', () => {
    expect(nextIndex(0, 3)).toBe(1);
    expect(nextIndex(2, 3)).toBe(0);
  });

  it('stays at 0 for an empty or single list', () => {
    expect(nextIndex(0, 0)).toBe(0);
    expect(nextIndex(0, 1)).toBe(0);
  });

  it('recovers from an index past the end (list got shorter)', () => {
    expect(nextIndex(7, 3)).toBe(0);
  });
});

describe('wrapOffset', () => {
  it('leaves an offset inside the span alone', () => {
    expect(wrapOffset(120, 500)).toBe(120);
    expect(wrapOffset(0, 500)).toBe(0);
  });

  it('wraps forward past the span', () => {
    expect(wrapOffset(500, 500)).toBe(0);
    expect(wrapOffset(512, 500)).toBe(12);
  });

  it('wraps backward below zero', () => {
    expect(wrapOffset(-20, 500)).toBe(480);
  });

  it('returns 0 when there is nothing to loop over', () => {
    expect(wrapOffset(42, 0)).toBe(0);
    expect(wrapOffset(42, -5)).toBe(0);
  });
});
