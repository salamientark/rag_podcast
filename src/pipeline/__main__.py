#!/usr/bin/env python3
"""
CLI interface for the podcast processing pipeline.

This pipeline orchestrates the complete workflow from RSS feed to vector embeddings:
    1. Sync episodes from RSS feed
    2. Download audio files
    3. Transcribe with speaker diarization
    4. Chunk transcripts for RAG
    5. Generate and store embeddings in Qdrant

Usage:
    uv run -m src.pipeline --podcast rdv-tech --full
    uv run -m src.pipeline --podcast "Le rendez-vous Tech" --limit 5
    uv run -m src.pipeline --podcast rdv-tech --episode-id 672 680

Examples:
    # Using podcast slug
    uv run -m src.pipeline --podcast rdv-tech --full
    uv run -m src.pipeline --podcast rdv-tech --limit 5
    uv run -m src.pipeline --podcast rdv-tech --episode-id 672 680

    # Using full podcast name
    uv run -m src.pipeline --podcast "Le rendez-vous Tech" --full

    # Other options
    uv run -m src.pipeline --podcast rdv-tech --stages format_transcript,embed --limit 10
    uv run -m src.pipeline --podcast rdv-tech --episode-id 672 --force
    uv run -m src.pipeline --podcast rdv-tech --dry-run --verbose
"""

import sys
import argparse
import asyncio
import logging
from typing import List, Optional

from src.logger import setup_logging
from src.db.database import (
    get_db_session,
    get_podcast_by_name_or_slug,
    get_all_podcasts,
)
from src.db.models import Episode, ProcessingStage, Podcast
from src.retry_config import get_provider_max_attempts
from .orchestrator import run_pipeline

# Exit code of a run that finished but left episodes failed (a crash exits 1).
EXIT_EPISODE_FAILURES = 2
# Key of `count_episodes_by_stage` that overlaps the per-stage counts.
FAILED_COUNT_KEY = "failed"


def check_retry_budget() -> Optional[str]:
    """Check PROVIDER_MAX_ATTEMPTS before the run, dry or real.

    `run_pipeline` validates it too, but a dry run exits before reaching it
    and would report success for a value the real run rejects.

    Returns:
        The error message when the value is invalid, None otherwise.
    """
    try:
        get_provider_max_attempts()
    except ValueError as e:
        return str(e)
    return None


def validate_stages(stage_names: List[str]) -> tuple[List[ProcessingStage], List[str]]:
    """
    Map CLI stage name strings to their corresponding ProcessingStage enum values.

    Parameters:
        stage_names (List[str]): Iterable of stage names provided via the CLI (e.g., "sync", "download", "format_transcript", "embed").

    Returns:
        tuple[List[ProcessingStage], List[str]]: A pair where the first element is a list of recognized ProcessingStage enum values in the same order as valid input names, and the second element is a list of input names that were not recognized.
    """
    valid_stages = []
    invalid_names = []

    # CLI stage names that match orchestrator expectations
    cli_to_enum_map = {
        "sync": ProcessingStage.SYNCED,
        "download": ProcessingStage.AUDIO_DOWNLOADED,
        "format_transcript": ProcessingStage.FORMATTED_TRANSCRIPT,
        "embed": ProcessingStage.EMBEDDED,
    }

    for name in stage_names:
        if name in cli_to_enum_map:
            valid_stages.append(cli_to_enum_map[name])
        else:
            invalid_names.append(name)

    return valid_stages, invalid_names


def count_episodes_by_stage(podcast_id: Optional[int] = None) -> dict:
    """
    Count episodes grouped by processing stage.

    Args:
        podcast_id: If provided, only count episodes for this podcast.

    Returns:
        dict: Mapping from `ProcessingStage.value` (stage name) to the integer count of `Episode` records in that stage, plus `failed`: the episodes with a recorded failure, whatever their stage. Returns an empty dict and prints an error to stderr if a database error occurs.
    """
    try:
        with get_db_session() as session:
            counts = {}
            for stage in ProcessingStage:
                query = session.query(Episode).filter_by(processing_stage=stage)
                if podcast_id:
                    query = query.filter_by(podcast_id=podcast_id)
                counts[stage.value] = query.count()
            failed = session.query(Episode).filter(Episode.error_at.isnot(None))
            if podcast_id:
                failed = failed.filter_by(podcast_id=podcast_id)
            counts[FAILED_COUNT_KEY] = failed.count()
            return counts
    except Exception as e:
        print(f"✗ Database error during stage counting: {e}", file=sys.stderr)
        return {}


