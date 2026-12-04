'use client';

import { ArrowRightIcon } from 'lucide-react';
import Link from 'next/link';
import { useState } from 'react';
import { copy } from '@/lib/copy/fr';
import type { PodcastSummary } from '@/lib/podcast/schemas';
import { AskBox } from './ask-box';
import { PodcastStrip } from './podcast-strip';
import { RotatingName } from './rotating-name';

/** Home hero: rotating title, podcast strip and the question box. */
export function HomeAsk({ podcasts }: { podcasts: PodcastSummary[] }) {
  const single = podcasts.length === 1 ? podcasts[0] : null;
  const [selected, setSelected] = useState<string | null>(null);
  const [asked, setAsked] = useState(false);
  const scope =
    single ?? podcasts.find((podcast) => podcast.slug === selected) ?? null;
  const names =
    podcasts.length > 0
      ? podcasts.map((podcast) => podcast.name)
      : [copy.home.titleAll];

  return (
    <div className="flex flex-col gap-7">
      <div className="flex flex-col gap-3 text-center">
        <h1 className="text-4xl leading-[1.1] font-semibold tracking-tight text-balance sm:text-6xl">
          {copy.home.titleVerb}
          <RotatingName names={names} fixed={scope?.name ?? null} />
        </h1>
        <p className="text-lg text-muted-foreground">{copy.home.lead}</p>
      </div>

      {podcasts.length > 1 && (
        <PodcastStrip
          podcasts={podcasts}
          selected={selected}
          onSelect={setSelected}
        />
      )}

      <AskBox
        scope={scope}
        canClearScope={!single}
        onClearScope={() => setSelected(null)}
        // The answer route is the next step: say so instead of failing quietly.
        onAsk={() => setAsked(true)}
      />

      {asked && (
        <output
          data-testid="ask-notice"
          className="-mt-3 rounded-xl bg-muted px-4 py-3 text-center text-sm text-muted-foreground"
        >
          {copy.ask.comingSoon}
        </output>
      )}

      {scope && !single && (
        <Link
          href={`/podcasts/${encodeURIComponent(scope.slug)}`}
          className="-mt-3 inline-flex items-center justify-center gap-1 text-sm text-brand hover:underline"
        >
          {copy.home.seeEpisodes(scope.name)}
          <ArrowRightIcon className="size-3.5" aria-hidden />
        </Link>
      )}
    </div>
  );
}
