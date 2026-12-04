import type { Metadata } from 'next';
import Link from 'next/link';
import { notFound } from 'next/navigation';
import { CoverTile } from '@/components/podcast/cover-tile';
import { EpisodeList } from '@/components/podcast/episode-list';
import { copy } from '@/lib/copy/fr';
import { loadEpisodeCatalog } from '@/lib/podcast/queries';

export const dynamic = 'force-dynamic';

interface PodcastPageProps {
  params: Promise<{ slug: string }>;
}

export async function generateMetadata({
  params,
}: PodcastPageProps): Promise<Metadata> {
  const { slug } = await params;
  const catalog = await loadEpisodeCatalog(slug);
  return catalog ? { title: catalog.podcast } : {};
}

export default async function PodcastPage({ params }: PodcastPageProps) {
  const { slug } = await params;
  const catalog = await loadEpisodeCatalog(slug);
  if (!catalog) {
    notFound();
  }

  return (
    <main className="flex flex-col gap-6">
      <div className="flex items-center gap-4 sm:gap-5">
        <CoverTile
          slug={catalog.slug}
          name={catalog.podcast}
          className="size-20 text-3xl sm:size-24"
        />
        <div className="flex min-w-0 flex-col gap-1">
          <Link
            href="/podcasts"
            className="text-xs font-semibold tracking-wide text-brand uppercase hover:underline"
          >
            {copy.catalog.allPodcasts}
          </Link>
          <h1 className="text-2xl font-semibold tracking-tight sm:text-3xl">
            {catalog.podcast}
          </h1>
          <span className="text-sm text-muted-foreground">
            {copy.catalog.episodeCount(catalog.episodes.length)}
          </span>
        </div>
      </div>
      <section className="flex flex-col gap-3">
        <h2 className="text-xs font-semibold tracking-wide text-muted-foreground uppercase">
          {copy.podcast.episodesHeading}
        </h2>
        <EpisodeList slug={catalog.slug} episodes={catalog.episodes} />
      </section>
    </main>
  );
}
