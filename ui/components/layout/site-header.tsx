import { AudioLinesIcon } from 'lucide-react';
import Link from 'next/link';
import { copy } from '@/lib/copy/fr';

export function SiteHeader({
  name,
  tagline,
}: {
  name: string;
  tagline: string;
}) {
  return (
    <header className="sticky top-0 z-20 border-b bg-background/80 backdrop-blur">
      <div className="mx-auto flex h-14 max-w-5xl items-center justify-between gap-4 px-4 sm:px-6">
        <Link
          href="/"
          className="flex min-w-0 items-center gap-2 font-semibold tracking-tight"
        >
          <span className="flex size-6 shrink-0 items-center justify-center rounded-md bg-brand text-brand-foreground">
            <AudioLinesIcon className="size-4" aria-hidden />
          </span>
          <span className="truncate">{name}</span>
          <span className="hidden truncate text-sm font-normal text-muted-foreground md:inline">
            · {tagline}
          </span>
        </Link>
        <nav className="flex shrink-0 gap-1 text-sm">
          <Link href="/" className="rounded-md px-3 py-1.5 hover:bg-muted">
            {copy.nav.home}
          </Link>
          <Link
            href="/podcasts"
            className="rounded-md px-3 py-1.5 hover:bg-muted"
          >
            {copy.nav.podcasts}
          </Link>
        </nav>
      </div>
    </header>
  );
}
