import { describe, expect, it } from 'vitest';
import { DEFAULT_SITE_CONFIG, getSiteConfig } from './site-config';

describe('getSiteConfig', () => {
  it('returns the defaults when nothing is set', () => {
    expect(getSiteConfig({})).toEqual(DEFAULT_SITE_CONFIG);
  });

  it('reads name, tagline and accent colour from the environment', () => {
    const config = getSiteConfig({
      SITE_NAME: '  Mon site ',
      SITE_TAGLINE: 'Une phrase',
      SITE_ACCENT_COLOR: '#0EA5E9',
    });
    expect(config).toEqual({
      name: 'Mon site',
      tagline: 'Une phrase',
      accentColor: '#0EA5E9',
      accentForeground: '#111111',
    });
  });

  it('ignores blank values', () => {
    expect(getSiteConfig({ SITE_NAME: '   ' }).name).toBe(
      DEFAULT_SITE_CONFIG.name,
    );
  });

  it.each([
    'red',
    '#12',
    '#12345g',
    'url(x)',
    '#fff; background: red',
  ])('falls back to the default accent for %s', (value) => {
    expect(getSiteConfig({ SITE_ACCENT_COLOR: value }).accentColor).toBe(
      DEFAULT_SITE_CONFIG.accentColor,
    );
  });

  it('accepts short hex colours', () => {
    expect(getSiteConfig({ SITE_ACCENT_COLOR: '#0af' }).accentColor).toBe(
      '#0af',
    );
  });

  it.each([
    ['#e11d48', '#ffffff'],
    ['#000', '#ffffff'],
    ['#fde047', '#111111'],
    ['#f97316', '#111111'],
    ['#10b981', '#111111'],
    ['#fff', '#111111'],
  ])('picks a readable text colour on %s', (accent, expected) => {
    expect(getSiteConfig({ SITE_ACCENT_COLOR: accent }).accentForeground).toBe(
      expected,
    );
  });
});
