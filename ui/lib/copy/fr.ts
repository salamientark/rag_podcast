/** All user-facing copy. Swap this file to change the UI language. */
export const copy = {
  nav: {
    home: 'Accueil',
    podcasts: 'Podcasts',
  },
  home: {
    titleBefore: 'Demandez aux ',
    titleAccent: 'podcasts',
    lead: "Des réponses sourcées, avec le moment exact de l'épisode à écouter.",
    podcastsHeading: 'Podcasts',
    latestEpisodesHeading: 'Derniers épisodes',
  },
  catalog: {
    title: 'Podcasts',
    empty: "Aucun podcast n'est encore disponible.",
    episodeCount: (count: number) =>
      count > 1 ? `${count} épisodes` : `${count} épisode`,
    latest: (date: string) => `Dernier épisode le ${date}`,
    allPodcasts: 'Tous les podcasts',
  },
  podcast: {
    episodesHeading: 'Épisodes',
    empty: "Ce podcast n'a pas encore d'épisode.",
    noTranscript: 'Sans transcription',
    episodeNumber: (number: number) => `Épisode ${number}`,
  },
  episode: {
    listen: 'Écouter',
    summaryHeading: 'Résumé',
    transcriptHeading: 'Transcription',
    noSummary: "Le résumé de cet épisode n'est pas encore disponible.",
    noTranscript:
      "La transcription de cet épisode n'est pas encore disponible.",
    approximate: 'Horodatage approximatif',
    approximateHint:
      "L'audio de cet épisode n'est pas aligné sur la transcription : la lecture démarre près du passage, pas exactement dessus.",
    speakerCount: (count: number) =>
      count > 1 ? `${count} intervenants` : `${count} intervenant`,
  },
  transcript: {
    searchLabel: 'Rechercher dans la transcription',
    searchPlaceholder: 'Rechercher dans la transcription…',
    matchCount: (count: number) =>
      count > 1 ? `${count} passages` : `${count} passage`,
    noMatch: 'Aucun passage ne correspond.',
    seekTo: (time: string) => `Écouter à partir de ${time}`,
  },
  player: {
    regionLabel: 'Lecteur audio',
    openEpisode: "Ouvrir la page de l'épisode",
    error: "Impossible de lire l'audio de cet épisode.",
  },
  errors: {
    notFoundTitle: 'Page introuvable',
    notFoundBody: "Cette page n'existe pas ou n'existe plus.",
    genericTitle: 'Un problème est survenu',
    genericBody:
      'Les données des podcasts sont momentanément indisponibles. Réessayez dans un instant.',
    retry: 'Réessayer',
    backHome: "Retour à l'accueil",
  },
} as const;
