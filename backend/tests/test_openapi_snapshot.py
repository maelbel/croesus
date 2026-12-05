"""Guards the public API contract: paths, parameters and response shapes.

The frontend and the desktop app depend on this schema, so any change to it
must be deliberate. After an intended API change, regenerate the snapshot:

    UPDATE_OPENAPI_SNAPSHOT=1 uv run pytest tests/test_openapi_snapshot.py
"""

import json
import os
from pathlib import Path

from app.main import app

SNAPSHOT = Path(__file__).parent / "snapshots" / "openapi.json"


def test_openapi_schema_matches_snapshot():
    schema = app.openapi()

    if os.environ.get("UPDATE_OPENAPI_SNAPSHOT"):
        SNAPSHOT.write_text(
            json.dumps(schema, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
            newline="\n",
        )

    expected = json.loads(SNAPSHOT.read_text(encoding="utf-8"))
    assert schema == expected, (
        "The OpenAPI schema changed. If intended, regenerate the snapshot "
        "(see this module's docstring)."
    )
