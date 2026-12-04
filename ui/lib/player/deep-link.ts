/**
 * A `?t=` link starts playback when its page is opened, not when the reader
 * comes back to it with the browser's Back or Forward button.
 *
 * The browser gives every history entry a key that stays the same when the
 * entry is visited again. A link followed twice makes two entries, so it
 * plays twice; an entry visited twice plays once. The memory lives as long as
 * the page: a reload plays again.
 */

/** Deep links already played, by history entry. */
const played = new Set<string>();

/** Key of the current history entry, undefined without the Navigation API. */
export function currentEntryKey(): string | undefined {
  const navigation = (
    globalThis as { navigation?: { currentEntry?: { key?: unknown } | null } }
  ).navigation;
  const key = navigation?.currentEntry?.key;
  return typeof key === 'string' ? key : undefined;
}

/**
 * True the first time a deep link is seen on a history entry, false after.
 * Without an entry key (older browsers) every visit counts as the first.
 */
export function claimDeepLink(
  entryKey: string | undefined,
  link: string,
  seen: Set<string> = played,
): boolean {
  if (entryKey === undefined) {
    return true;
  }
  const claim = `${entryKey} ${link}`;
  if (seen.has(claim)) {
    return false;
  }
  seen.add(claim);
  return true;
}
