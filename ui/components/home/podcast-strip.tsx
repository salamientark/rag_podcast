'use client';

import { type PointerEvent, useEffect, useRef, useState } from 'react';
import { CoverTile } from '@/components/podcast/cover-tile';
import { copy } from '@/lib/copy/fr';
import { wrapOffset } from '@/lib/home/rotation';
import type { PodcastSummary } from '@/lib/podcast/schemas';
import { cn } from '@/lib/utils';

/** Pixels per second of the automatic drift. */
const DRIFT_SPEED = 28;
/** A pointer that moved less than this is a click, not a drag. */
const DRAG_THRESHOLD = 6;

interface PodcastStripProps {
  podcasts: PodcastSummary[];
  selected: string | null;
  onSelect: (slug: string | null) => void;
}

/**
 * A row of podcast covers with their title underneath. When they do not fit, the row loops and drifts
 * slowly; it can be dragged, swiped or scrolled, and pauses under the pointer.
 */
export function PodcastStrip({
  podcasts,
  selected,
  onSelect,
}: PodcastStripProps) {
  const scroller = useRef<HTMLDivElement>(null);
  const firstHalf = useRef<HTMLUListElement>(null);
  const paused = useRef(false);
  const drag = useRef<{ x: number; left: number; moved: boolean } | null>(null);
  const [loops, setLoops] = useState(false);

  // Loop only when one set of chips is wider than the row.
  useEffect(() => {
    const row = scroller.current;
    const half = firstHalf.current;
    if (!row || !half) {
      return;
    }
    const measure = () => setLoops(half.scrollWidth > row.clientWidth);
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(row);
    return () => observer.disconnect();
  }, []);

  useEffect(() => {
    const row = scroller.current;
    const half = firstHalf.current;
    if (!loops || !row || !half) {
      return;
    }
    const still = window.matchMedia('(prefers-reduced-motion: reduce)');
    let frame = 0;
    let last = performance.now();
    let offset = row.scrollLeft;
    const step = (now: number) => {
      const span = half.scrollWidth;
      // Follow the reader's own scrolling, then keep it inside one half.
      if (Math.abs(row.scrollLeft - Math.round(offset)) > 1) {
        offset = row.scrollLeft;
      }
      if (!paused.current && !still.matches) {
        offset += (DRIFT_SPEED * (now - last)) / 1000;
      }
      offset = wrapOffset(offset, span);
      row.scrollLeft = offset;
      last = now;
      frame = requestAnimationFrame(step);
    };
    frame = requestAnimationFrame(step);
    return () => cancelAnimationFrame(frame);
  }, [loops]);

  const onPointerDown = (event: PointerEvent<HTMLDivElement>) => {
    if (event.pointerType !== 'mouse' || !scroller.current) {
      return; // touch already scrolls natively
    }
    drag.current = {
      x: event.clientX,
      left: scroller.current.scrollLeft,
      moved: false,
    };
  };
  const onPointerMove = (event: PointerEvent<HTMLDivElement>) => {
    const state = drag.current;
    if (!state || !scroller.current) {
      return;
    }
    const delta = event.clientX - state.x;
    if (Math.abs(delta) > DRAG_THRESHOLD) {
      state.moved = true;
    }
    if (state.moved) {
      scroller.current.scrollLeft = state.left - delta;
    }
  };
  const endDrag = () => {
    // Cleared after the click event, which reads `moved`.
    const state = drag.current;
    setTimeout(() => {
      if (drag.current === state) {
        drag.current = null;
      }
    }, 0);
  };

  const chips = (duplicate: boolean) =>
    podcasts.map((podcast) => {
      const isSelected = podcast.slug === selected;
      return (
        <li key={podcast.slug} className="shrink-0">
          <button
            type="button"
            data-testid={duplicate ? undefined : 'podcast-chip'}
            aria-pressed={isSelected}
            tabIndex={duplicate ? -1 : undefined}
            onClick={() => {
              if (drag.current?.moved) {
                return;
              }
              onSelect(isSelected ? null : podcast.slug);
            }}
            className="group flex w-24 flex-col items-center gap-2 rounded-2xl p-1 text-center outline-none select-none sm:w-28"
          >
            <CoverTile
              slug={podcast.slug}
              name={podcast.name}
              imageUrl={podcast.cover_url}
              className={cn(
                'w-full text-3xl shadow-sm ring-2 ring-transparent ring-offset-2 ring-offset-background transition group-hover:-translate-y-0.5 group-hover:shadow-md group-focus-visible:ring-foreground/40',
                isSelected && 'ring-brand',
              )}
            />
            <span
              className={cn(
                'line-clamp-2 text-xs leading-snug font-medium text-muted-foreground group-hover:text-foreground',
                isSelected && 'text-brand group-hover:text-brand',
              )}
            >
              {podcast.name}
            </span>
          </button>
        </li>
      );
    });

  const pause = () => {
    paused.current = true;
  };
  const resume = () => {
    paused.current = false;
  };

  return (
    <section
      aria-label={copy.home.stripLabel}
      ref={scroller}
      data-testid="podcast-strip"
      data-loops={loops}
      onPointerEnter={pause}
      onPointerLeave={() => {
        resume();
        endDrag();
      }}
      onPointerDown={onPointerDown}
      onPointerMove={onPointerMove}
      onPointerUp={endDrag}
      onFocus={pause}
      onBlur={resume}
      className={cn(
        'flex cursor-grab overflow-x-auto py-1 [scrollbar-width:none] active:cursor-grabbing [&::-webkit-scrollbar]:hidden',
        loops
          ? '[mask-image:linear-gradient(to_right,transparent,black_8%,black_92%,transparent)]'
          : 'justify-center',
      )}
    >
      <ul ref={firstHalf} className="flex shrink-0 gap-3 pr-3">
        {chips(false)}
      </ul>
      {loops && (
        <ul aria-hidden className="flex shrink-0 gap-3 pr-3">
          {chips(true)}
        </ul>
      )}
    </section>
  );
}