def validate_podcast(podcast_identifier: str) -> tuple[bool, Optional[Podcast]]:
    """
    Find a podcast in the database by name or slug (case-insensitive).

    Parameters:
        podcast_identifier (str): Podcast name or slug to validate.

    Returns:
        tuple[bool, Optional[Podcast]]: `(True, Podcast)` when found; `(False, None)` otherwise.

    Notes:
        If no podcasts exist in the database or the identifier is not found, an error message is printed to stderr.
    """
    podcast = get_podcast_by_name_or_slug(podcast_identifier)

    if podcast:
        return True, podcast

    # Not found - show available podcasts
    logger = logging.getLogger("pipeline")
    available = ", ".join(p.slug for p in get_all_podcasts())
    logger.error(f"Podcast '{podcast_identifier}' not found. Available: {available}")

    return False, None


def validate_mutually_exclusive_args(args: argparse.Namespace) -> Optional[str]:
    """
    Validate that mutually exclusive argument combinations are not used.
    Sets default behavior of --limit 5 if no mode is specified.

    Args:
        args: Parsed command-line arguments

    Returns:
        Error message if validation fails, None otherwise
    """
    mode_flags = [args.full, args.episode_id is not None, args.limit is not None]
    active_modes = sum(mode_flags)

    if active_modes == 0:
        # Set default behavior: --limit 5
        args.limit = 5
        return None

    if active_modes > 1:
        return "Cannot combine --full, --episode-id, and --limit (choose one)"

    return None


def print_dry_run_summary(args: argparse.Namespace, podcast: Podcast, logger) -> None:
    """
    Print a human-readable dry-run summary of the pipeline configuration and current database counts.

    The summary displays the selected processing mode (full, specific episode IDs, or limited), podcast filter, chosen pipeline stages, runtime options (force, verbose, storage backend), and per-stage episode counts retrieved from the database. This function only prints information and does not perform any processing.

    Args:
        args (argparse.Namespace): Parsed command-line arguments.
        podcast (Podcast): The podcast being processed.
        logger: Logger instance for recording the dry-run action.
    """
    print("=" * 80)
    print("DRY RUN - No processing will occur")
    print("=" * 80)
    print()

    # Determine mode
    if args.full:
        mode = "FULL SYNC"
        print(f"Mode: {mode}")
        print("  → Process all episodes in database")
    elif args.episode_id:
        mode = "SPECIFIC EPISODES"
        print(f"Mode: {mode}")
        print(f"  → Episode IDs: {', '.join(map(str, args.episode_id))}")
    elif args.limit:
        mode = "LIMITED"
        print(f"Mode: {mode}")
        print(f"  → Process up to {args.limit} episodes needing work")

    print()

    # Podcast filter
    print(f"Podcast: {podcast.name} (slug: {podcast.slug}, id: {podcast.id})")
    print(f"Feed URL: {podcast.feed_url}")
    print()

    # Stage configuration
    if args.stages:
        print(f"Stages: {', '.join(args.stages)}")
        print("  → Only run specified stages")
    else:
        print("Stages: ALL")
        print("  → Run complete pipeline (sync → embed)")

    print()

    # Options
    print("Options:")
    print(f"  Force reprocessing: {args.force}")
    print(f"  Verbose logging: {args.verbose}")
    storage_type = "Local Filesystem" if args.no_cloud else "Cloud Storage"
    print(f"  Storage backend: {storage_type}")
    if not args.no_cloud:
        print(f"  Upload audio to cloud: {not args.no_cloud_audio}")

    print()

    # Database stats
    print(f"Current Database Status (for {podcast.name}):")
    stage_counts = count_episodes_by_stage(podcast_id=podcast.id)
    if stage_counts:
        # A failed episode is also counted under its stage.
        total = sum(
            count for key, count in stage_counts.items() if key != FAILED_COUNT_KEY
        )
        print(f"  Total episodes: {total}")
        for stage, count in stage_counts.items():
            print(f"    {stage}: {count}")
    else:
        print("  Unable to retrieve database statistics")

    print()
    print("=" * 80)
    print("End of dry run - no changes made")
    print("=" * 80)


