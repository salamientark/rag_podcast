'use client';

import { ArrowUpIcon, XIcon } from 'lucide-react';
import { type FormEvent, type KeyboardEvent, useEffect, useState } from 'react';
import { CoverTile } from '@/components/podcast/cover-tile';
import { copy } from '@/lib/copy/fr';
import { nextIndex } from '@/lib/home/rotation';
import type { PodcastSummary } from '@/lib/podcast/schemas';

const EXAMPLE_MS = 3500;

interface AskBoxProps {
  /** Podcast the question is limited to, null for all of them. */
  scope: PodcastSummary | null;
  /** Hide the "clear scope" control when there is nothing to go back to. */
  canClearScope: boolean;
  onClearScope: () => void;
  onAsk: (question: string) => void;
}

/** The large question box. Example questions rotate while it is empty. */
export function AskBox({
  scope,
  canClearScope,
  onClearScope,
  onAsk,
}: AskBoxProps) {
  const [question, setQuestion] = useState('');
  const [example, setExample] = useState(0);
  const empty = question === '';

  useEffect(() => {
    if (!empty || scope) {
      return;
    }
    const timer = setInterval(
      () =>
        setExample((current) => nextIndex(current, copy.ask.examples.length)),
      EXAMPLE_MS,
    );
    return () => clearInterval(timer);
  }, [empty, scope]);

  const submit = (event?: FormEvent) => {
    event?.preventDefault();
    const text = question.trim();
    if (text) {
      onAsk(text);
    }
  };
  const onKeyDown = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    if (
      event.key === 'Enter' &&
      !event.shiftKey &&
      !event.nativeEvent.isComposing
    ) {
      submit(event);
    }
  };

  return (
    <form
      onSubmit={submit}
      data-testid="ask-box"
      className="flex flex-col gap-3 rounded-3xl border bg-card p-4 shadow-lg shadow-black/5 transition-shadow focus-within:ring-2 focus-within:ring-brand/30 sm:p-5"
    >
      <textarea
        aria-label={copy.ask.label}
        rows={3}
        value={question}
        onChange={(event) => setQuestion(event.target.value)}
        onKeyDown={onKeyDown}
        placeholder={
          scope
            ? copy.ask.placeholderScoped(scope.name)
            : copy.ask.examples[example]
        }
        className="min-h-24 w-full resize-none bg-transparent text-lg leading-relaxed outline-none placeholder:text-muted-foreground sm:min-h-28 sm:text-xl"
      />
      <div className="flex items-center justify-between gap-3">
        <span
          data-testid="ask-scope"
          className="flex min-w-0 items-center gap-2 rounded-full bg-muted py-1 pr-3 pl-1 text-sm font-medium"
        >
          {scope ? (
            <>
              <CoverTile
                slug={scope.slug}
                name={scope.name}
                imageUrl={scope.cover_url}
                className="size-6 rounded-full text-[10px]"
              />
              <span className="truncate">{scope.name}</span>
              {canClearScope && (
                <button
                  type="button"
                  aria-label={copy.ask.clearScope}
                  title={copy.ask.clearScope}
                  onClick={onClearScope}
                  className="-mr-1 rounded-full p-0.5 text-muted-foreground hover:bg-background hover:text-foreground"
                >
                  <XIcon className="size-3.5" aria-hidden />
                </button>
              )}
            </>
          ) : (
            <span className="pl-2">{copy.ask.scopeAll}</span>
          )}
        </span>
        <span className="hidden flex-1 text-right text-xs text-muted-foreground sm:block">
          {copy.ask.hint}
        </span>
        <button
          type="submit"
          aria-label={copy.ask.send}
          disabled={question.trim() === ''}
          className="flex size-11 shrink-0 items-center justify-center rounded-full bg-brand text-brand-foreground transition-opacity disabled:opacity-30"
        >
          <ArrowUpIcon className="size-5" aria-hidden />
        </button>
      </div>
    </form>
  );
}
