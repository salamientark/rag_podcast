import { HomeAsk } from '@/components/home/home-ask';
import { EpisodeList } from '@/components/podcast/episode-list';
import { copy } from '@/lib/copy/fr';
import { loadEpisodeCatalog, loadPodcastCatalog } from '@/lib/podcast/queries';

export const dynamic = 'force-dynamic';

export default async function HomePage() {
  const { podcasts } = await loadPodcastCatalog();
  // One podcast: its episodes sit right under the question box.
  const only = podcasts.length === 1 ? podcasts[0] : null;
  const episodes = only ? await loadEpisodeCatalog(only.slug) : null;

  return (
    <main className="flex flex-col gap-10 pt-4 sm:pt-10">
      <HomeAsk podcasts={podcasts} />
      {episodes && (
        <section className="flex flex-col gap-3">
          <h2 className="text-xs font-semibold tracking-wide text-muted-foreground uppercase">
            {copy.home.latestEpisodesHeading}
          </h2>
          <EpisodeList slug={episodes.slug} episodes={episodes.episodes} />
        </section>
      )}
    </main>
  );
}
