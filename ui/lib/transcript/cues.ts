import type { TranscriptCue } from '@/lib/podcast/schemas';

/** Index of the cue being spoken at `currentMs`, -1 before the first one. */
export function activeCueIndex(
  cues: readonly Pick<TranscriptCue, 'start_ms'>[],
  currentMs: number,
): number {
  let low = 0;
  let high = cues.length - 1;
  let found = -1;
  while (low <= high) {
    const middle = (low + high) >> 1;
    if (cues[middle].start_ms <= currentMs) {
      found = middle;
      low = middle + 1;
    } else {
      high = middle - 1;
    }
  }
  return found;
}

/** Lower-case, accents removed: the form used to compare text. */
export function foldText(value: string): string {
  return value
    .normalize('NFD')
    .replace(/\p{Diacritic}/gu, '')
    .toLowerCase();
}

export interface TextRange {
  start: number;
  end: number;
}

/**
 * Accent- and case-insensitive occurrences of `query` in `text`, as offsets
 * into the original text (so it can be highlighted as written).
 */
export function findMatches(text: string, query: string): TextRange[] {
  const needle = foldText(query.trim());
  if (!needle) {
    return [];
  }

  // Fold character by character, remembering where each folded character
  // came from: folding can drop characters (combining accents).
  let folded = '';
  const origin: number[] = [];
  let offset = 0;
  for (const char of text) {
    const foldedChar = foldText(char);
    // One entry per UTF-16 unit: indexOf below counts in those units.
    for (let unit = 0; unit < foldedChar.length; unit++) {
      origin.push(offset);
    }
    folded += foldedChar;
    offset += char.length;
  }

  const ranges: TextRange[] = [];
  let from = folded.indexOf(needle);
  while (from !== -1) {
    const to = from + needle.length;
    ranges.push({ start: origin[from], end: origin[to] ?? text.length });
    from = folded.indexOf(needle, to);
  }
  return ranges;
}

export interface ShownCue {
  cue: TranscriptCue;
  /** Position in the full transcript. */
  index: number;
  matches: TextRange[];
}

/** Cues whose text holds the query; every cue when the query is empty. */
export function filterCues(
  cues: readonly TranscriptCue[],
  query: string,
): ShownCue[] {
  const all = cues.map((cue, index) => ({
    cue,
    index,
    matches: findMatches(cue.text, query),
  }));
  return query.trim() ? all.filter((item) => item.matches.length > 0) : all;
}

const SECONDS = /^\d+(?:\.\d+)?$/;
const MAX_SECONDS = 100 * 3600;

/** Whole seconds of a `?t=` value, null when it is absent or not a time. */
export function parseTimeParam(
  value: string | string[] | undefined,
): number | null {
  const raw = (Array.isArray(value) ? value[0] : value)?.trim() ?? '';
  if (!SECONDS.test(raw)) {
    return null;
  }
  const seconds = Math.floor(Number(raw));
  return seconds <= MAX_SECONDS ? seconds : null;
}
