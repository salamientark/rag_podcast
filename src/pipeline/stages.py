"""
Pipeline stage wrapper functions.

Each function wraps existing module logic and provides:
- Standardized error handling
- Database updates
- Progress tracking
- Logging
"""

import logging
import os
import re

from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Tuple

from dotenv import load_dotenv

from src.logger import log_function
from src.db import (
    ProcessingStage,
    record_episode_error,
    get_qdrant_client,
    create_collection,
    update_episode_in_db,
)
from src.ingestion.sync_episodes import (
    fetch_feed,
    update_podcast_from_feed,
    sync_to_database,
    filter_episodes,
)
from src.ingestion.audio_scrap import (
    get_existing_files,
    generate_filename,
    download_episode,
)
from src.transcription.gemini_transcript import transcribe_with_gemini
from src.embedder.embed import process_episode_embedding
from src.storage.transcript_paths import resolve_local_transcript
from src.storage import get_cloud_storage, LocalStorage


AUDIO_DIR = "data/audio"
TRANSCRIPT_DIR = "data/transcripts"
EMBEDDING_DIR = "data/embeddings"
# What each cache tier of `process_episode_embedding` did, for the log.
EMBEDDING_ACTION_MESSAGES = {
    "retrieved_from_qdrant": "Retrieved from Qdrant, saved to local cache",
    "loaded_from_file": "Loaded from local file, uploaded to Qdrant",
    "embedded_fresh": "Embedded fresh, saved to both locations",
}


@log_function(logger_name="pipeline", log_execution_time=True)
def run_sync_stage(podcast_id: int, feed_url: str) -> None:
    """
    Sync podcast RSS feed into the SQL database.

    Parameters:
        podcast_id (int): The podcast ID to associate episodes with.
        feed_url (str): RSS feed URL to fetch episodes from.

    Raises:
        ValueError: If no episodes are fetched from the feed.
    """
    logger = logging.getLogger("pipeline")
    episodes = []
    try:
        logger.info(f"Starting sync stage with feed URL: {feed_url}")

        logger.info("Fetching podcast episodes from RSS feed...")
        channel, episodes = fetch_feed(feed_url=feed_url)
        if not episodes:
            logger.error("No episodes fetched during sync stage.")
            raise ValueError("No episodes fetched during sync stage.")
        update_podcast_from_feed(podcast_id, channel)

        episodes = filter_episodes(episodes, full_sync=True)
        logger.info(f"Fetched {len(episodes)} episodes. Syncing to database...")

        stats = sync_to_database(episodes, podcast_id=podcast_id)
        logger.info(
            f"Sync stage completed: {stats['processed']} processed, {stats['added']} added, "
            f"{stats['updated']} updated, {stats['skipped']} skipped, {stats['errors']} errors"
        )

    except Exception as e:
        logger.error(f"Sync stage failed: {e}")
        raise e


def _record_failure(uuid: str, stage: ProcessingStage, message: str) -> None:
    """Record an episode's failure without ever raising.

    A failure to record (database down) must neither hide the original error
    nor stop the stage for the episodes that remain, so it is only logged.

    Args:
        uuid: UUID of the episode that failed.
        stage: The stage the episode was trying to reach.
        message: The original error.
    """
    try:
        record_episode_error(uuid, stage, message)
    except Exception:
        logging.getLogger("pipeline").exception(
            f"Could not record the failure of episode {uuid} at stage "
            f"{stage.value}; original error: {message}"
        )


def _failure_entry(
    episode: Dict[str, Any], finish_reason: str, notes: str
) -> Dict[str, Any]:
    """Describe a failed episode for the list a stage returns.

    Args:
        episode: The episode that failed.
        finish_reason: Short reason, such as `download_failed`.
        notes: The error message.

    Returns:
        The failure entry.
    """
    return {
        "episode_name": episode["title"],
        "podcast_name": episode["podcast"],
        "episode_id": episode["episode_id"],
        "finish_reason": finish_reason,
        "notes": notes,
    }


def _upload_audio(episode: Dict[str, Any], local_path: str, podcast: str) -> None:
    """Upload one audio file to the bucket unless it is there, then store its URL.

    Args:
        episode: The episode; needs `uuid` and `episode_id`.
        local_path: Path of the local audio file.
        podcast: Podcast name, the bucket folder.
    """
    logger = logging.getLogger("pipeline")
    storage = get_cloud_storage()
    workspace = f"{podcast}/audio/"
    filename = os.path.basename(local_path)
    if storage.file_exist(workspace, filename):
        logger.info(
            f"Episode {episode['episode_id']} already exists in cloud storage, skipping upload."
        )
    else:
        storage.client.upload_file(
            local_path, storage.bucket_name, f"{workspace}{filename}"
        )
        logger.info(f"Uploaded episode {episode['episode_id']} to cloud storage.")
    update_episode_in_db(
        uuid=episode["uuid"],
        episode_id=episode["episode_id"],
        audio_file_path=storage._get_absolute_filename(workspace, filename),
        processing_stage=ProcessingStage.AUDIO_DOWNLOADED,
    )


