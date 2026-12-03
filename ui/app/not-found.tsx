import Link from 'next/link';
import { copy } from '@/lib/copy/fr';

export default function NotFound() {
  return (
    <main className="flex flex-col items-center gap-3 pt-16 text-center">
      <h1 className="text-2xl font-semibold tracking-tight">
        {copy.errors.notFoundTitle}
      </h1>
      <p className="text-muted-foreground">{copy.errors.notFoundBody}</p>
      <Link href="/" className="text-brand underline underline-offset-2">
        {copy.errors.backHome}
      </Link>
    </main>
  );
}
