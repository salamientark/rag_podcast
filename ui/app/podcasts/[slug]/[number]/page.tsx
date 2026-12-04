import type { Metadata } from 'next';
import Link from 'next/link';
import { notFound } from 'next/navigation';
import { DeepLinkPlayer } from '@/components/episode/deep-link-player';
import { EpisodeTranscript } from '@/components/episode/episode-transcript';
import { ListenButton } from '@/components/episode/listen-button';
import { Summary } from '@/components/episode/summary';
import { CoverTile } from '@/components/podcast/cover-tile';
import { copy } from '@/lib/copy/fr';
import { formatDate } from '@/lib/format';
import { trackFromDetail } from '@/lib/player/track';
import {
  loadEpisodeDetail,
  loadEpisodeTranscript,
} from '@/lib/podcast/queries';
import { parseTimeParam } from '@/lib/transcript/cues';

export const dynamic = 'force-dynamic';

interface EpisodePageProps {
  params: Promise<{ slug: string; number: string }>;
  searchParams: Promise<{ t?: string | string[] }>;
}

const HEADING =
  'text-xs font-semibold tracking-wide text-muted-foreground uppercase';

function parseEpisodeNumber(value: string): number | null {
  return /^\d{1,6}$/.test(value) ? Number(value) : null;
}

export async function generateMetadata({
  params,
}: EpisodePageProps): Promise<Metadata> {
  const { slug, number } = await params;
  const episodeNumber = parseEpisodeNumber(number);
  const detail =
    episodeNumber === null
      ? null
      : await loadEpisodeDetail(slug, episodeNumber);
  return detail ? { title: `${detail.title} · ${detail.podcast}` } : {};
}

export default async function EpisodePage({
  params,
  searchParams,
}: EpisodePageProps) {
  const [{ slug, number }, { t }] = await Promise.all([params, searchParams]);
  const episodeNumber = parseEpisodeNumber(number);
  if (episodeNumber === null) {
    notFound();
  }

  const [detail, transcript] = await Promise.all([
    loadEpisodeDetail(slug, episodeNumber),
    // The summary and the player are still useful without the transcript.
    loadEpisodeTranscript(slug, episodeNumber).catch((error: unknown) => {
      console.error('Transcript unavailable:', error);
      return null;
    }),
  ]);
  if (!detail) {
    notFound();
  }

  const track = trackFromDetail(detail);
  const startAt = parseTimeParam(t);
  const speakerCount = transcript?.speakers.length ?? 0;

  return (
    <main className="flex flex-col gap-8">
      {startAt !== null && <DeepLinkPlayer track={track} startAt={startAt} />}
      <div className="flex items-start gap-4 sm:gap-5">
        <CoverTile
          slug={detail.slug}
          name={detail.podcast}
          className="size-20 text-3xl sm:size-24"
        />
        <div className="flex min-w-0 flex-col gap-1.5">
          <Link
            href={`/podcasts/${encodeURIComponent(detail.slug)}`}
            className="text-xs font-semibold tracking-wide text-brand uppercase hover:underline"
          >
            {detail.podcast}
          </Link>
          <h1 className="text-2xl font-semibold tracking-tight">
            {detail.title}
          </h1>
          <span className="text-sm text-muted-foreground">
            {[
              copy.podcast.episodeNumber(detail.number),
              formatDate(detail.published_date),
              speakerCount > 0 ? copy.episode.speakerCount(speakerCount) : null,
            ]
              .filter(Boolean)
              .join(' · ')}
          </span>
          <div className="mt-1">
            <ListenButton track={track} />
          </div>
        </div>
      </div>

      <section className="flex flex-col gap-2">
        <h2 className={HEADING}>{copy.episode.summaryHeading}</h2>
        {detail.summary_markdown ? (
          <Summary markdown={detail.summary_markdown} />
        ) : (
          <p className="text-muted-foreground">{copy.episode.noSummary}</p>
        )}
      </section>

      <section className="flex flex-col gap-3">
        <h2 className={HEADING}>{copy.episode.transcriptHeading}</h2>
        {transcript && transcript.cues.length > 0 ? (
          <EpisodeTranscript track={track} cues={transcript.cues} />
        ) : (
          <p className="text-muted-foreground">{copy.episode.noTranscript}</p>
        )}
      </section>
    </main>
  );
}
