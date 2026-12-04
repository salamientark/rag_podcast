'use client';

import { useEffect, useState } from 'react';
import { nextIndex } from '@/lib/home/rotation';

const ROTATE_MS = 2800;

interface RotatingNameProps {
  names: string[];
  /** When set, rotation stops and this text is shown. */
  fixed: string | null;
}

/** The accent part of the home title: cycles through the podcast names. */
export function RotatingName({ names, fixed }: RotatingNameProps) {
  const [index, setIndex] = useState(0);
  const rotating = fixed === null && names.length > 1;

  useEffect(() => {
    if (!rotating) {
      return;
    }
    const timer = setInterval(
      () => setIndex((current) => nextIndex(current, names.length)),
      ROTATE_MS,
    );
    return () => clearInterval(timer);
  }, [rotating, names.length]);

  const text = fixed ?? names[index] ?? names[0] ?? '';
  return (
    // The key restarts the entry animation each time the text changes.
    <span
      key={text}
      data-testid="hero-name"
      className="block min-h-[2.2em] animate-in text-brand sm:min-h-[1.1em] duration-500 fade-in slide-in-from-bottom-2 motion-reduce:animate-none"
    >
      {text}
    </span>
  );
}
