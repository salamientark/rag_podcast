'use client';

import { useRouter } from 'next/navigation';
import { startTransition, useEffect } from 'react';
import { copy } from '@/lib/copy/fr';

interface ErrorPageProps {
  error: Error & { digest?: string };
  reset: () => void;
}

export default function ErrorPage({ error, reset }: ErrorPageProps) {
  const router = useRouter();

  useEffect(() => {
    // The server logs the detail; the browser only gets the digest.
    console.error(error);
  }, [error]);

  return (
    <main className="flex flex-col items-center gap-3 pt-16 text-center">
      <h1 className="text-2xl font-semibold tracking-tight">
        {copy.errors.genericTitle}
      </h1>
      <p className="text-muted-foreground">{copy.errors.genericBody}</p>
      <button
        type="button"
        // reset() alone renders the same failed server payload again: ask
        // the server for a new one first.
        onClick={() =>
          startTransition(() => {
            router.refresh();
            reset();
          })
        }
        className="rounded-full bg-foreground px-4 py-1.5 text-sm font-medium text-background"
      >
        {copy.errors.retry}
      </button>
    </main>
  );
}
