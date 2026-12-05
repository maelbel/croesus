import os
import tempfile
from pathlib import Path

# Settings are read once and cached, so the test database must be configured
# before anything imports the app. A throwaway SQLite file keeps tests away
# from the developer's croesus.db and needs no running server.
_TEST_DB = Path(tempfile.mkdtemp(prefix="croesus-tests-")) / "test.db"
os.environ["DATABASE_URL"] = f"sqlite:///{_TEST_DB.as_posix()}"
