"""Tests for parsing formatted transcripts into speaker turns."""

import pytest

from src.query.transcript_turns import (
    Speaker,
    locate_fragment,
    parse_timestamp,
    parse_transcript,
    split_chunk,
)

TRANSCRIPT = """**Speakers:**
* **Alice Martin:** Animatrice (Paris)
* **Bob:** Invité

---

[00:00:00] **Alice Martin:** Bonjour et bienvenue dans cet épisode consacré au matériel.

[00:01:23] **Bob:** Merci de m'accueillir. On va parler des nouvelles consoles portables.

[01:02:03] **Alice Martin:** On arrive déjà à la fin, merci à tous pour votre écoute.
"""


@pytest.mark.parametrize(
    ("raw", "seconds"),
    [
        ("00:00", 0),
        ("01:23", 83),
        ("75:10", 4510),
        ("00:01:23", 83),
        ("01:02:03", 3723),
        ("[00:01:23]", 83),
        (" 1:05 ", 65),
    ],
)
def test_parse_timestamp_accepts_both_formats(raw: str, seconds: int) -> None:
    assert parse_timestamp(raw) == seconds


@pytest.mark.parametrize("raw", ["", "abc", "12", "1:2:3:4", "00:75", "00:00:61"])
def test_parse_timestamp_rejects_malformed_values(raw: str) -> None:
    with pytest.raises(ValueError):
        parse_timestamp(raw)


def test_parse_transcript_reads_the_speakers_header() -> None:
    transcript = parse_transcript(TRANSCRIPT)

    assert transcript.speakers == (
        Speaker(name="Alice Martin", role="Animatrice (Paris)"),
        Speaker(name="Bob", role="Invité"),
    )


def test_parse_transcript_returns_one_turn_per_marker() -> None:
    turns = parse_transcript(TRANSCRIPT).turns

    assert [turn.id for turn in turns] == [0, 1, 2]
    assert [turn.speaker for turn in turns] == ["Alice Martin", "Bob", "Alice Martin"]
    assert [turn.start_ms for turn in turns] == [0, 83_000, 3_723_000]
    assert turns[1].text == (
        "Merci de m'accueillir. On va parler des nouvelles consoles portables."
    )


def test_turn_ends_where_the_next_one_starts_and_the_last_has_no_end() -> None:
    turns = parse_transcript(TRANSCRIPT).turns

    assert [turn.end_ms for turn in turns] == [83_000, 3_723_000, None]


def test_parse_transcript_accepts_short_markers_and_colon_outside_bold() -> None:
    transcript = parse_transcript(
        "[00:05] **Alice**: Premier tour.\n\n[75:10] **Bob**: Second tour.\n"
    )

    assert [(turn.speaker, turn.start_ms) for turn in transcript.turns] == [
        ("Alice", 5_000),
        ("Bob", 4_510_000),
    ]


def test_parse_transcript_keeps_multi_paragraph_turn_text() -> None:
    transcript = parse_transcript(
        "[00:00] **Alice:** Premier paragraphe.\n\nSecond paragraphe.\n\n"
        "[00:30] **Bob:** Réponse.\n"
    )

    assert transcript.turns[0].text == "Premier paragraphe.\n\nSecond paragraphe."


def test_parse_transcript_without_markers_has_no_turns() -> None:
    transcript = parse_transcript("Un texte sans aucun marqueur de temps.")

    assert transcript.turns == ()
    assert transcript.speakers == ()


def test_parse_transcript_with_header_only_has_speakers_and_no_turns() -> None:
    transcript = parse_transcript("**Speakers:**\n* **Alice:** Animatrice\n\n---\n")

    assert transcript.speakers == (Speaker(name="Alice", role="Animatrice"),)
    assert transcript.turns == ()


def test_parse_transcript_skips_a_marker_with_an_invalid_time() -> None:
    transcript = parse_transcript(
        "[00:99] **Alice:** Temps impossible.\n\n[00:30] **Bob:** Valide.\n"
    )

    assert [turn.speaker for turn in transcript.turns] == ["Bob"]


def test_split_chunk_separates_the_leading_fragment_from_the_turns() -> None:
    chunk = (
        "la suite d'une phrase commencée avant.\n\n"
        "[00:01:23] **Bob:** Une réponse complète.\n\n"
        "[00:02:00] **Alice Martin:** Une relance."
    )

    parts = split_chunk(chunk)

    assert parts.leading_fragment == "la suite d'une phrase commencée avant."
    assert [(turn.speaker, turn.start_ms) for turn in parts.turns] == [
        ("Bob", 83_000),
        ("Alice Martin", 120_000),
    ]
    assert parts.turns[0].end_ms == 120_000
    assert parts.turns[1].end_ms is None


def test_split_chunk_strips_a_marker_cut_at_the_start() -> None:
    parts = split_chunk("03] **Bob:** fin de tour.\n\n[00:02:00] **Alice:** Relance.")

    assert parts.leading_fragment == "fin de tour."
    assert [turn.speaker for turn in parts.turns] == ["Alice"]


def test_split_chunk_strips_a_marker_cut_at_the_end() -> None:
    parts = split_chunk("[00:02:00] **Alice:** Relance complète.\n\n[00:03:1")

    assert parts.leading_fragment == ""
    assert parts.turns[0].text == "Relance complète."


