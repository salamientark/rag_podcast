import type { Metadata } from 'next';
import { PodcastGrid } from '@/components/podcast/podcast-grid';
import { copy } from '@/lib/copy/fr';
import { loadPodcastCatalog } from '@/lib/podcast/queries';

export const dynamic = 'force-dynamic';

export const metadata: Metadata = { title: copy.catalog.title };

export default async function PodcastsPage() {
  const { podcasts } = await loadPodcastCatalog();
  return (
    <main className="flex flex-col gap-6">
      <h1 className="text-3xl font-semibold tracking-tight">
        {copy.catalog.title}
      </h1>
      <PodcastGrid podcasts={podcasts} />
    </main>
  );
}
