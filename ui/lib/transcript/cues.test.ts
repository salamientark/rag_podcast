import { describe, expect, it } from 'vitest';
import {
  activeCueIndex,
  filterCues,
  findMatches,
  foldText,
  parseTimeParam,
} from './cues';

const cue = (start_ms: number, text = '') => ({
  id: start_ms,
  start_ms,
  end_ms: null,
  speaker: 'A',
  text,
});

describe('activeCueIndex', () => {
  const cues = [cue(0), cue(10_000), cue(20_000), cue(30_000)];

  it('returns -1 when there is no cue', () => {
    expect(activeCueIndex([], 5000)).toBe(-1);
  });

  it('returns -1 before the first cue', () => {
    expect(activeCueIndex([cue(4000), cue(9000)], 3999)).toBe(-1);
  });

  it('returns the cue whose start is the latest one reached', () => {
    expect(activeCueIndex(cues, 0)).toBe(0);
    expect(activeCueIndex(cues, 9999)).toBe(0);
    expect(activeCueIndex(cues, 10_000)).toBe(1);
    expect(activeCueIndex(cues, 25_000)).toBe(2);
  });

  it('stays on the last cue past the end', () => {
    expect(activeCueIndex(cues, 9_999_999)).toBe(3);
  });

  it('agrees with a linear scan on a long list', () => {
    const many = Array.from({ length: 501 }, (_, i) => cue(i * 7300));
    for (const ms of [0, 7299, 7300, 1_000_000, 3_650_000, 3_649_999]) {
      const expected = many.findLastIndex((item) => item.start_ms <= ms);
      expect(activeCueIndex(many, ms)).toBe(expected);
    }
  });
});

describe('foldText', () => {
  it('removes accents and case', () => {
    expect(foldText('Écran OLED, Noël à Besançon')).toBe(
      'ecran oled, noel a besancon',
    );
  });
});

describe('findMatches', () => {
  it('finds nothing for an empty query', () => {
    expect(findMatches('bonjour', '')).toEqual([]);
    expect(findMatches('bonjour', '   ')).toEqual([]);
  });

  it('matches without accents and case, in both directions', () => {
    expect(findMatches("L'écran est grand", 'ecran')).toEqual([
      { start: 2, end: 7 },
    ]);
    expect(findMatches('un ecran', 'ÉCRAN')).toEqual([{ start: 3, end: 8 }]);
  });

  it('returns every occurrence, in order, without overlap', () => {
    expect(findMatches('été, été', 'ete')).toEqual([
      { start: 0, end: 3 },
      { start: 5, end: 8 },
    ]);
    expect(findMatches('aaaa', 'aa')).toEqual([
      { start: 0, end: 2 },
      { start: 2, end: 4 },
    ]);
  });

  it('keeps offsets right when the text holds decomposed accents', () => {
    const decomposed = 'café noir'; // "é" written as e + combining accent
    const [match] = findMatches(decomposed, 'noir');
    expect(decomposed.slice(match.start, match.end)).toBe('noir');
    const [cafe] = findMatches(decomposed, 'café');
    expect(decomposed.slice(cafe.start, cafe.end)).toBe('café');
  });

  it('keeps offsets right after an emoji (two UTF-16 units)', () => {
    const text = 'Bravo 🎉 pour le prix 🎧 final';
    const matches = findMatches(text, 'prix');
    expect(matches.map((m) => text.slice(m.start, m.end))).toEqual(['prix']);
    const [last] = findMatches(text, 'FINAL');
    expect(text.slice(last.start, last.end)).toBe('final');
  });

  it('trims the query', () => {
    expect(findMatches('le prix', ' prix ')).toEqual([{ start: 3, end: 7 }]);
  });
});

describe('filterCues', () => {
  const cues = [
    cue(0, "L'écran OLED"),
    cue(1000, 'Le prix'),
    cue(2000, 'Un ECRAN mat'),
  ];

  it('returns every cue with its index for an empty query', () => {
    expect(filterCues(cues, '').map((item) => item.index)).toEqual([0, 1, 2]);
  });

  it('keeps matching cues with their original index', () => {
    const shown = filterCues(cues, 'ecran');
    expect(shown.map((item) => item.index)).toEqual([0, 2]);
    expect(shown[1].cue).toBe(cues[2]);
    expect(shown[1].matches).toEqual([{ start: 3, end: 8 }]);
  });

  it('returns nothing when no cue matches', () => {
    expect(filterCues(cues, 'batterie')).toEqual([]);
  });
});

describe('parseTimeParam', () => {
  it.each([
    ['600', 600],
    ['0', 0],
    ['12.7', 12],
    [' 42 ', 42],
  ])('reads %s as %s seconds', (value, expected) => {
    expect(parseTimeParam(value)).toBe(expected);
  });

  it('uses the first value of a repeated parameter', () => {
    expect(parseTimeParam(['90', '5'])).toBe(90);
  });

  it.each([
    undefined,
    '',
    'abc',
    '-5',
    '1e3',
    '10m',
    'NaN',
    'Infinity',
    '999999999999',
  ])('rejects %s', (value) => {
    expect(parseTimeParam(value)).toBeNull();
  });
});
