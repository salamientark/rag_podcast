/** `mm:ss`, or `h:mm:ss` from one hour. */
export function formatClock(seconds: number): string {
  const total =
    Number.isFinite(seconds) && seconds > 0 ? Math.floor(seconds) : 0;
  const hours = Math.floor(total / 3600);
  const minutes = Math.floor((total % 3600) / 60);
  const pad = (value: number) => String(value).padStart(2, '0');
  return hours > 0
    ? `${hours}:${pad(minutes)}:${pad(total % 60)}`
    : `${pad(minutes)}:${pad(total % 60)}`;
}

const ISO_DAY = /^(\d{4})-(\d{2})-(\d{2})/;
const DATE_FORMAT = new Intl.DateTimeFormat('fr-FR', {
  dateStyle: 'long',
  timeZone: 'UTC',
});

/**
 * French long date of an ISO date or datetime. Only the calendar day written
 * in the value is used, so the viewer's time zone never shifts it.
 */
export function formatDate(value: string): string {
  const match = ISO_DAY.exec(value);
  if (!match) {
    return value;
  }
  const [, year, month, day] = match.map(Number);
  const date = new Date(Date.UTC(year, month - 1, day));
  // Date.UTC rolls an impossible day forward (30 February becomes 1 March).
  const exists = date.getUTCMonth() === month - 1 && date.getUTCDate() === day;
  return exists ? DATE_FORMAT.format(date) : value;
}

/**
 * Colour tile used while podcasts have no cover image: a gradient whose hue
 * is derived from the slug, so a podcast always gets the same one.
 */
export function coverGradient(slug: string): string {
  let hash = 0;
  for (const char of slug) {
    hash = (hash * 31 + (char.codePointAt(0) ?? 0)) % 360;
  }
  return `linear-gradient(135deg, hsl(${hash} 70% 50%), hsl(${(hash + 40) % 360} 75% 62%))`;
}