def _download_missing_episode(
    episode: Dict[str, Any], podcast: str, cloud_save: bool
) -> Dict[str, Any] | None:
    """Download one episode's audio, store its path and optionally upload it.

    Args:
        episode: The episode to download.
        podcast: Podcast name.
        cloud_save: If True, also upload the audio to the bucket.

    Returns:
        A copy of the episode with `audio_file_path` set, or None when the
        download failed (the failure is then recorded).
    """
    success, filepath = download_episode(
        episode["episode_id"],
        episode["title"],
        episode["audio_url"],
        f"data/{podcast}/audio/",
    )
    if not success:
        logging.getLogger("pipeline").warning(
            f"Failed to download episode {episode['episode_id']}: {episode['title']}"
        )
        _record_failure(
            episode["uuid"],
            ProcessingStage.AUDIO_DOWNLOADED,
            "Download returned failure",
        )
        return None

    update_episode_in_db(
        uuid=episode["uuid"],
        episode_id=episode["episode_id"],
        audio_file_path=filepath,
        processing_stage=ProcessingStage.AUDIO_DOWNLOADED,
    )
    episode_data = episode.copy()
    episode_data["audio_file_path"] = filepath
    if cloud_save:
        _upload_audio(episode, filepath, podcast)
    return episode_data


@log_function(logger_name="pipeline", log_execution_time=True)
def run_download_stage(
    episodes: list[Dict[str, Any]],
    cloud_save: bool = False,
) -> Tuple[list[Dict[str, Any]], list[Dict[str, Any]]]:
    """
    Download audio files for the provided episodes, optionally upload them to cloud storage, and update episode records.

    Processes the given list of episode dictionaries, reusing existing local audio files when present, downloading missing files, and updating the database processing stage and audio file path for each processed episode. If cloud_save is True, uploads audio files to cloud storage (skipping files that already exist there) and updates the database with the cloud absolute path.

    Parameters:
        episodes (list[Dict[str, Any]]): Episodes to process; each dict must include keys uuid, podcast, episode_id, title, and audio_url.
        cloud_save (bool): If True, upload audio files to cloud storage and store cloud paths in the database.

    Returns:
        Tuple[list[Dict[str, Any]], list[Dict[str, Any]]]: A tuple containing:
            - list[Dict[str, Any]]: List of successfully processed episode dictionaries with keys `uuid`, `podcast`, `episode_id`, `title`, and `audio_file_path` (local or cloud path as stored in the DB).
            - list[Dict[str, Any]]: List of failed episode dictionaries with error details.
    """
    logger = logging.getLogger("pipeline")
    failed_episodes = []
    try:
        logger.info("Starting download stage...")

        # Get workspace directory
        if not episodes:
            return [], []

        podcast = episodes[0]["podcast"]
        workspace = f"{podcast}/audio/"
        if not cloud_save:
            workspace = f"data/{workspace}"

        # Get existing audio file
        existing_files = get_existing_files(workspace)

        # Find missing episodes and add path of existing episodes to list
        missing_episodes = []
        episodes_list = []
        for episode in episodes:
            episode_data = episode.copy()
            filename = generate_filename(episode["episode_id"], episode["title"])
            if filename not in existing_files:
                missing_episodes.append(episode)
            else:
                episode_data["audio_file_path"] = os.path.join(workspace, filename)
                episodes_list.append(episode_data)

        if not missing_episodes:
            logger.info("No missing episodes to download.")
            if cloud_save:
                for episode in episodes_list:
                    _upload_audio(episode, episode["audio_file_path"], podcast)
            return episodes_list, failed_episodes
        logger.info(f"Found {len(missing_episodes)} missing episodes to download.")

        for episode in missing_episodes:
            downloaded = _download_missing_episode(episode, podcast, cloud_save)
            if downloaded is not None:
                episodes_list.append(downloaded)
            else:
                failed_episodes.append(
                    _failure_entry(
                        episode, "download_failed", "Download returned failure"
                    )
                )

        logger.info("Download stage completed successfully.")
        return episodes_list, failed_episodes

    except Exception as e:
        logger.error(f"Download stage failed: {e}")
        raise e


def _local_audio_path(episode: Dict[str, Any], podcast: str) -> Path:
    """Find the episode's audio on disk, also under its cloud-style name.

    Args:
        episode: The episode; needs `audio_file_path`.
        podcast: Podcast name.

    Returns:
        Path of the local audio file.

    Raises:
        FileNotFoundError: If no local copy exists.
    """
    audio_path = Path(episode["audio_file_path"])
    if audio_path.exists():
        return audio_path
    local_audio_path = Path(f"data/{podcast}/audio/") / audio_path.name
    if local_audio_path.exists():
        return local_audio_path
    raise FileNotFoundError(f"Audio file not found: {episode['audio_file_path']}")


