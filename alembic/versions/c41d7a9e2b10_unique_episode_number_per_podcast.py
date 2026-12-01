"""unique_episode_number_per_podcast

Revision ID: c41d7a9e2b10
Revises: 8144ce02b58c
Create Date: 2026-12-01 12:00:00.000000

"""

from typing import Sequence, Union

from alembic import op


# revision identifiers, used by Alembic.
revision: str = "c41d7a9e2b10"
down_revision: Union[str, Sequence[str], None] = "8144ce02b58c"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Make episode numbers and audio URLs unique inside a podcast.

    Fails if two episodes of one podcast already share a number or an audio
    URL: fix those rows first, the constraint must not hide them.
    """
    op.create_unique_constraint(
        "uq_episodes_podcast_episode_id", "episodes", ["podcast_id", "episode_id"]
    )
    op.create_unique_constraint(
        "uq_episodes_podcast_audio_url", "episodes", ["podcast_id", "audio_url"]
    )


def downgrade() -> None:
    """Drop both uniqueness constraints."""
    op.drop_constraint("uq_episodes_podcast_audio_url", "episodes", type_="unique")
    op.drop_constraint("uq_episodes_podcast_episode_id", "episodes", type_="unique")
