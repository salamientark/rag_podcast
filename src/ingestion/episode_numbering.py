"""Episode numbering rules, shared by every podcast.

An episode number is the position of the episode in its podcast's history,
oldest first, starting at 1. It is what a listener means by "episode 42 of
this podcast", and it is part of every file path and Qdrant payload, so once
an episode has a number it must keep it.

The RSS feed gives a *preferred* number (the position of the item in the
feed). That is right while the feed holds the whole history. When a feed is
truncated or reordered, the preferred number is either taken by another
episode or would put the episode out of date order; the episode then takes
the next number after the highest one instead.
"""

from collections.abc import Mapping
from datetime import datetime


def assign_episode_number(
    preferred: int, published: datetime, existing: Mapping[int, datetime]
) -> int:
    """Pick the number a new episode gets inside its podcast.

    Args:
        preferred: The position of the episode in the RSS feed (1-based).
        published: Publication date of the new episode.
        existing: Publication date of each number already used by the podcast.

    Returns:
        `preferred` when it is free and keeps numbers in date order (every
        lower number is not newer, every higher number is not older).
        Otherwise one more than the highest number in use.

    Raises:
        ValueError: If `preferred` is lower than 1.
    """
    if preferred < 1:
        raise ValueError(f"Episode numbers start at 1, got {preferred}")
    if not existing:
        return preferred

    if preferred not in existing:
        lower = [n for n in existing if n < preferred]
        higher = [n for n in existing if n > preferred]
        after_previous = not lower or existing[max(lower)] <= published
        before_next = not higher or published <= existing[min(higher)]
        if after_previous and before_next:
            return preferred

    return max(existing) + 1