def _save_transcript_to_cloud(
    local_path: Path, podcast: str, episode_id: int, force: bool
) -> str:
    """Upload a local transcript to the bucket unless it is there already.

    Args:
        local_path: Path of the local transcript.
        podcast: Podcast name, the bucket folder.
        episode_id: Episode number.
        force: If True, upload even when the bucket has it.

    Returns:
        The bucket URL of the transcript.
    """
    storage = get_cloud_storage()
    cloud_workspace = f"{podcast}/transcripts/episode_{episode_id:03d}/"
    filename = local_path.name
    if storage.file_exist(cloud_workspace, filename) and not force:
        logging.getLogger("pipeline").info(
            f"Transcript already exists in cloud for episode {episode_id:03d}."
        )
        return storage._get_absolute_filename(cloud_workspace, filename)
    text = local_path.read_text(encoding="utf-8")
    return storage.save_file(cloud_workspace, filename, text)


def _transcribe_episode(
    episode: Dict[str, Any],
    podcast: str,
    local_storage: LocalStorage,
    cloud_storage: bool,
    force: bool,
) -> None:
    """Transcribe one episode, store the transcript and write its stage.

    The model and time of a fresh transcript are stored as soon as the local
    file exists, without a stage: a later run reuses that file and could not
    tell them any more if the upload or the stage write failed.

    Args:
        episode: The episode; gets `formatted_transcript_path` set.
        podcast: Podcast name.
        local_storage: Where the local transcript is written.
        cloud_storage: If True, also upload the transcript to the bucket.
        force: If True, transcribe even when a local transcript exists.

    Raises:
        Exception: Whatever failed; the episode is then not a success.
    """
    logger = logging.getLogger("pipeline")
    episode_id = episode["episode_id"]
    audio_path = _local_audio_path(episode, podcast)
    local_workspace = f"data/{podcast}/transcripts/episode_{episode_id:03d}/"
    Path(local_workspace).mkdir(parents=True, exist_ok=True)
    filename = f"formatted_episode_{episode_id:03d}.txt"
    local_path = Path(local_workspace) / filename

    if local_path.exists() and not force:
        logger.info(
            f"Transcript already exists for episode {episode_id:03d}, skipping transcription."
        )
        episode["formatted_transcript_path"] = str(local_path.resolve())
    else:
        logger.info(
            f"Transcribing episode {episode_id:03d} with Gemini from {audio_path.name}..."
        )
        result = transcribe_with_gemini(audio_path, episode.get("description", ""))
        saved_path = local_storage.save_file(
            local_workspace, filename, result["formatted_text"]
        )
        episode["formatted_transcript_path"] = str(saved_path)
        # No stage: a recorded failure stays until the stage write below.
        update_episode_in_db(
            uuid=episode["uuid"],
            transcription_model=result["_metadata"]["model"],
            transcribed_at=datetime.now(timezone.utc),
        )

    stored_path = episode["formatted_transcript_path"]
    if cloud_storage:
        stored_path = _save_transcript_to_cloud(local_path, podcast, episode_id, force)

    update_episode_in_db(
        uuid=episode["uuid"],
        formatted_transcript_path=str(stored_path),
        processing_stage=ProcessingStage.FORMATTED_TRANSCRIPT,
    )


@log_function(logger_name="pipeline", log_execution_time=True)
def run_transcription_stage(
    episodes: list[Dict[str, Any]],
    cloud_storage: bool = False,
    force: bool = False,
) -> Tuple[list[Dict[str, Any]], list[Dict[str, Any]]]:
    """
    Transcribe audio files using Gemini and save formatted transcripts.

    Uses Gemini to transcribe audio with speaker identification in a single call.
    Episode description is passed to Gemini for speaker name context. An
    episode counts as a success only once its stage is written.

    Parameters:
        episodes (list[Dict[str, Any]]): List of episode dictionaries. Each must include:
            `uuid`, `podcast`, `episode_id`, `audio_file_path`, `description`.
        cloud_storage (bool): If True, upload transcripts to cloud storage.
        force (bool): If True, re-transcribe even if transcript exists.

    Returns:
        Tuple[list[Dict[str, Any]], list[Dict[str, Any]]]: A tuple containing:
            - list[Dict[str, Any]]: List of successfully processed episode dictionaries with `formatted_transcript_path` added.
            - list[Dict[str, Any]]: List of failed episode dictionaries with error details.
    """
    logger = logging.getLogger("pipeline")
    failed_episodes = []
    try:
        logger.info("Starting Gemini transcription stage...")
        updated_episodes = []
        if not episodes:
            return [], []

        local_storage = LocalStorage()
        podcast = episodes[0]["podcast"]

        for episode in episodes:
            episode_id = episode["episode_id"]
            try:
                _transcribe_episode(
                    episode, podcast, local_storage, cloud_storage, force
                )
            except Exception as e:
                logger.error(f"Episode {episode_id:03d} transcription failed: {e}")
                _record_failure(
                    episode["uuid"], ProcessingStage.FORMATTED_TRANSCRIPT, str(e)
                )
                logger.warning(f"✗ Episode {episode_id:03d} failed: {e}")
                match = re.search(r"finish_reason=(?:FinishReason\.)?([\w]+)", str(e))
                finish_reason = match.group(1) if match else "transcript failed"
                failed_episodes.append(_failure_entry(episode, finish_reason, str(e)))
                continue
            updated_episodes.append(episode)
            logger.info(f"Episode {episode_id:03d} transcription completed.")

        logger.info(
            f"Gemini transcription stage completed. "
            f"{len(updated_episodes)}/{len(episodes)} episodes succeeded."
        )
        return updated_episodes, failed_episodes

    except Exception as e:
        logger.error(f"Failed to complete transcription stage: {e}")
        raise


