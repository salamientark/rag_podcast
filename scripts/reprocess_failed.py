#!/usr/bin/env python3
"""
Script to reprocess failed episodes (the ones with a recorded `error_at`).
"""

import csv
from datetime import datetime
import sys
import argparse
import asyncio
from collections import defaultdict
from typing import List, Dict, Any, Optional, Set, Tuple

# Add project root to sys.path if running from scripts directory
import logging
import os
from dataclasses import dataclass, field
from sqlalchemy import tuple_

sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from src.logger import setup_logging
from src.db.database import (
    clear_episode_error,
    get_db_session,
    record_episode_error,
)
from src.db.models import Episode, Podcast, ProcessingStage
from src.pipeline.orchestrator import run_pipeline


# CONSTANTS
DEFAULT_CSV_FILENAME = "reprocess_errors.csv"
LOGGER_NAME = "reprocess_failed"
# Every stage but sync: the feed is not needed to resume an episode, and a
# feed that is down would fail the whole podcast.
REPROCESS_STAGES = ["download", "format_transcript", "embed"]
STAGE_ORDER = list(ProcessingStage)


def parse_arguments() -> argparse.Namespace:
    """Parse command line arguments."""
    parser = argparse.ArgumentParser(description="Reprocess failed episodes")
    parser.add_argument(
        "--limit",
        type=int,
        default=5,
        help="Limit number of episodes to process (default: 5)",
    )
    parser.add_argument(
        "--all",
        action="store_true",
        help="Process all failed episodes (overrides --limit)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Show what would be processed without executing",
    )
    return parser.parse_args()


