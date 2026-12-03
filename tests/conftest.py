"""Shared test setup.

Two modules read their configuration when they are imported:

- `src.db` builds its SQLAlchemy engine and refuses to load without
  `BACKEND_URL`. The engine only connects on first use, so a placeholder that
  points nowhere lets tests import database code without a real database.
- `src.mcp.config` reads the JWT public key file named by
  `JWT_PUBLIC_KEY_PATH`. A key generated for the test run stands in for it.

The `memory_db` fixture gives any test a real, empty database in memory.
"""

import os
import tempfile
from pathlib import Path

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

# Set, not defaulted: a real URL exported in the shell must never reach a test.
os.environ["BACKEND_URL"] = "postgresql://test:test@localhost:1/test"


def _write_throwaway_public_key() -> str:
    """Write a freshly generated RSA public key to a temporary PEM file.

    Returns:
        The path of the PEM file.
    """
    public_key = rsa.generate_private_key(
        public_exponent=65537, key_size=2048
    ).public_key()
    pem = public_key.public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    path = Path(tempfile.mkdtemp(prefix="rag-podcast-tests-")) / "public_key.pem"
    path.write_bytes(pem)
    return str(path)


os.environ["JWT_PUBLIC_KEY_PATH"] = _write_throwaway_public_key()


@pytest.fixture
def memory_db(monkeypatch: pytest.MonkeyPatch):
    """An empty in-memory database behind the real `get_db_session`.

    Every module reaches the database through `src.db.database.get_db_session`,
    which opens its sessions from `SessionLocal`; replacing that one factory
    points them all at SQLite. Good for queries and constraints, not for
    PostgreSQL-only behaviour.

    Yields:
        A session factory, to fill the database from the test.
    """
    from src.db import database
    from src.db.models import Base

    # StaticPool: one connection, so every session sees the same memory database.
    engine = create_engine(
        "sqlite://",
        poolclass=StaticPool,
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    monkeypatch.setattr(database, "SessionLocal", factory)
    yield factory
    engine.dispose()