@log_function(logger_name="pipeline", log_execution_time=True)
def run_embedding_stage(
    episodes: list[Dict[str, Any]],
) -> Tuple[list[Dict[str, Any]], list[Dict[str, Any]]]:
    """
    Generate embeddings for each episode's formatted transcript using a three-tier cache (Qdrant → local file → fresh embedding) and attach resulting embedding paths to episode dictionaries.

    Parameters:
        episodes (list[dict]): List of episode dictionaries. Each dictionary must include keys: `uuid`, `podcast`, `episode_id`, `title`, and `formatted_transcript_path`. The function will add or update the `embedding_path` key on successful processing.

    Returns:
        Tuple[list[Dict[str, Any]], list[Dict[str, Any]]]: A tuple containing:
            - list[dict]: The subset of input episode dictionaries that were successfully processed, each augmented with an `embedding_path` pointing to the local embedding file.
            - list[Dict[str, Any]]: List of failed episode dictionaries with error details.
    """
    logger = logging.getLogger("pipeline")
    failed_episodes = []
    try:
        load_dotenv()
        logger.info("Starting embedding stage...")

        if not episodes:
            logger.info("No episodes to embed, skipping stage.")
            return [], []

        # Create collection if not exist
        collection_name = os.getenv("QDRANT_COLLECTION_NAME")
        if collection_name is None:
            raise ValueError("QDRANT_COLLECTION_NAME not set in environment variables.")

        with get_qdrant_client() as qdrant_client:
            create_collection(
                qdrant_client,
                collection_name,
            )

        # Create output directory if not exists
        workspace = f"data/{episodes[0]['podcast']}/embeddings/"
        output_dir = Path(workspace)
        output_dir.mkdir(parents=True, exist_ok=True)

        updated_episodes = []
        # Process each transcript with 3-tier caching
        for episode in episodes:
            episode_id = episode["episode_id"]
            if not episode.get("formatted_transcript_path"):
                # Not transcribed yet: leave its stage untouched.
                logger.warning(
                    f"Episode {episode_id:03d} has no transcript yet, skipping embedding."
                )
                continue
            try:
                transcript_file = resolve_local_transcript(episode)
                logger.info(
                    f"Processing embedding for episode ID {episode_id:03d} from file {transcript_file}..."
                )

                # Use new 3-tier caching function
                result = process_episode_embedding(
                    input_file=transcript_file,
                    episode_uuid=episode["uuid"],
                    collection_name=collection_name,
                    dimensions=1024,
                )

                if result["success"]:
                    action = result["action"]
                    episode["embedding_path"] = result["embedding_path"]
                    updated_episodes.append(episode)

                    if action in EMBEDDING_ACTION_MESSAGES:
                        logger.info(
                            f"Episode {episode_id:03d}: {EMBEDDING_ACTION_MESSAGES[action]}"
                        )
                else:
                    raise RuntimeError(result.get("error", "Unknown embedding error"))

            except Exception as e:
                logger.error(f"Episode {episode_id:03d} embedding failed: {e}")
                _record_failure(episode["uuid"], ProcessingStage.EMBEDDED, str(e))
                logger.warning(f"✗ Episode {episode_id:03d} embedding failed: {e}")
                failed_episodes.append(
                    _failure_entry(episode, "embedding_failed", str(e))
                )
                continue

        logger.info(
            f"Embedding stage completed. {len(updated_episodes)}/{len(episodes)} episodes succeeded."
        )
        return updated_episodes, failed_episodes

    except Exception as e:
        logger.error(f"Failed to complete embedding pipeline: {e}")
        raise e
