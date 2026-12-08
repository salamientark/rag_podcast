"""SQLAlchemy models of the backend Postgres: `podcasts` and `episodes`.

The schema these models describe is created by the baseline migration in
`alembic/versions/`; `tests/test_schema_baseline.py` runs Alembic's own diff
(types, nullability, server defaults) and fails when the two disagree.
"""

from datetime import datetime, timezone
from enum import Enum as PyEnum
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    Column,
    DateTime,
    Enum,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.engine import Dialect
from sqlalchemy.ext.hybrid import hybrid_property
from sqlalchemy.orm import declarative_base, relationship
from sqlalchemy.sql import func
from sqlalchemy.types import TypeDecorator

Base = declarative_base()

# Longest text kept from a failure: enough for a provider error, small enough
# that a stack of failed episodes stays readable in a query result.
ERROR_MESSAGE_MAX_LENGTH = 2000


class UTCDateTime(TypeDecorator):
    """A `timestamptz` column that only ever holds and returns UTC datetimes.

    A naive datetime is refused on the way in: guessing its zone is how an
    hour of error gets stored without anyone noticing. On the way out the
    value is always timezone-aware, also on SQLite (used by the unit tests),
    which drops the zone.
    """

    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(
        self, value: datetime | None, dialect: Dialect
    ) -> datetime | None:
        """Convert an aware datetime to UTC before it is sent to the database.

        Raises:
            ValueError: If `value` has no time zone.
        """
        if value is None:
            return None
        if value.tzinfo is None:
            raise ValueError(f"Naive datetime refused, give it a time zone: {value!r}")
        return value.astimezone(timezone.utc)

    def process_result_value(
        self, value: datetime | None, dialect: Dialect
    ) -> datetime | None:
        """Return the stored instant as an aware UTC datetime."""
        if value is None:
            return None
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)


class ProcessingStage(str, PyEnum):
    """The last pipeline stage an episode completed, in pipeline order.

    A failure does not change the stage: it is recorded in the episode's
    `error_stage`, `error_message` and `error_at`, so the progress made before
    the failure is kept.
    """

    SYNCED = "synced"  # Episode in DB, no processing yet
    AUDIO_DOWNLOADED = "audio_downloaded"  # Audio file downloaded
    FORMATTED_TRANSCRIPT = "formatted_transcript"  # Transcript with speakers written
    EMBEDDED = "embedded"  # Chunks stored in the search index


def _stage_values(enum_class: type[PyEnum]) -> list[str]:
    """Store the lowercase values (`"embedded"`), the ones the API returns."""
    return [member.value for member in enum_class]


def _stage_column_type(constraint_name: str) -> Enum:
    """Build the column type of a stage: text with a CHECK, not a Postgres enum.

    A CHECK can drop a value in a later migration; a native enum cannot.
    """
    return Enum(
        ProcessingStage,
        name=constraint_name,
        native_enum=False,
        create_constraint=True,
        values_callable=_stage_values,
        length=32,
    )


class TimestampMixin:
    """Adds `created_at` and `updated_at`, both set by the database clock."""

    created_at = Column(UTCDateTime, nullable=False, server_default=func.now())
    updated_at = Column(
        UTCDateTime, nullable=False, server_default=func.now(), onupdate=func.now()
    )


class Podcast(Base, TimestampMixin):
    """A podcast and the RSS feed its episodes are synced from.

    `description`, `image_url` and `language` come from the feed's channel
    and are refreshed by every sync.
    """

    __tablename__ = "podcasts"

    id = Column(Integer, primary_key=True, autoincrement=True)
    name = Column(String, nullable=False, unique=True)
    slug = Column(String, nullable=False, unique=True)
    feed_url = Column(String, nullable=False)
    description = Column(Text, nullable=True)
    image_url = Column(String, nullable=True)
    language = Column(String, nullable=True)

    episodes = relationship("Episode", back_populates="podcast_rel")

    def __repr__(self) -> str:
        return f"<Podcast(id={self.id}, name='{self.name}', slug='{self.slug}')>"

    def to_dict(self) -> dict[str, Any]:
        """Convert the podcast to a JSON-ready dictionary."""
        return {
            "id": self.id,
            "name": self.name,
            "slug": self.slug,
            "feed_url": self.feed_url,
            "description": self.description,
            "image_url": self.image_url,
            "language": self.language,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }


