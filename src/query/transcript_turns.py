"""Parse formatted transcripts into timestamped speaker turns.

A formatted transcript is a ``**Speakers:**`` header followed by turns written
``[HH:MM:SS] **Speaker Name:** text`` (``[MM:SS]`` is also accepted). Chunks
stored in the vector database are cut from that text by token count, so a chunk
can start in the middle of a turn, or even in the middle of a marker.

This module is pure: no I/O, no network, no model call.
"""

import re
from dataclasses import dataclass

_TIME_PATTERN = r"\d{1,3}:\d{2}(?::\d{2})?"
_NAME_PATTERN = r"\*\*([^*\n]+?)(?::\*\*|\*\*:)"
_MARKER = re.compile(rf"\[({_TIME_PATTERN})\]\s*{_NAME_PATTERN}[ \t]*")
_SPEAKER_LINE = re.compile(rf"^\s*[*\-•]\s*{_NAME_PATTERN}[ \t]*(.*)$", re.MULTILINE)
_CUT_AT_START = re.compile(rf"^[\d:]*\]\s*(?:{_NAME_PATTERN})?\s*")
_CUT_AT_END = re.compile(r"\[[\d:]*\]?\s*(?:\*\*[^*\n]*)?$")
_SPEAKERS_HEADER = "**Speakers:**"
_PROBE_LENGTH = 80
_MS_PER_SECOND = 1000


@dataclass(frozen=True)
class Speaker:
    """One line of the transcript's speakers header."""

    name: str
    role: str


@dataclass(frozen=True)
class Turn:
    """One speaker turn.

    Attributes:
        id: Position of the turn in the parsed text, starting at 0.
        start_ms: Start time in milliseconds.
        end_ms: Start time of the next turn, or None for the last one.
        speaker: Speaker name as written in the marker.
        text: What was said, without the marker.
    """

    id: int
    start_ms: int
    end_ms: int | None
    speaker: str
    text: str


@dataclass(frozen=True)
class Transcript:
    """A parsed transcript: its speakers header and its turns."""

    speakers: tuple[Speaker, ...]
    turns: tuple[Turn, ...]


@dataclass(frozen=True)
class ChunkParts:
    """A chunk split at its turn markers.

    Attributes:
        leading_fragment: Text before the first marker: the end of a turn that
            started in an earlier chunk. Empty when the chunk starts on a marker.
        turns: Turns whose marker is inside the chunk, ids local to the chunk.
    """

    leading_fragment: str
    turns: tuple[Turn, ...]


def parse_timestamp(value: str) -> int:
    """Convert a ``MM:SS`` or ``HH:MM:SS`` timestamp to seconds.

    Minutes may exceed 59 in the ``MM:SS`` form (``75:10``). Surrounding
    brackets and spaces are ignored.

    Args:
        value: The timestamp, with or without its brackets.

    Returns:
        The number of seconds from the start of the audio.

    Raises:
        ValueError: If the value is not a valid timestamp.
    """
    cleaned = value.strip().removeprefix("[").removesuffix("]").strip()
    parts = cleaned.split(":")
    if len(parts) not in (2, 3) or not all(part.isdigit() for part in parts):
        raise ValueError(f"Invalid timestamp: {value!r}")

    numbers = [int(part) for part in parts]
    seconds = numbers[-1]
    minutes = numbers[-2]
    hours = numbers[0] if len(numbers) == 3 else 0
    if seconds >= 60 or (len(numbers) == 3 and minutes >= 60):
        raise ValueError(f"Invalid timestamp: {value!r}")

    return hours * 3600 + minutes * 60 + seconds


def _scan_turns(text: str) -> list[tuple[int, Turn]]:
    """Find every turn of a text with the offset of its marker.

    A marker whose time is invalid is not a turn: its text stays in the turn
    before it.

    Args:
        text: A transcript, or a chunk of one.

    Returns:
        ``(marker_offset, turn)`` pairs in reading order.
    """
    markers: list[tuple[re.Match[str], int]] = []
    for match in _MARKER.finditer(text):
        try:
            markers.append((match, parse_timestamp(match.group(1))))
        except ValueError:
            continue

    found: list[tuple[int, Turn]] = []
    for index, (match, seconds) in enumerate(markers):
        following = markers[index + 1] if index + 1 < len(markers) else None
        text_end = following[0].start() if following else len(text)
        turn = Turn(
            id=index,
            start_ms=seconds * _MS_PER_SECOND,
            end_ms=following[1] * _MS_PER_SECOND if following else None,
            speaker=match.group(2).strip(),
            text=text[match.end() : text_end].strip(),
        )
        found.append((match.start(), turn))
    return found


def parse_transcript(text: str) -> Transcript:
    """Parse a whole formatted transcript.

    Args:
        text: Content of a formatted transcript file.

    Returns:
        The speakers of the header and the turns, in order. Both are empty for
        a text that holds none.
    """
    scanned = _scan_turns(text)
    header = text[: scanned[0][0]] if scanned else text
    speakers = tuple(
        Speaker(name=match.group(1).strip(), role=match.group(2).strip())
        for match in _SPEAKER_LINE.finditer(header)
    )
    return Transcript(speakers=speakers, turns=tuple(turn for _, turn in scanned))


def split_chunk(text: str) -> ChunkParts:
    """Split a chunk into its leading fragment and its turns.

    Markers cut by the chunk boundary, at the start or at the end, are removed.
    The speakers header is not speech and is dropped.

    Args:
        text: Text of one chunk.

    Returns:
        The leading fragment and the turns that have text.
    """
    cleaned = _CUT_AT_END.sub("", text)
    scanned = _scan_turns(cleaned)
    leading = cleaned[: scanned[0][0]] if scanned else cleaned

    if _SPEAKERS_HEADER in leading:
        leading = ""
    leading = _CUT_AT_START.sub("", leading.strip()).strip()

    turns = tuple(turn for _, turn in scanned if turn.text)
    return ChunkParts(leading_fragment=leading, turns=turns)


def locate_fragment(transcript_text: str, chunk_text: str) -> Turn | None:
    """Find the turn of a transcript in which a chunk starts.

    A chunk that starts mid-turn carries no marker for its first lines. Their
    speaker and start time are those of the last marker before the place where
    the chunk begins in the full transcript.

    Args:
        transcript_text: The full formatted transcript.
        chunk_text: Text of a chunk cut from that transcript.

    Returns:
        The turn the chunk starts in, with its id in the full transcript. None
        when the chunk is empty, is not found, or starts before the first turn.
    """
    probe = chunk_text.strip()[:_PROBE_LENGTH]
    if not probe:
        return None

    position = transcript_text.find(probe)
    if position < 0:
        return None

    located: Turn | None = None
    for offset, turn in _scan_turns(transcript_text):
        if offset > position:
            break
        located = turn
    return located
