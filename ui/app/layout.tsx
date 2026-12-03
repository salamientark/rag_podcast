import type { Metadata } from 'next';
import { Geist } from 'next/font/google';
import type { CSSProperties, ReactNode } from 'react';
import './globals.css';
import { SiteHeader } from '@/components/layout/site-header';
import { PlayerBar } from '@/components/player/player-bar';
import { AudioPlayerProvider } from '@/components/ui/audio-player';
import { TooltipProvider } from '@/components/ui/tooltip';
import { getSiteConfig } from '@/lib/site-config';

// shadcn's globals.css reads the font from --font-sans.
const geist = Geist({ variable: '--font-sans', subsets: ['latin'] });

export function generateMetadata(): Metadata {
  const site = getSiteConfig();
  return {
    title: { default: site.name, template: `%s · ${site.name}` },
    description: site.tagline,
  };
}

export default function RootLayout({ children }: { children: ReactNode }) {
  const site = getSiteConfig();
  const brand = {
    '--brand': site.accentColor,
    '--brand-foreground': site.accentForeground,
  } as CSSProperties;

  return (
    <html lang="fr" className={`${geist.variable} antialiased`} style={brand}>
      <body className="min-h-screen bg-background font-sans text-foreground">
        <TooltipProvider>
          {/* One provider above the pages: audio keeps playing across navigation. */}
          <AudioPlayerProvider>
            <SiteHeader name={site.name} tagline={site.tagline} />
            <div className="mx-auto w-full max-w-3xl px-4 pt-8 pb-40 sm:px-6 sm:pt-10">
              {children}
            </div>
            <PlayerBar />
          </AudioPlayerProvider>
        </TooltipProvider>
      </body>
    </html>
  );
}
