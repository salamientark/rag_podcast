import { describe, expect, it } from 'vitest';
import { coverGradient, formatClock, formatDate } from './format';

describe('formatClock', () => {
  it.each([
    [0, '00:00'],
    [5, '00:05'],
    [65, '01:05'],
    [600.9, '10:00'],
    [3599, '59:59'],
    [3600, '1:00:00'],
    [11_738, '3:15:38'],
  ])('formats %s seconds as %s', (seconds, expected) => {
    expect(formatClock(seconds)).toBe(expected);
  });

  it.each([
    -3,
    Number.NaN,
    Number.POSITIVE_INFINITY,
  ])('shows 00:00 for %s', (seconds) => {
    expect(formatClock(seconds)).toBe('00:00');
  });
});

describe('formatDate', () => {
  it('formats an ISO date in French', () => {
    expect(formatDate('2026-11-26')).toBe('26 novembre 2026');
  });

  it('does not shift the day with the time zone', () => {
    expect(formatDate('2026-11-26T23:30:00+00:00')).toBe('26 novembre 2026');
    expect(formatDate('2026-03-01T00:10:00Z')).toBe('1 mars 2026');
  });

  it('returns the raw value when it is not a date', () => {
    expect(formatDate('bientôt')).toBe('bientôt');
    expect(formatDate('')).toBe('');
    expect(formatDate('2024-02-30')).toBe('2024-02-30');
    expect(formatDate('2024-13-45')).toBe('2024-13-45');
  });
});

describe('coverGradient', () => {
  it('is stable for a slug', () => {
    expect(coverGradient('un-podcast')).toBe(coverGradient('un-podcast'));
  });

  it('differs between slugs', () => {
    expect(coverGradient('un-podcast')).not.toBe(
      coverGradient('un-autre-podcast'),
    );
  });

  it('is a CSS gradient built from hues only', () => {
    expect(coverGradient('x')).toMatch(
      /^linear-gradient\(135deg, hsl\(\d+ 70% 50%\), hsl\(\d+ 75% 62%\)\)$/,
    );
  });
});
