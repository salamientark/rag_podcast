'use client';

import { SearchIcon } from 'lucide-react';
import { Fragment, memo, useEffect, useMemo, useRef, useState } from 'react';
import { copy } from '@/lib/copy/fr';
import { formatClock } from '@/lib/format';
import type { TranscriptCue } from '@/lib/podcast/schemas';
import { filterCues, type TextRange } from '@/lib/transcript/cues';
import { cn } from '@/lib/utils';

/** Leave the reader alone for this long after they scroll the transcript. */
const USER_SCROLL_PAUSE_MS = 4000;

interface TranscriptProps {
  cues: TranscriptCue[];
  /** Index of the turn being spoken, -1 when this episode is not playing. */
  active: number;
  /** False when cue times do not match the audio file exactly. */
  aligned: boolean;
  onSeek: (seconds: number) => void;
}

function Highlighted({
  text,
  matches,
}: {
  text: string;
  matches: TextRange[];
}) {
  if (matches.length === 0) {
    return text;
  }
  const parts = matches.map((match, position) => (
    <Fragment key={match.start}>
      {text.slice(matches[position - 1]?.end ?? 0, match.start)}
      <mark className="rounded-sm bg-brand/20 text-inherit">
        {text.slice(match.start, match.end)}
      </mark>
    </Fragment>
  ));
  return (
    <>
      {parts}
      {text.slice(matches[matches.length - 1].end)}
    </>
  );
}

/**
 * Memoised: the player reports time several times a second, the list only
 * needs to render again when the current turn changes.
 */
export const Transcript = memo(function Transcript({
  cues,
  active,
  aligned,
  onSeek,
}: TranscriptProps) {
  const [query, setQuery] = useState('');
  const listRef = useRef<HTMLDivElement>(null);
  const activeRef = useRef<HTMLButtonElement>(null);
  const lastUserScroll = useRef(0);

  const shown = useMemo(() => filterCues(cues, query), [cues, query]);
  const searching = query.trim() !== '';

  // Keep the current turn in view by scrolling the list itself, never the
  // page: the reader may be looking at the summary above.
  // biome-ignore lint/correctness/useExhaustiveDependencies: runs when the active cue changes
  useEffect(() => {
    const list = listRef.current;
    const cue = activeRef.current;
    if (!list || !cue) {
      return;
    }
    if (Date.now() - lastUserScroll.current < USER_SCROLL_PAUSE_MS) {
      return;
    }
    const top = cue.offsetTop;
    const bottom = top + cue.offsetHeight;
    const visible =
      top >= list.scrollTop &&
      bottom <= list.scrollTop + list.clientHeight * 0.75;
    if (!visible) {
      list.scrollTo({ top: top - list.clientHeight / 4, behavior: 'smooth' });
    }
  }, [active]);

  // Wheel, touch, scrollbar drag and keyboard all count as the reader
  // taking over; our own smooth scroll fires none of these.
  useEffect(() => {
    const list = listRef.current;
    if (!list) {
      return;
    }
    const noteUserScroll = () => {
      lastUserScroll.current = Date.now();
    };
    const events = ['wheel', 'touchmove', 'pointerdown', 'keydown'] as const;
    for (const name of events) {
      list.addEventListener(name, noteUserScroll, { passive: true });
    }
    return () => {
      for (const name of events) {
        list.removeEventListener(name, noteUserScroll);
      }
    };
  }, []);

  return (
    <div className="flex flex-col gap-3">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
        <label className="flex h-10 min-w-0 flex-1 items-center gap-2 rounded-full border bg-muted/40 px-4 focus-within:ring-2 focus-within:ring-brand/30">
          <SearchIcon
            className="size-4 shrink-0 text-muted-foreground"
            aria-hidden
          />
          <input
            type="search"
            aria-label={copy.transcript.searchLabel}
            placeholder={copy.transcript.searchPlaceholder}
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            className="min-w-0 flex-1 bg-transparent text-sm outline-none placeholder:text-muted-foreground"
          />
        </label>
        {searching && (
          <output
            data-testid="match-count"
            className="text-xs text-muted-foreground"
          >
            {shown.length > 0
              ? copy.transcript.matchCount(shown.length)
              : copy.transcript.noMatch}
          </output>
        )}
      </div>
      <div
        ref={listRef}
        data-testid="transcript"
        // Bottom padding: the last turns must clear the fixed player bar.
        className="relative flex max-h-[70vh] flex-col gap-0.5 overflow-y-auto pr-1 pb-24"
      >
        {shown.map(({ cue, index, matches }) => {
          const isActive = index === active;
          const seconds = cue.start_ms / 1000;
          const clock = `${aligned ? '' : '≈ '}${formatClock(seconds)}`;
          return (
            <button
              key={index}
              type="button"
              ref={isActive ? activeRef : undefined}
              aria-current={isActive ? 'true' : undefined}
              data-cue={index}
              title={copy.transcript.seekTo(clock)}
              onClick={() => onSeek(seconds)}
              className={cn(
                'group grid grid-cols-[3.25rem_1fr] gap-2 rounded-lg border-l-2 border-transparent px-2 py-2.5 text-left text-[15px] leading-relaxed hover:bg-muted/60 sm:grid-cols-[4rem_1fr] sm:gap-3 sm:px-3',
                isActive && 'border-brand bg-brand/10 hover:bg-brand/10',
              )}
            >
              <span
                className={cn(
                  'pt-0.5 text-xs text-muted-foreground tabular-nums group-hover:text-brand',
                  isActive && 'font-semibold text-brand',
                )}
              >
                {clock}
              </span>
              <span>
                <span className="mb-0.5 block text-xs font-semibold tracking-wide text-muted-foreground uppercase">
                  {cue.speaker}
                </span>
                <Highlighted text={cue.text} matches={matches} />
              </span>
            </button>
          );
        })}
      </div>
    </div>
  );
});