def get_recitation_failures(
    filename: str = DEFAULT_CSV_FILENAME,
) -> Set[Tuple[str, int]]:
    """
    Read previous errors and identify episodes that failed due to RECITATION.
    Returns a set of (podcast_name, episode_id) tuples.
    """
    exclusions = set()
    if not os.path.isfile(filename):
        return exclusions

    try:
        with open(filename, "r", newline="", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            for row in reader:
                if row.get("finish_reason") == "RECITATION":
                    try:
                        p_name = row["podcast_name"]
                        e_id = int(row["episode_id"])
                        exclusions.add((p_name, e_id))
                    except (ValueError, KeyError):
                        continue
    except Exception as e:
        print(
            f"Warning: Failed to read exclusion list from {filename}: {e}",
            file=sys.stderr,
        )

    return exclusions


def get_failed_episodes(
    limit: Optional[int] = None, exclude_episodes: Optional[Set[Tuple[str, int]]] = None
) -> List[Dict[str, Any]]:
    """
    Get failed episodes from database.
    Returns list of dicts with necessary info to avoid detachment issues.
    """
    with get_db_session() as session:
        query = session.query(Episode).filter(Episode.error_at.isnot(None))

        # Apply exclusions directly in the query
        if exclude_episodes:
            # 1. Fetch all podcasts to map name -> ID
            podcasts = session.query(Podcast.id, Podcast.name).all()
            podcast_map = {name: pid for pid, name in podcasts}

            # 2. Build list of (podcast_id, episode_id) tuples to exclude
            excluded_db_tuples = []
            for p_name, e_id in exclude_episodes:
                if p_name in podcast_map:
                    excluded_db_tuples.append((podcast_map[p_name], e_id))

            # 3. Apply NOT IN filter if we have valid IDs
            if excluded_db_tuples:
                query = query.filter(
                    tuple_(Episode.podcast_id, Episode.episode_id).notin_(
                        excluded_db_tuples
                    )
                )

        # Order by most recent failures (published_date desc)
        query = query.order_by(Episode.published_date.desc())

        if limit is not None:
            query = query.limit(limit)

        episodes = query.all()

        # Extract data while session is open
        result = []
        for ep in episodes:
            # Access podcast_rel to trigger loading
            podcast = ep.podcast_rel
            if podcast:
                result.append(
                    {
                        "uuid": ep.uuid,
                        "episode_id": ep.episode_id,
                        "podcast_id": ep.podcast_id,
                        "podcast_name": podcast.name,
                        "feed_url": podcast.feed_url,
                        "title": ep.title,
                        # Kept to restore the record if the run crashes.
                        "processing_stage": ep.processing_stage,
                        "error_stage": ep.error_stage,
                        "error_message": ep.error_message,
                    }
                )
            else:
                # Fallback if relationship not loaded or missing (shouldn't happen with FK)
                print(
                    f"Warning: Episode {ep.uuid} has no associated podcast",
                    file=sys.stderr,
                )

        return result


def save_error(
    failures: List[Dict[str, Any]], filename: str = DEFAULT_CSV_FILENAME
) -> None:
    """
    Save failed episodes to a CSV file.

    Args:
        failures: List of dicts with error details
        filename: Output CSV filename
    """
    if not failures:
        return

    fieldnames = [
        "podcast_name",
        "episode_name",
        "episode_id",
        "finish_reason",
        "notes",
        "timestamp",
    ]

    try:
        file_exists = os.path.isfile(filename)
        with open(filename, "a", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            if not file_exists:
                writer.writeheader()

            timestamp = datetime.now().isoformat()
            for error in failures:
                row = {
                    "podcast_name": error.get("podcast_name", ""),
                    "episode_name": error.get("episode_name", ""),
                    "episode_id": error.get("episode_id", ""),
                    "finish_reason": error.get("finish_reason", "unknown"),
                    "notes": error.get("notes", ""),
                    "timestamp": timestamp,
                }
                writer.writerow(row)
        print(f"Errors saved to {filename}")
    except Exception as e:
        print(f"Failed to save errors to CSV: {e}", file=sys.stderr)


@dataclass(frozen=True)
class ReprocessOutcome:
    """How the attempted episodes ended, read back from the database.

    Attributes:
        succeeded: UUIDs now EMBEDDED with no recorded failure.
        still_failed: UUIDs with a recorded failure after the run.
        unfinished: UUIDs with no failure that did not reach EMBEDDED; a
            later pipeline run picks them up.
        pipeline_failures: Failure entries returned by `run_pipeline`.
        crashed_podcasts: (podcast name, error) of runs that raised.
    """

    succeeded: list[str] = field(default_factory=list)
    still_failed: list[str] = field(default_factory=list)
    unfinished: list[str] = field(default_factory=list)
    pipeline_failures: list[Dict[str, Any]] = field(default_factory=list)
    crashed_podcasts: list[Tuple[str, str]] = field(default_factory=list)


def fetch_episode_states(
    uuids: List[str],
) -> Dict[str, Tuple[ProcessingStage, Optional[datetime]]]:
    """Read the stage and failure time of the given episodes.

    Args:
        uuids: UUIDs of the episodes.

    Returns:
        Mapping of UUID to (processing_stage, error_at).
    """
    with get_db_session() as session:
        rows = (
            session.query(Episode.uuid, Episode.processing_stage, Episode.error_at)
            .filter(Episode.uuid.in_(uuids))
            .all()
        )
        return {str(uuid): (stage, error_at) for uuid, stage, error_at in rows}


def restore_errors(episodes: List[Dict[str, Any]]) -> None:
    """Record again the failure of episodes a crashed run did not move on.

    An episode keeps a cleared record when it already has a new failure or
    when its stage advanced: the run did reprocess it.

    Args:
        episodes: Episodes as `get_failed_episodes` returns them.
    """
    logger = logging.getLogger(LOGGER_NAME)
    states = fetch_episode_states([ep["uuid"] for ep in episodes])
    for ep in episodes:
        stage, error_at = states.get(ep["uuid"], (ep["processing_stage"], None))
        advanced = STAGE_ORDER.index(stage) > STAGE_ORDER.index(ep["processing_stage"])
        if error_at is not None or advanced:
            continue
        try:
            record_episode_error(ep["uuid"], ep["error_stage"], ep["error_message"])
        except Exception:
            logger.exception(
                f"Could not restore the failure of episode {ep['uuid']} "
                f"({ep['error_stage']}): {ep['error_message']}"
            )


async def run_batch(episodes: List[Dict[str, Any]], force: bool) -> list:
    """Clear the episodes' failures and run the pipeline on them.

    If the run raises, the failures it did not get to are recorded again
    before the exception goes on.

    Args:
        episodes: Failed episodes of one podcast.
        force: Passed to `run_pipeline`; needed to select EMBEDDED episodes.

    Returns:
        The failure entries `run_pipeline` returned.
    """
    if not episodes:
        return []
    first = episodes[0]
    for ep in episodes:
        clear_episode_error(ep["uuid"])
    try:
        return await run_pipeline(
            episodes_id=[ep["episode_id"] for ep in episodes],
            podcast_id=first["podcast_id"],
            podcast_name=first["podcast_name"],
            feed_url=first["feed_url"],
            stages=REPROCESS_STAGES,
            use_cloud_storage=True,
            verbose=True,
            force=force,
        )
    except Exception:
        restore_errors(episodes)
        raise


async def reprocess_podcast(episodes: List[Dict[str, Any]]) -> list:
    """Reprocess the failed episodes of one podcast.

    An episode resumes after its last completed stage. One already EMBEDDED
    (it failed during a forced run) is only selected by a forced run, which
    redoes every stage, transcription included; it gets its own call so the
    others are not forced.

    Args:
        episodes: Failed episodes, all of the same podcast.

    Returns:
        The failure entries `run_pipeline` returned.
    """
    is_embedded = [
        ep["processing_stage"] == ProcessingStage.EMBEDDED for ep in episodes
    ]
    embedded = [ep for ep, done in zip(episodes, is_embedded) if done]
    resumable = [ep for ep, done in zip(episodes, is_embedded) if not done]
    failures = await run_batch(resumable, force=False)
    failures += await run_batch(embedded, force=True)
    return failures


async def reprocess(failed_episodes: List[Dict[str, Any]]) -> ReprocessOutcome:
    """Reprocess failed episodes podcast by podcast and read back the result.

    Args:
        failed_episodes: Episodes as `get_failed_episodes` returns them.

    Returns:
        How each attempted episode ended.
    """
    logger = logging.getLogger(LOGGER_NAME)
    by_podcast: Dict[int, List[Dict[str, Any]]] = defaultdict(list)
    for ep in failed_episodes:
        by_podcast[ep["podcast_id"]].append(ep)

    pipeline_failures: list = []
    crashed: list[Tuple[str, str]] = []
    for p_id, episodes in by_podcast.items():
        name = episodes[0]["podcast_name"]
        logger.info(
            f"Processing {len(episodes)} episodes for podcast '{name}' (ID: {p_id}): "
            f"{[ep['episode_id'] for ep in episodes]}"
        )
        try:
            pipeline_failures.extend(await reprocess_podcast(episodes))
        except Exception as e:
            crashed.append((name, str(e)))
            logger.error(f"Failed to reprocess podcast {name}: {e}", exc_info=True)
            print(f"Failed to reprocess podcast {name}: {e}", file=sys.stderr)

    uuids = [ep["uuid"] for ep in failed_episodes]
    states = fetch_episode_states(uuids)
    outcome = ReprocessOutcome(
        pipeline_failures=pipeline_failures, crashed_podcasts=crashed
    )
    for uuid in uuids:
        stage, error_at = states.get(uuid, (None, None))
        if error_at is not None:
            outcome.still_failed.append(uuid)
        elif stage == ProcessingStage.EMBEDDED:
            outcome.succeeded.append(uuid)
        else:
            outcome.unfinished.append(uuid)
    return outcome


def log_summary(
    logger: logging.Logger, attempted: int, skipped: int, outcome: ReprocessOutcome
) -> None:
    """Log the counts of a reprocess run.

    Args:
        logger: The script's logger.
        attempted: Number of failed episodes selected.
        skipped: Number excluded for an earlier RECITATION error.
        outcome: How the attempted episodes ended.
    """
    logger.info("=== REPROCESS SUMMARY ===")
    logger.info(f"Skipped (RECITATION): {skipped}")
    logger.info(f"Total attempted: {attempted}")
    logger.info(f"Successfully reprocessed: {len(outcome.succeeded)}")
    logger.info(f"Failed to reprocess: {len(outcome.still_failed)}")
    logger.info(f"Resumable, not finished: {len(outcome.unfinished)}")
    logger.info("=== REPROCESS COMPLETED ===")


async def main() -> None:
    """Main entry point; exits 1 when a podcast's run crashed."""
    args = parse_arguments()
    logger = setup_logging(
        logger_name=LOGGER_NAME,
        log_file="logs/reprocess_failed.log",
        verbose=True,
    )
    logger.info("=== REPROCESS FAILED EPISODES STARTED ===")

    exclusions = get_recitation_failures()
    if exclusions:
        logger.info(
            f"Found {len(exclusions)} episodes to skip from previous RECITATION errors."
        )
    if args.dry_run:
        logger.info("DRY RUN MODE ENABLED")
        print("DRY RUN MODE ENABLED - No changes will be made")

    limit = None if args.all else args.limit
    logger.info(f"Mode: {'ALL' if args.all else f'Limit {limit}'}")

    try:
        failed_episodes = get_failed_episodes(limit, exclude_episodes=exclusions)
    except Exception as e:
        logger.error(f"Error fetching failed episodes: {e}")
        print(f"Error fetching failed episodes: {e}", file=sys.stderr)
        sys.exit(1)

    if not failed_episodes:
        logger.info("No failed episodes found.")
        print("No failed episodes found.")
        return
    logger.info(f"Found {len(failed_episodes)} failed episodes.")
    print(f"Found {len(failed_episodes)} failed episodes.")

    if args.dry_run:
        for ep in failed_episodes:
            print(
                f"  {ep['podcast_name']} #{ep['episode_id']} at "
                f"{ep['processing_stage'].value}, failed {ep['error_stage'].value}"
            )
        return

    outcome = await reprocess(failed_episodes)
    save_error(outcome.pipeline_failures)
    log_summary(logger, len(failed_episodes), len(exclusions), outcome)
    if outcome.crashed_podcasts:
        logger.warning("Some podcasts failed to reprocess:")
        for name, error in outcome.crashed_podcasts:
            logger.warning(f"- {name}: {error}")
            print(f"Failed to reprocess podcast {name}: {error}", file=sys.stderr)
        sys.exit(1)
    print("Reprocessing completed successfully.")


if __name__ == "__main__":
    asyncio.run(main())