class Episode(Base, TimestampMixin):
    """One episode of a podcast: what the feed says, and how far it is processed.

    Column groups:
        Identity: `uuid` (UUID7, never reused), `podcast_id`, `episode_id`
            (the number inside the podcast, 1 = oldest), `guid` (the RSS
            item's id, how the sync recognises an episode).
        From the feed: `title`, `description`, `published_date`, `audio_url`,
            `link`, `image_url`, `audio_duration_seconds`.
        Pipeline: `processing_stage` is the last stage that succeeded. The
            three `error_*` columns are set together when a stage fails and
            cleared together when a stage next succeeds.
        Files: `audio_file_path`, `formatted_transcript_path`.
        Transcription: `transcription_model`, `transcribed_at`, set when the
            stored transcript was produced.
    """

    __tablename__ = "episodes"
    __table_args__ = (
        # An episode number belongs to one episode of a podcast, for good:
        # file paths and search documents are built from it.
        UniqueConstraint(
            "podcast_id", "episode_id", name="uq_episodes_podcast_episode_id"
        ),
        UniqueConstraint("podcast_id", "guid", name="uq_episodes_podcast_guid"),
        CheckConstraint("episode_id >= 1", name="ck_episodes_episode_id_positive"),
        CheckConstraint(
            "audio_duration_seconds >= 0", name="ck_episodes_duration_not_negative"
        ),
        CheckConstraint(
            "(error_stage IS NULL) = (error_at IS NULL)",
            name="ck_episodes_error_fields_together",
        ),
    )

    # Identity
    uuid = Column(Uuid(as_uuid=False), primary_key=True)
    podcast_id = Column(
        Integer,
        ForeignKey("podcasts.id", name="fk_episodes_podcast_id"),
        nullable=False,
    )
    episode_id = Column(Integer, nullable=False)
    guid = Column(String, nullable=False)

    podcast_rel = relationship("Podcast", back_populates="episodes")

    @hybrid_property
    def podcast(self) -> str | None:
        """Return the podcast name."""
        return self.podcast_rel.name if self.podcast_rel else None

    # From the feed
    title = Column(String, nullable=False)
    description = Column(Text, nullable=True)
    published_date = Column(UTCDateTime, nullable=False)
    audio_url = Column(String, nullable=False)
    link = Column(String, nullable=True)
    image_url = Column(String, nullable=True)
    audio_duration_seconds = Column(Integer, nullable=True)

    # Pipeline
    processing_stage = Column(
        _stage_column_type("ck_episodes_processing_stage"),
        nullable=False,
        default=ProcessingStage.SYNCED,
    )
    error_stage = Column(_stage_column_type("ck_episodes_error_stage"), nullable=True)
    error_message = Column(Text, nullable=True)
    error_at = Column(UTCDateTime, nullable=True)

    # Files
    audio_file_path = Column(String, nullable=True)
    formatted_transcript_path = Column(String, nullable=True)

    # Transcription
    transcription_model = Column(String, nullable=True)
    transcribed_at = Column(UTCDateTime, nullable=True)

    def __repr__(self) -> str:
        return (
            f"<Episode(uuid={self.uuid}, episode_id={self.episode_id}, "
            f"title='{self.title}', stage={self.processing_stage.value})>"
        )

    def to_dict(self) -> dict[str, Any]:
        """Convert the episode to a JSON-ready dictionary."""

        def iso(value: datetime | None) -> str | None:
            return value.isoformat() if value else None

        return {
            "uuid": self.uuid,
            "podcast_id": self.podcast_id,
            "podcast": self.podcast,
            "episode_id": self.episode_id,
            "guid": self.guid,
            "title": self.title,
            "description": self.description,
            "published_date": iso(self.published_date),
            "audio_url": self.audio_url,
            "link": self.link,
            "image_url": self.image_url,
            "audio_duration_seconds": self.audio_duration_seconds,
            "processing_stage": self.processing_stage.value,
            "error_stage": self.error_stage.value if self.error_stage else None,
            "error_message": self.error_message,
            "error_at": iso(self.error_at),
            "audio_file_path": self.audio_file_path,
            "formatted_transcript_path": self.formatted_transcript_path,
            "transcription_model": self.transcription_model,
            "transcribed_at": iso(self.transcribed_at),
            "created_at": iso(self.created_at),
            "updated_at": iso(self.updated_at),
        }
