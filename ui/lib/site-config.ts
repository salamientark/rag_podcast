/**
 * Branding of the site, read from environment variables so a clone can
 * rebrand without code edits. Server-side only: pass values down as props.
 */
import 'server-only';
export type SiteConfig = {
  name: string;
  tagline: string;
  /** Hex colour, `#rgb` or `#rrggbb`. */
  accentColor: string;
  /** Text colour readable on the accent colour. */
  accentForeground: string;
};

export const DEFAULT_SITE_CONFIG: SiteConfig = {
  // Neutral placeholders: branding is decided later.
  name: 'Podcasts',
  tagline: 'Posez vos questions aux podcasts',
  accentColor: '#e11d48',
  accentForeground: '#ffffff',
};

const HEX_COLOR = /^#(?:[0-9a-f]{3}|[0-9a-f]{6})$/i;

type Env = Record<string, string | undefined>;

const read = (value: string | undefined, fallback: string): string =>
  value?.trim() || fallback;

/** Relative luminance (WCAG) of a `#rgb` or `#rrggbb` colour. */
function luminance(hex: string): number {
  const digits = hex.slice(1);
  const full =
    digits.length === 3 ? [...digits].map((d) => d + d).join('') : digits;
  const [r, g, b] = [0, 2, 4].map((start) => {
    const channel = Number.parseInt(full.slice(start, start + 2), 16) / 255;
    return channel <= 0.03928
      ? channel / 12.92
      : ((channel + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

/**
 * Luminance above which dark text has more contrast than white text (WCAG:
 * the point where both ratios are equal).
 */
const DARK_TEXT_ABOVE = 0.179;

export function getSiteConfig(env: Env = process.env): SiteConfig {
  const raw = env.SITE_ACCENT_COLOR?.trim() ?? '';
  // The colour is written into a style attribute: accept hex only.
  const accentColor = HEX_COLOR.test(raw)
    ? raw
    : DEFAULT_SITE_CONFIG.accentColor;
  return {
    name: read(env.SITE_NAME, DEFAULT_SITE_CONFIG.name),
    tagline: read(env.SITE_TAGLINE, DEFAULT_SITE_CONFIG.tagline),
    accentColor,
    accentForeground:
      luminance(accentColor) > DARK_TEXT_ABOVE ? '#111111' : '#ffffff',
  };
}
