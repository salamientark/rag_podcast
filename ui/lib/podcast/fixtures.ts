/**
 * Sample data in the shapes of the MCP tools. Used while
 * PODCAST_DATA_SOURCE=fixtures, by unit tests and by the smoke test.
 *
 * Two invented podcasts on purpose: it keeps the UI podcast-agnostic.
 * Every episode plays the same short tone file from /public/fixtures.
 */
import type {
  EpisodeCatalog,
  EpisodeDetail,
  EpisodeTranscript,
  PodcastCatalog,
  SearchHit,
  SearchResult,
  TranscriptCue,
} from './schemas';

export const FIXTURE_AUDIO_URL = '/fixtures/episode.mp3';

const CUE_COUNT = 66;
const CUE_STEP_MS = 10_000;

type Show = {
  name: string;
  slug: string;
  speakers: { name: string; role: string | null }[];
  lines: string[];
  episodes: {
    number: number;
    title: string;
    published_date: string;
    description: string;
    has_transcript: boolean;
    has_summary: boolean;
    audio_source: 'bucket' | 'rss';
  }[];
};

const SHOWS: Show[] = [
  {
    name: 'Les Ondes Numériques',
    slug: 'les-ondes-numeriques',
    speakers: [
      { name: 'Alice Martin', role: 'Animatrice' },
      { name: 'Karim Benali', role: 'Chroniqueur' },
      { name: 'Chloé Dubois', role: 'Invitée' },
    ],
    lines: [
      'Bonjour et bienvenue dans ce nouvel épisode consacré au matériel.',
      "Merci de m'accueillir, on va parler des nouvelles consoles portables.",
      "L'autonomie reste le point faible, à peine deux heures en jeu.",
      "Oui, mais l'écran OLED change vraiment l'expérience au quotidien.",
      "Côté prix, on dépasse les six cents euros, c'est élevé pour une console.",
      'Le catalogue de jeux compatibles a doublé depuis le lancement.',
      'Le système est ouvert, on peut installer une autre boutique sans bidouille.',
      'La ventilation se fait entendre dès que le processeur monte en charge.',
      'Les manettes détachables posent encore des problèmes de dérive.',
      'En mode nomade, la définition est réduite pour préserver la batterie.',
      'Le constructeur promet cinq ans de mises à jour logicielles.',
      'La recharge rapide récupère la moitié de la batterie en trente minutes.',
      'Le stockage de base est trop juste, il faut ajouter une carte mémoire.',
      "Le marché de l'occasion fait déjà baisser les prix du premier modèle.",
      'Les développeurs indépendants adorent cette machine pour sa simplicité.',
      'Le jeu en streaming fonctionne bien, à condition d’avoir la fibre.',
      "La réparabilité progresse : l'écran se change avec un simple tournevis.",
      'La concurrence prépare une réponse pour la fin de l’année.',
      'Le poids reste un sujet, on fatigue après une heure à bout de bras.',
      'Les haut-parleurs sont étonnamment bons pour un appareil de cette taille.',
      'Pour un premier achat, le modèle de milieu de gamme suffit largement.',
      "On se retrouve la semaine prochaine pour parler d'intelligence artificielle.",
    ],
    episodes: [
      {
        number: 42,
        title: 'Consoles portables : le match de la rentrée',
        published_date: '2026-11-26',
        description:
          'Autonomie, écran, prix : comparatif des consoles portables du moment.',
        has_transcript: true,
        has_summary: true,
        audio_source: 'bucket',
      },
      {
        number: 41,
        title: 'Assistants vocaux, dix ans après',
        published_date: '2026-11-19',
        description: 'Ce que les assistants vocaux ont changé, et raté.',
        has_transcript: true,
        has_summary: true,
        audio_source: 'bucket',
      },
      {
        number: 40,
        title: 'Faut-il encore acheter un ordinateur fixe ?',
        published_date: '2026-11-12',
        description: 'Tour, portable ou mini PC : comment choisir.',
        has_transcript: true,
        has_summary: true,
        audio_source: 'bucket',
      },
      {
        number: 39,
        title: 'La fibre partout, vraiment ?',
        published_date: '2026-11-05',
        description: 'État du déploiement et alternatives par satellite.',
        has_transcript: true,
        has_summary: true,
        audio_source: 'bucket',
      },
      {
        number: 38,
        title: 'Réparer plutôt que remplacer',
        published_date: '2026-10-29',
        description: "L'indice de réparabilité tient-il ses promesses ?",
        has_transcript: true,
        has_summary: true,
        audio_source: 'bucket',
      },
    ],
  },
  {
    name: 'Café des Sciences',
    slug: 'cafe-des-sciences',
    speakers: [
      { name: 'Hugo Lefèvre', role: 'Animateur' },
      { name: 'Dr Inès Moreau', role: 'Invitée' },
    ],
    lines: [
      'Bienvenue au Café des Sciences, on parle de sommeil aujourd’hui.',
      'Merci, c’est un sujet où les idées reçues sont nombreuses.',
      'Le sommeil profond se concentre surtout en début de nuit.',
      'Une sieste de vingt minutes améliore la vigilance sans gêner la nuit.',
      'La lumière bleue des écrans retarde la sécrétion de mélatonine.',
      'Le café reste actif six heures après la dernière tasse.',
      'Dormir moins de six heures par nuit augmente le risque cardiovasculaire.',
      "Le rêve n'est pas réservé au sommeil paradoxal, contrairement à l'idée reçue.",
      'Les adolescents ont une horloge biologique naturellement décalée.',
      "La température idéale d'une chambre se situe autour de dix-huit degrés.",
      'On ne rattrape pas vraiment une dette de sommeil le week-end.',
      "L'activité physique régulière raccourcit le temps d'endormissement.",
      "L'alcool aide à s'endormir mais fragmente la seconde moitié de la nuit.",
      'Les montres connectées estiment les phases de sommeil, elles ne les mesurent pas.',
      'Chez les seniors, le sommeil devient plus léger et plus morcelé.',
      "L'apnée du sommeil reste largement sous-diagnostiquée en France.",
      'Un rituel du coucher stable aide le cerveau à anticiper la nuit.',
      'La mémoire se consolide pendant le sommeil, surtout après un apprentissage.',
      'Les somnifères ne devraient pas être prescrits plus de quatre semaines.',
      'Le travail de nuit dérègle durablement les rythmes circadiens.',
      "Se lever à heure fixe compte plus que l'heure du coucher.",
      'Merci Inès, et à très vite pour un prochain café.',
    ],
    episodes: [
      {
        number: 15,
        title: 'Que se passe-t-il quand on dort ?',
        published_date: '2026-11-30',
        description: 'Cycles, rêves et idées reçues sur le sommeil.',
        has_transcript: true,
        has_summary: true,
        audio_source: 'bucket',
      },
      {
        number: 14,
        title: 'Le microbiote, notre deuxième cerveau ?',
        published_date: '2026-11-16',
        description: "Ce que la recherche sait vraiment de l'intestin.",
        has_transcript: true,
        has_summary: true,
        // Audio served from the RSS host: timestamps are not aligned.
        audio_source: 'rss',
      },
      {
        number: 13,
        title: 'Comment naît un vaccin',
        published_date: '2026-11-02',
        description: 'Du laboratoire aux essais cliniques.',
        has_transcript: true,
        has_summary: true,
        audio_source: 'bucket',
      },
      {
        number: 12,
        title: 'Les trous noirs en dix questions',
        published_date: '2026-10-19',
        description: 'Épisode en cours de traitement.',
        // Not processed yet: no transcript and no summary.
        has_transcript: false,
        has_summary: false,
        audio_source: 'rss',
      },
    ],
  },
];

