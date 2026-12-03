import { EpisodeList } from '@/components/podcast/episode-list';
import { PodcastGrid } from '@/components/podcast/podcast-grid';
import { copy } from '@/lib/copy/fr';
import { loadEpisodeCatalog, loadPodcastCatalog } from '@/lib/podcast/queries';

export const dynamic = 'force-dynamic';

const HEADING =
  'text-xs font-semibold tracking-wide text-muted-foreground uppercase';

/** One podcast: straight to its episodes. Several: a podcast grid. */
async function Catalog() {
  const { podcasts } = await loadPodcastCatalog();
  const only = podcasts.length === 1 ? podcasts[0] : null;
  const episodes = only ? await loadEpisodeCatalog(only.slug) : null;

  if (only && episodes) {
    return (
      <section className="flex flex-col gap-3">
        <h2 className={HEADING}>
          {only.name} · {copy.home.latestEpisodesHeading}
        </h2>
        <EpisodeList slug={episodes.slug} episodes={episodes.episodes} />
      </section>
    );
  }
  return (
    <section className="flex flex-col gap-3">
      <h2 className={HEADING}>{copy.home.podcastsHeading}</h2>
      <PodcastGrid podcasts={podcasts} />
    </section>
  );
}

export default function HomePage() {
  return (
    <main className="flex flex-col gap-10 pt-6 sm:pt-12">
      <div className="flex flex-col gap-3 text-center">
        <h1 className="text-4xl font-semibold tracking-tight sm:text-5xl">
          {copy.home.titleBefore}
          <span className="text-brand">{copy.home.titleAccent}</span>
        </h1>
        <p className="text-lg text-muted-foreground">{copy.home.lead}</p>
      </div>
      <Catalog />
    </main>
  );
}
