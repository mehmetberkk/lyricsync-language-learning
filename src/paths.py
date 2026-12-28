"""Centralized runtime path resolution for source and frozen (PyInstaller) builds.

- Static assets (``static/``) are read from ``sys._MEIPASS`` when bundled by
  PyInstaller, or from the repository root when running from source.
- Mutable user data (``app.db``, ``card_images/``, ``tts_cache/``, ``app.log``)
  is stored in an OS-standard per-user data directory when running as an
  installed/frozen app (so upgrades never wipe flashcards and install folders
  stay clean/read-only), or in ``<repo>/data/`` during local source development.
- Set ``LYRICSYNC_DATA_DIR`` to override the mutable data directory in any mode.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

APP_DIR_NAME = "LyricSync Studio"


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def get_resource_dir() -> Path:
    """Return the read-only bundle root containing ``static/``."""
    meipass = getattr(sys, "_MEIPASS", None)
    if is_frozen() and meipass:
        return Path(meipass).resolve()
    return Path(__file__).resolve().parent.parent


def get_data_dir() -> Path:
    """Return the writable user-data directory for DB, caches, images, and logs."""
    override = (os.environ.get("LYRICSYNC_DATA_DIR") or "").strip()
    if override:
        return Path(override).expanduser().resolve()

    if not is_frozen():
        return Path(__file__).resolve().parent.parent / "data"

    if sys.platform == "win32":
        base = os.environ.get("APPDATA") or os.environ.get("LOCALAPPDATA")
        if base:
            return Path(base) / APP_DIR_NAME
        return Path.home() / "AppData" / "Roaming" / APP_DIR_NAME

    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / APP_DIR_NAME

    xdg = os.environ.get("XDG_DATA_HOME")
    if xdg:
        return Path(xdg) / APP_DIR_NAME
    return Path.home() / ".local" / "share" / APP_DIR_NAME


RESOURCE_DIR = get_resource_dir()
STATIC_DIR = RESOURCE_DIR / "static"
DATA_DIR = get_data_dir()