function buildCues(show: Show): TranscriptCue[] {
  return Array.from({ length: CUE_COUNT }, (_, index) => ({
    id: index,
    start_ms: index * CUE_STEP_MS,
    end_ms: index === CUE_COUNT - 1 ? null : (index + 1) * CUE_STEP_MS,
    speaker: show.speakers[index % show.speakers.length].name,
    text: show.lines[index % show.lines.length],
  }));
}

function buildSummary(show: Show, title: string): string {
  const [first, second, third] = show.lines.slice(2, 5);
  return [
    `## En bref`,
    '',
    `Dans **${title}**, l'équipe revient sur les points qui font débat.`,
    '',
    '## Points clés',
    '',
    `- ${first}`,
    `- ${second}`,
    `- ${third}`,
    '',
    '## À retenir',
    '',
    `> ${show.lines[10]}`,
  ].join('\n');
}

const uuidOf = (show: Show, number: number) => `fixture-${show.slug}-${number}`;
const keyOf = (slug: string, number: number) => `${slug}/${number}`;

export const PODCAST_CATALOG: PodcastCatalog = {
  podcasts: SHOWS.map((show) => ({
    name: show.name,
    slug: show.slug,
    episode_count: show.episodes.length,
    latest_published: show.episodes[0]?.published_date ?? null,
  })),
};