def parse_arguments() -> argparse.Namespace:
    """
    Parse command-line arguments for the podcast processing pipeline.

    Configures processing mode (--full, --episode-id, --limit), stage selection (--stages),
    podcast selection (--podcast), storage options (--no-cloud),
    and miscellaneous flags (--force, --dry-run, --verbose).

    Returns:
        argparse.Namespace: Parsed arguments with attributes:
            full, episode_id, limit, stages, podcast, force, dry_run,
            verbose, no_cloud
    """
    parser = argparse.ArgumentParser(
        description="Podcast Processing Pipeline - Orchestrates RSS sync, audio download, transcription, chunking, and embedding",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Required Parameter:
  --podcast         Podcast name or slug to process (case-insensitive)

Processing Modes (choose one, default: --limit 5):
  --full            Process all episodes from podcast
  --episode-id      Process specific episode(s) by ID
  --limit           Process up to N episodes needing work
  (default)         Process up to 5 episodes needing work (if no mode specified)

Stage Control:
  --stages          Run only specific stages (comma-separated)

Available Stages:
  sync                     Episode metadata in database
  download                 Audio file downloaded
  format_transcript       Speaker-identified transcript ready
  embed                   Chunks embedded in Qdrant

Storage Options:
  --no-cloud               Save files to local filesystem only (cloud is default)
  --no-cloud-audio         Keep audio local, upload transcripts only

Examples:
  # Using podcast slug
  uv run -m src.pipeline --podcast rdv-tech --full
  uv run -m src.pipeline --podcast rdv-tech --limit 5
  uv run -m src.pipeline --podcast rdv-tech --episode-id 672 680

  # Using full podcast name
  uv run -m src.pipeline --podcast "Le rendez-vous Tech" --limit 5

  # With specific stages
  uv run -m src.pipeline --podcast rdv-tech --stages embed --limit 10

  # Force reprocessing
  uv run -m src.pipeline --podcast rdv-tech --episode-id 672 --force

  # Dry run
  uv run -m src.pipeline --podcast rdv-tech --dry-run --verbose

Notes:
  - --podcast is REQUIRED (accepts name or slug, case-insensitive)
  - Episode IDs are per-podcast
  - Multiple podcasts can coexist in the same database
  - Pipeline automatically skips completed stages (unless --force)
  - Logs written to logs/pipeline.log
  - Default behavior (no mode): processes up to 5 episodes needing work
        """,
    )

    # Processing mode (mutually exclusive)
    mode_group = parser.add_argument_group(
        "processing mode (choose one, default: --limit 5)"
    )
    mode_group.add_argument(
        "--full",
        action="store_true",
        help="Process all episodes in database end-to-end",
    )
    mode_group.add_argument(
        "--episode-id",
        type=int,
        nargs="+",
        metavar="ID",
        help="Process specific episode(s) by database ID (can specify multiple: --episode-id 672 680 685)",
    )
    mode_group.add_argument(
        "--limit",
        type=int,
        metavar="N",
        help="Process up to N episodes that need work (incremental mode)",
    )

    # Stage control
    stage_group = parser.add_argument_group("stage control")
    stage_group.add_argument(
        "--stages",
        type=str,
        metavar="STAGE,...",
        help="Run only specific stages (comma-separated, e.g., 'format_transcript,embed')",
    )

    # Options
    options_group = parser.add_argument_group("options")
    options_group.add_argument(
        "--podcast",
        type=str,
        required=True,
        metavar="NAME",
        help="Podcast name or slug to process (case-insensitive, required)",
    )
    options_group.add_argument(
        "--force",
        action="store_true",
        help="Force reprocessing of already completed stages",
    )
    options_group.add_argument(
        "--dry-run",
        action="store_true",
        help="Show what would be processed without executing",
    )
    options_group.add_argument(
        "-v",
        "--verbose",
        action="store_true",
        help="Enable verbose logging output",
    )

    # Storage options
    storage_group = parser.add_argument_group("storage options")
    storage_group.add_argument(
        "--no-cloud",
        action="store_true",
        help="Save files to local filesystem only (cloud storage is default)",
    )
    storage_group.add_argument(
        "--no-cloud-audio",
        action="store_true",
        help="Keep audio files local; still upload transcripts",
    )

    return parser.parse_args()


def resolve_run(args: argparse.Namespace, logger: logging.Logger) -> Podcast:
    """Validate the arguments and find the podcast; exit 1 on any error.

    Args:
        args: Parsed command-line arguments; `stages` becomes a list of names.
        logger: The pipeline logger.

    Returns:
        The podcast to process.
    """
    validation_error = validate_mutually_exclusive_args(args)
    if validation_error:
        print(f"✗ Error: {validation_error}", file=sys.stderr)
        print("Run with --help for usage information", file=sys.stderr)
        sys.exit(1)

    is_valid, podcast = validate_podcast(args.podcast)
    if not is_valid:
        sys.exit(1)
    logger.info(f"Using podcast: {podcast.name} (id={podcast.id})")

    if args.stages:
        stage_names = [s.strip() for s in args.stages.split(",")]
        _, invalid_names = validate_stages(stage_names)
        if invalid_names:
            print(
                f"✗ Error: Invalid stage names: {', '.join(invalid_names)}",
                file=sys.stderr,
            )
            print(
                "Valid stages: sync, download, format_transcript, embed",
                file=sys.stderr,
            )
            sys.exit(1)
        args.stages = stage_names  # Store validated stage names

    retry_error = check_retry_budget()
    if retry_error:
        logger.error(f"Invalid retry configuration: {retry_error}")
        print(f"✗ Error: {retry_error}", file=sys.stderr)
        sys.exit(1)
    return podcast


def log_run_start(args: argparse.Namespace, logger: logging.Logger) -> None:
    """Log the mode, stages and options of a real run.

    Args:
        args: Parsed command-line arguments.
        logger: The pipeline logger.
    """
    logger.info("=" * 80)
    logger.info("Pipeline execution started")
    if args.full:
        logger.info("Mode: Full sync (all episodes)")
    elif args.episode_id:
        logger.info(f"Mode: Specific episodes - IDs: {args.episode_id}")
    elif args.limit:
        logger.info(f"Mode: Limited processing - up to {args.limit} episodes")

    if args.stages:
        logger.info(f"Stages: {', '.join(args.stages)}")
    else:
        logger.info("Stages: All (complete pipeline)")

    storage_type = "local" if args.no_cloud else "cloud"
    logger.info(f"Storage: {storage_type}")
    logger.info(f"Options: force={args.force}")
    logger.info("=" * 80)


async def execute_pipeline(
    args: argparse.Namespace, podcast: Podcast, logger: logging.Logger
) -> int:
    """Run the pipeline and report how it ended.

    Args:
        args: Parsed and validated command-line arguments.
        podcast: The podcast to process.
        logger: The pipeline logger.

    Returns:
        The exit code: 0 for a clean run, `EXIT_EPISODE_FAILURES` when some
        episodes failed, 1 when the run itself raised.
    """
    # --episode-id wins over --limit; with --full both stay None.
    episodes_id = args.episode_id or None
    limit = None if episodes_id else (args.limit or None)
    try:
        failures = await run_pipeline(
            episodes_id=episodes_id,
            limit=limit,
            stages=args.stages,
            dry_run=args.dry_run,
            verbose=args.verbose,
            use_cloud_storage=not args.no_cloud,
            upload_audio_to_cloud=not args.no_cloud_audio,
            podcast_id=podcast.id,
            podcast_name=podcast.name,
            feed_url=podcast.feed_url,
            force=args.force,
        )
    except Exception as e:
        logger.error(f"Pipeline execution failed: {e}")
        print(f"\n✗ PIPELINE FAILED: {e}", file=sys.stderr)
        return 1

    if failures:
        logger.warning(f"Pipeline finished with {len(failures)} failed episode(s)")
        print("\n" + "=" * 80, file=sys.stderr)
        print(
            f"✗ PIPELINE FINISHED: {len(failures)} episode(s) failed "
            "(recorded on the episodes; see scripts/reprocess_failed.py)",
            file=sys.stderr,
        )
        print("=" * 80, file=sys.stderr)
        return EXIT_EPISODE_FAILURES

    logger.info("Pipeline execution completed successfully")
    print("\n" + "=" * 80)
    print("✓ PIPELINE COMPLETED SUCCESSFULLY")
    print("=" * 80)
    return 0


async def main() -> None:
    """Main entry point for the pipeline CLI; exits non-zero on any failure."""
    args = parse_arguments()
    logger = setup_logging(
        logger_name="pipeline",
        log_file="logs/pipeline.log",
        verbose=args.verbose,
    )
    podcast = resolve_run(args, logger)

    if args.dry_run:
        logger.info("Running in dry-run mode (no changes will be made)")
        print_dry_run_summary(args, podcast, logger)
        sys.exit(0)

    log_run_start(args, logger)
    exit_code = await execute_pipeline(args, podcast, logger)
    if exit_code:
        sys.exit(exit_code)


if __name__ == "__main__":
    asyncio.run(main())