def test_split_chunk_strips_a_speaker_cut_at_the_end() -> None:
    parts = split_chunk("[00:02:00] **Alice:** Relance complète.\n\n[00:03:10] **Bo")

    assert parts.turns[0].text == "Relance complète."
    assert len(parts.turns) == 1


def test_split_chunk_drops_the_speakers_header() -> None:
    parts = split_chunk(TRANSCRIPT)

    assert parts.leading_fragment == ""
    assert len(parts.turns) == 3


def test_split_chunk_without_markers_is_all_leading_fragment() -> None:
    parts = split_chunk("  seulement la fin d'un long tour de parole.  ")

    assert parts.leading_fragment == "seulement la fin d'un long tour de parole."
    assert parts.turns == ()


def test_locate_fragment_finds_the_turn_a_chunk_starts_in() -> None:
    chunk = "On va parler des nouvelles consoles portables.\n\n[01:02:03] **Alice"

    turn = locate_fragment(TRANSCRIPT, chunk)

    assert turn is not None
    assert (turn.id, turn.speaker, turn.start_ms) == (1, "Bob", 83_000)


def test_locate_fragment_handles_a_chunk_starting_inside_a_marker() -> None:
    chunk = "1:23] **Bob:** Merci de m'accueillir. On va parler"

    turn = locate_fragment(TRANSCRIPT, chunk)

    assert turn is not None
    assert turn.id == 1


def test_locate_fragment_returns_none_for_text_before_the_first_turn() -> None:
    assert locate_fragment(TRANSCRIPT, "**Speakers:**\n* **Alice Martin:**") is None


def test_locate_fragment_returns_none_when_the_chunk_is_not_in_the_transcript() -> None:
    assert locate_fragment(TRANSCRIPT, "Un passage venu d'un autre épisode.") is None


def test_locate_fragment_returns_none_for_an_empty_chunk() -> None:
    assert locate_fragment(TRANSCRIPT, "   ") is None


def test_parse_transcript_drops_the_end_of_a_turn_followed_by_an_earlier_stamp() -> (
    None
):
    parsed = parse_transcript("[00:10:00] **A:** un\n\n[00:05:00] **B:** deux")

    assert parsed.turns[0].end_ms is None
    assert parsed.turns[1].start_ms == 300_000


def test_parse_transcript_without_markers_stays_fast_on_blank_lines() -> None:
    parsed = parse_transcript("\n" * 20_000 + "* **Bob:** Invité")

    assert parsed.speakers == (Speaker(name="Bob", role="Invité"),)
    assert parsed.turns == ()


@pytest.mark.parametrize("stub", ["[00:03:10] **Bob:*", "[00:03:10] *", "[00:03:10]\n"])
def test_split_chunk_strips_a_marker_cut_inside_its_bold(stub: str) -> None:
    parts = split_chunk(f"[00:02:00] **Alice:** Relance complète.\n\n{stub}")

    assert [turn.text for turn in parts.turns] == ["Relance complète."]


def test_split_chunk_keeps_a_bracketed_number_at_the_end() -> None:
    parts = split_chunk("[00:02:00] **Alice:** voir la note [12]")

    assert parts.turns[0].text == "voir la note [12]"


@pytest.mark.parametrize(
    "start",
    [
        "**Bob:** fin de tour.",
        "ob:** fin de tour.",
        "*Bob:** fin de tour.",
        "** fin de tour.",
    ],
)
def test_split_chunk_strips_a_speaker_name_cut_at_the_start(start: str) -> None:
    parts = split_chunk(f"{start}\n\n[00:02:00] **Alice:** Relance.")

    assert parts.leading_fragment == "fin de tour."


def test_split_chunk_drops_a_speakers_header_cut_at_the_start() -> None:
    parts = split_chunk("* **Bob:** Invité\n\n---\n\n[00:00:00] **Alice:** Bonjour.")

    assert parts.leading_fragment == ""
    assert len(parts.turns) == 1


REPEATED = (
    "[00:00:00] **Alice:** Bienvenue sur le podcast, merci d'être là. Premier sujet.\n\n"
    "[00:10:00] **Bob:** Bienvenue sur le podcast, merci d'être là. Second sujet."
)


def test_locate_fragment_uses_the_whole_chunk_when_its_start_is_repeated() -> None:
    padding = "x" * 80
    transcript = f"[00:00:00] **Alice:** {padding}{padding} un.\n\n[00:10:00] **Bob:** {padding}{padding} deux."

    turn = locate_fragment(transcript, f"{padding}{padding} deux.")

    assert turn is not None
    assert turn.start_ms == 600_000


def test_locate_fragment_returns_none_when_the_chunk_is_ambiguous() -> None:
    assert (
        locate_fragment(REPEATED, "Bienvenue sur le podcast, merci d'être là.") is None
    )


def test_locate_fragment_ignores_line_ending_differences() -> None:
    transcript = "[00:00:05] **Alice:** première ligne\r\nseconde ligne\r\n"

    turn = locate_fragment(transcript, "première ligne\nseconde ligne")

    assert turn is not None
    assert turn.start_ms == 5_000
