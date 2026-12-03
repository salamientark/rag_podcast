import { copy } from '@/lib/copy/fr';

export default function HomePage() {
  return (
    <main className="flex flex-col gap-8 pt-8 sm:pt-16">
      <div className="flex flex-col gap-3 text-center">
        <h1 className="text-4xl font-semibold tracking-tight sm:text-5xl">
          {copy.home.titleBefore}
          <span className="text-brand">{copy.home.titleAccent}</span>
        </h1>
        <p className="text-lg text-muted-foreground">{copy.home.lead}</p>
      </div>
    </main>
  );
}