/** Keyed by podcast slug. */
export const EPISODE_CATALOGS: Record<string, EpisodeCatalog> =
  Object.fromEntries(
    SHOWS.map((show) => [
      show.slug,
      {
        podcast: show.name,
        slug: show.slug,
        episodes: show.episodes.map((episode) => ({
          number: episode.number,
          title: episode.title,
          published_date: episode.published_date,
          has_transcript: episode.has_transcript,
        })),
      },
    ]),
  );

export const EPISODE_DETAILS: EpisodeDetail[] = SHOWS.flatMap((show) =>
  show.episodes.map((episode) => ({
    uuid: uuidOf(show, episode.number),
    podcast: show.name,
    slug: show.slug,
    number: episode.number,
    title: episode.title,
    description: episode.description,
    published_date: episode.published_date,
    stage: episode.has_transcript ? 'EMBEDDED' : 'AUDIO_DOWNLOADED',
    summary_markdown: episode.has_summary
      ? buildSummary(show, episode.title)
      : null,
    audio: {
      url: FIXTURE_AUDIO_URL,
      source: episode.audio_source,
      expires_at: null,
      timestamps_aligned: episode.audio_source === 'bucket',
    },
  })),
);

/** Keyed by `<slug>/<episode number>`. */
export const EPISODE_TRANSCRIPTS: Record<string, EpisodeTranscript> =
  Object.fromEntries(
    SHOWS.flatMap((show) =>
      show.episodes
        .filter((episode) => episode.has_transcript)
        .map((episode) => [
          keyOf(show.slug, episode.number),
          { speakers: show.speakers, cues: buildCues(show) },
        ]),
    ),
  );

export const transcriptKey = keyOf;

function buildHit(
  hitId: string,
  show: Show,
  number: number,
  cueIndexes: number[],
  score: number,
): SearchHit {
  const episode = show.episodes.find((item) => item.number === number);
  if (!episode) {
    throw new Error(`Fixture episode ${show.slug}/${number} does not exist`);
  }
  const cues = buildCues(show);
  const aligned = episode.audio_source === 'bucket';
  return {
    hit_id: hitId,
    episode_uuid: uuidOf(show, number),
    podcast: show.name,
    slug: show.slug,
    number,
    title: episode.title,
    published_date: episode.published_date,
    score,
    audio_aligned: aligned,
    segments: cueIndexes.map((cueIndex, position) => ({
      segment_id: `${hitId}.${position + 1}`,
      start_seconds: cues[cueIndex].start_ms / 1000,
      end_seconds: (cues[cueIndex].start_ms + CUE_STEP_MS) / 1000,
      speaker: cues[cueIndex].speaker,
      text: cues[cueIndex].text,
      approximate: !aligned,
    })),
  };
}

export const SEARCH_RESULT: SearchResult = {
  hits: [
    buildHit('S1', SHOWS[0], 42, [2, 26, 33], 0.91),
    buildHit('S2', SHOWS[1], 15, [5, 25], 0.84),
    buildHit('S3', SHOWS[1], 14, [10], 0.62),
  ],
  notice: null,
};
