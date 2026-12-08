"""Baseline schema: podcasts and episodes

Replaces the six migrations that grew the first schema (90dfcd298097 to
c41d7a9e2b10). It applies to an empty database only: the old tables, the
`alembic_version` table and the `processingstage` enum type must be dropped by
hand before it runs (steps in docs/CODEMAPS/data.md, "Moving an existing
database to the baseline"). `upgrade()` refuses to run when `episodes` or
`podcasts` already exists. The sync then fills the new tables again.

Revision ID: a1f0c3d2e4b5
Revises:
Create Date: 2026-12-08 15:00:00.000000

"""

from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "a1f0c3d2e4b5"
down_revision: Union[str, Sequence[str], None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

STAGES = ("synced", "audio_downloaded", "formatted_transcript", "embedded")


def _stage_type(constraint_name: str) -> sa.Enum:
    """Text with a CHECK on the stage values, not a Postgres enum type."""
    return sa.Enum(
        *STAGES,
        name=constraint_name,
        native_enum=False,
        create_constraint=True,
        length=32,
    )


def _timestamps() -> list[sa.Column]:
    return [
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    ]


def _refuse_old_schema() -> None:
    """Fail with the remedy when a table of the old schema is still there."""
    if op.get_context().as_sql:  # offline `--sql` mode has no database to inspect
        return
    present = set(sa.inspect(op.get_bind()).get_table_names())
    old = sorted(present & {"episodes", "podcasts"})
    if old:
        raise RuntimeError(
            f"Table(s) {', '.join(old)} already exist. This baseline needs an "
            "empty database: drop episodes, podcasts, alembic_version and the "
            "processingstage type first (docs/CODEMAPS/data.md, 'Moving an "
            "existing database to the baseline'). Do not use `alembic stamp`."
        )


def upgrade() -> None:
    """Create `podcasts` and `episodes`."""
    _refuse_old_schema()
    op.create_table(
        "podcasts",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("slug", sa.String(), nullable=False),
        sa.Column("feed_url", sa.String(), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("image_url", sa.String(), nullable=True),
        sa.Column("language", sa.String(), nullable=True),
        *_timestamps(),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("name"),
        sa.UniqueConstraint("slug"),
    )
    op.create_table(
        "episodes",
        sa.Column("uuid", sa.Uuid(as_uuid=False), nullable=False),
        sa.Column("podcast_id", sa.Integer(), nullable=False),
        sa.Column("episode_id", sa.Integer(), nullable=False),
        sa.Column("guid", sa.String(), nullable=False),
        sa.Column("title", sa.String(), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("published_date", sa.DateTime(timezone=True), nullable=False),
        sa.Column("audio_url", sa.String(), nullable=False),
        sa.Column("link", sa.String(), nullable=True),
        sa.Column("image_url", sa.String(), nullable=True),
        sa.Column("audio_duration_seconds", sa.Integer(), nullable=True),
        sa.Column(
            "processing_stage",
            _stage_type("ck_episodes_processing_stage"),
            nullable=False,
        ),
        sa.Column("error_stage", _stage_type("ck_episodes_error_stage"), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("error_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("audio_file_path", sa.String(), nullable=True),
        sa.Column("formatted_transcript_path", sa.String(), nullable=True),
        sa.Column("transcription_model", sa.String(), nullable=True),
        sa.Column("transcribed_at", sa.DateTime(timezone=True), nullable=True),
        *_timestamps(),
        sa.PrimaryKeyConstraint("uuid"),
        sa.ForeignKeyConstraint(
            ["podcast_id"], ["podcasts.id"], name="fk_episodes_podcast_id"
        ),
        sa.UniqueConstraint(
            "podcast_id", "episode_id", name="uq_episodes_podcast_episode_id"
        ),
        sa.UniqueConstraint("podcast_id", "guid", name="uq_episodes_podcast_guid"),
        sa.CheckConstraint("episode_id >= 1", name="ck_episodes_episode_id_positive"),
        sa.CheckConstraint(
            "audio_duration_seconds >= 0", name="ck_episodes_duration_not_negative"
        ),
        sa.CheckConstraint(
            "(error_stage IS NULL) = (error_at IS NULL)",
            name="ck_episodes_error_fields_together",
        ),
    )


def downgrade() -> None:
    """Drop both tables."""
    op.drop_table("episodes")
    op.drop_table("podcasts")
