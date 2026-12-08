import os
import tempfile
from pathlib import Path

import pytest

# Only an explicitly supplied PostgreSQL test database overrides isolated SQLite.
_TEMP = tempfile.TemporaryDirectory(prefix="airscope-test-")
os.environ["AQI_DATA_DIR"] = _TEMP.name
os.environ["AQI_DB_HOST"] = ""
os.environ["DATABASE_URL"] = os.getenv("AQI_TEST_DATABASE_URL", "")
os.environ["MLFLOW_TRACKING_URI"] = ""
os.environ["AQI_TRACK"] = "0"


@pytest.fixture(scope="session")
def state_dir():
    yield Path(_TEMP.name)
    from aqi import db
    db.engine.dispose()

