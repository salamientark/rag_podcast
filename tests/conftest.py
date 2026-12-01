"""Shared test setup.

`src.db` builds its SQLAlchemy engine at import time and refuses to load
without `BACKEND_URL`. The engine only connects on first use, so a placeholder
that points nowhere lets tests import database code without a real database.
"""

import os

# Set, not defaulted: a real URL exported in the shell must never reach a test.
os.environ["BACKEND_URL"] = "postgresql://test:test@localhost:1/test"
