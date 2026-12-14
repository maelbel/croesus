"""Entrypoint for the PyInstaller-packaged desktop sidecar.

Sets DATABASE_URL to a per-OS user data directory *before* importing
anything that reads settings, runs migrations against the bundled Alembic
scripts, then serves the API on localhost.
"""

import os
import sys
from pathlib import Path

from platformdirs import user_data_dir


def _assistant_encryption_key(data_dir: Path) -> str:
    """The desktop app has no .env: its key lives next to its database, created on first start."""
    from cryptography.fernet import Fernet

    key_file = data_dir / "assistant.key"
    if not key_file.exists():
        key_file.write_text(Fernet.generate_key().decode(), encoding="utf-8")
    return key_file.read_text(encoding="utf-8").strip()


def main() -> None:
    data_dir = Path(user_data_dir("croesus"))
    data_dir.mkdir(parents=True, exist_ok=True)
    os.environ["DATABASE_URL"] = f"sqlite:///{data_dir / 'croesus.db'}"
    os.environ.setdefault("ASSISTANT_ENCRYPTION_KEY", _assistant_encryption_key(data_dir))
    # The desktop app has desktop notifications, never e-mail (#178): not even from an SMTP_HOST left
    # in the environment.
    os.environ["SMTP_HOST"] = ""

    from alembic.config import Config

    from alembic import command

    resource_root = Path(getattr(sys, "_MEIPASS", Path(__file__).parent.parent))
    alembic_cfg = Config(str(resource_root / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(resource_root / "alembic"))
    command.upgrade(alembic_cfg, "head")

    import uvicorn

    from app.main import app
    from app.platform.desktop_notifications import DesktopSender
    from app.platform.notifications import register_sender

    # Only the desktop app shows desktop notifications (#178): registered before the server starts,
    # so its scheduler runs the notifications job and Settings lists the channel.
    register_sender(DesktopSender())

    uvicorn.run(app, host="127.0.0.1", port=8000, log_level="info")


if __name__ == "__main__":
    main()
