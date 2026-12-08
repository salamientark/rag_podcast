"""The baseline migration and the models must describe the same schema."""

from datetime import datetime, timedelta, timezone
from importlib import util
from pathlib import Path
from types import ModuleType

import pytest
from sqlalchemy import create_engine, inspect
from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError, StatementError
from sqlalchemy.orm import Session

from alembic.migration import MigrationContext
from alembic.operations import Operations
from src.db.models import Base, Episode, Podcast, ProcessingStage

VERSIONS = Path(__file__).parent.parent / "alembic" / "versions"
EPISODE_UUID = "0190a000-0000-7000-8000-000000000001"
NOON_UTC = datetime(2026, 1, 1, 12, 0, tzinfo=timezone.utc)


def _load_baseline() -> ModuleType:
    (path,) = VERSIONS.glob("*_baseline_schema.py")
    spec = util.spec_from_file_location("baseline_schema", path)
    module = util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _describe(engine: Engine) -> dict[str, dict]:
    """Reduce a database to what the models and the migration must agree on."""
    inspector = inspect(engine)
    return {
        table: {
            "columns": {
                column["name"]: column["nullable"]
                for column in inspector.get_columns(table)
            },
            "unique": sorted(
                tuple(sorted(constraint["column_names"]))
                for constraint in inspector.get_unique_constraints(table)
            ),
            "checks": sorted(
                constraint["name"]
                for constraint in inspector.get_check_constraints(table)
            ),
            "foreign_keys": sorted(
                (tuple(key["constrained_columns"]), key["referred_table"])
                for key in inspector.get_foreign_keys(table)
            ),
        }
        for table in sorted(inspector.get_table_names())
    }


@pytest.fixture
def migrated() -> Engine:
    """An in-memory database built by running the baseline migration."""
    engine = create_engine("sqlite:///:memory:")
    baseline = _load_baseline()
    with engine.begin() as connection:
        with Operations.context(MigrationContext.configure(connection)):
            baseline.upgrade()
    return engine


def test_baseline_is_the_only_migration() -> None:
    baseline = _load_baseline()

    assert baseline.down_revision is None
    assert len(list(VERSIONS.glob("*.py"))) == 1


def test_baseline_creates_what_the_models_describe(migrated: Engine) -> None:
    from_models = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(from_models)

    assert _describe(migrated) == _describe(from_models)


def test_baseline_stage_values_are_the_enum_values() -> None:
    assert list(_load_baseline().STAGES) == [stage.value for stage in ProcessingStage]


def test_downgrade_removes_every_table(migrated: Engine) -> None:
    with migrated.begin() as connection:
        with Operations.context(MigrationContext.configure(connection)):
            _load_baseline().downgrade()

    assert inspect(migrated).get_table_names() == []


def _episode(**fields) -> Episode:
    values = {
        "uuid": EPISODE_UUID,
        "podcast_id": 1,
        "episode_id": 1,
        "guid": "guid-1",
        "title": "One",
        "published_date": NOON_UTC,
        "audio_url": "https://cdn.example/1.mp3",
        **fields,
    }
    return Episode(**values)


@pytest.fixture
def session(migrated: Engine):
    """A session on the migrated schema, holding one podcast."""
    with Session(migrated) as session:
        session.add(Podcast(id=1, name="Show A", slug="show-a", feed_url="https://a"))
        session.commit()
        yield session


def test_stage_is_stored_as_its_lowercase_value(session: Session) -> None:
    session.add(_episode(processing_stage=ProcessingStage.EMBEDDED))
    session.commit()

    stored = session.connection().exec_driver_sql(
        "SELECT processing_stage FROM episodes"
    )
    assert stored.scalar_one() == "embedded"


def test_new_episode_starts_synced_without_error(session: Session) -> None:
    session.add(_episode())
    session.commit()

    episode = session.get(Episode, EPISODE_UUID).to_dict()
    assert episode["processing_stage"] == "synced"
    assert (episode["error_stage"], episode["error_at"]) == (None, None)


def test_dates_come_back_in_utc(session: Session) -> None:
    paris = timezone(timedelta(hours=1))
    session.add(_episode(published_date=datetime(2026, 1, 1, 13, 0, tzinfo=paris)))
    session.commit()
    session.expire_all()

    assert session.get(Episode, EPISODE_UUID).published_date == NOON_UTC
    assert session.get(Episode, EPISODE_UUID).published_date.tzinfo == timezone.utc


def test_naive_date_is_refused(session: Session) -> None:
    session.add(_episode(published_date=datetime(2026, 1, 1, 12, 0)))

    with pytest.raises(StatementError, match="Naive datetime refused"):
        session.commit()


@pytest.mark.parametrize(
    "fields",
    [
        {"episode_id": 0},
        {"audio_duration_seconds": -1},
        {"error_stage": ProcessingStage.EMBEDDED},  # error stage without a time
        {"error_at": NOON_UTC},  # error time without a stage
    ],
)
def test_incoherent_episode_is_refused(session: Session, fields: dict) -> None:
    session.add(_episode(**fields))

    with pytest.raises(IntegrityError):
        session.commit()


@pytest.mark.parametrize(
    "second",
    [
        {"guid": "guid-2"},  # same number
        {"episode_id": 2},  # same guid
    ],
)
def test_second_episode_with_the_same_key_is_refused(
    session: Session, second: dict
) -> None:
    session.add(_episode())
    session.commit()
    session.add(_episode(uuid="0190a000-0000-7000-8000-000000000002", **second))

    with pytest.raises(IntegrityError):
        session.commit()


def test_same_audio_url_twice_is_accepted(session: Session) -> None:
    # A host can serve two feed items from one file; the guid tells them apart.
    session.add(_episode())
    session.add(
        _episode(
            uuid="0190a000-0000-7000-8000-000000000002", episode_id=2, guid="guid-2"
        )
    )
    session.commit()

    assert session.query(Episode).count() == 2
