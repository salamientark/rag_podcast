# ui/ — Next.js frontend

Podcast-agnostic reader for the backend's data: podcast list, episode list,
episode page (summary, speaker-labelled timestamped transcript) and one audio
player that keeps playing across pages. The home page has the ask box, but
the answer route (cited answer) is not built yet: asking shows a notice.

The plan and its decisions are in `docs/ui-rework/HANDOFF.md`, a local file
that is not tracked: a rule a reviewer must see is written in this file.

Stack: Next 16 App Router, React 19, Tailwind 4, shadcn `base-nova` (Base UI),
zod 4, `@ai-sdk/mcp`, Biome, Vitest, pnpm.

## Rules

- **Stateless.** No login, no database, no saved history. Do not add one
  without the owner's word, and do not design anything that blocks adding
  accounts later.
- **Podcast-agnostic.** No podcast name, episode count or show-specific text
  in code. The UI shows what the catalog returns. Fixtures hold several invented
  podcasts on purpose.
- **Branding from the environment.** Site name, tagline and accent colour come
  from `lib/site-config.ts`. Use the `brand` colour (`text-brand`, `bg-brand`),
  never a fixed Tailwind colour, for the accent.
- **Copy in one file.** Every user-facing string lives in `lib/copy/fr.ts`.
- **Data through `lib/podcast/data.ts` only.** One function per MCP tool,
  validated by the zod schemas in `lib/podcast/schemas.ts`. If the backend
  changes a shape, change the schema; nothing else parses tool output.
- **Never import from `src/`.** The backend is reached through MCP.
- **Server modules start with `import 'server-only'`** (`lib/mcp/*`,
  `lib/podcast/data.ts`, `lib/podcast/queries.ts`, `lib/site-config.ts`): a
  client component that imports one fails the build. Vitest maps the package
  to `test/server-only.ts`.
- `components/ui/` is vendored (shadcn, ElevenLabs audio player) and excluded
  from Biome. Known local changes, both in `audio-player.tsx`: the `<audio>`
  element has no `crossOrigin` attribute, so audio hosts without CORS headers
  still play; its labels (play, pause, speed, loading, seek position) come
  from `lib/copy/fr.ts` in place of the English literals.

## Layout

| Path | Role |
| --- | --- |
| `app/layout.tsx` | `AudioPlayerProvider`, header, player bar. One provider above all pages |
| `app/page.tsx` | Home: rotating title, podcast strip (click sets the question scope), ask box; one podcast shows its episodes |
| `components/home/` | `HomeAsk`, `RotatingName`, `PodcastStrip` (looping, draggable), `AskBox` |
| `app/podcasts/…` | `/podcasts`, `/podcasts/[slug]`, `/podcasts/[slug]/[number]` (`?t=<seconds>`) |
| `lib/podcast/` | `schemas.ts`, `fixtures.ts`, `data.ts` (fixtures or MCP), `queries.ts` (request-cached reads) |
| `lib/mcp/` | `auth.ts` (1-minute RS256 token), `client.ts` (SSE client per call, closed in `finally`) |
| `lib/transcript/cues.ts` | Active cue, accent-insensitive search, `?t=` parsing |
| `lib/player/track.ts` | `EpisodeTrack`, episode links |
| `components/player/` | `useEpisodePlayer().playAt(track, seconds)`, player bar |
| `components/episode/` | Transcript, summary (Markdown, no raw HTML), listen button, deep link |
| `e2e/smoke.mjs` | Browser smoke test on fixtures |

## Data source

`PODCAST_DATA_SOURCE=fixtures` (default) serves `lib/podcast/fixtures.ts` and
`public/fixtures/episode.mp3` (a generated tone). `mcp` calls the tools
`podcast_catalog`, `episode_catalog`, `episode_detail`, `episode_transcript`
and `search_segments`, which the backend does not provide yet.

With `mcp`, a tool-level error on a lookup (`episode_catalog`,
`episode_detail`, `episode_transcript`) is shown as "not found"; transport,
auth and schema errors reach `app/error.tsx`.

## Gotchas

- The player's `play(item)` resets `currentTime` and reloads. Always start
  playback through `playAt`, which seeks after `loadedmetadata`.
- A browser may refuse to autoplay on a cold `?t=` link. The file is then
  loaded at the right second and waits for a click.
- When `audio.timestamps_aligned` is false the transcript says so and prefixes
  times with `≈`. Bad timestamps are a pipeline problem: do not work around
  them here.
- The transcript scrolls its own list to follow playback, never the page.
- Pages are `force-dynamic`: audio URLs may be presigned and expire.

## Commands

```bash
pnpm dev                 # fixtures by default
pnpm biome check .       # lint and format check (pnpm format to fix)
pnpm typecheck
pnpm test                # vitest, hermetic
pnpm build && pnpm start -p 3217 &   # then:
pnpm smoke               # needs Chrome; CHROME_PATH and SMOKE_BASE_URL override
```

Tests come first for every function with logic; they sit next to the module
(`*.test.ts`).
