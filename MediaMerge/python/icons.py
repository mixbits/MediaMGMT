"""Cross-platform window / taskbar icon helpers for MediaMerge.

Launchers (app.bat / app.sh) must set:
  MEDIAMERGE_ICON_ICO  — absolute path to images/icon.ico
  MEDIAMERGE_ICON_PNG  — absolute path to images/icon.png
Fallbacks resolve to <project>/images/ when env vars are unset.
"""

from __future__ import annotations

import os
import sys
import tkinter as tk
from pathlib import Path

ROOT = Path(os.environ.get("MEDIAMERGE_ROOT", Path(__file__).resolve().parent.parent))
IMAGES = ROOT / "images"


def _icon_path(env_key: str, default: Path) -> Path:
    raw = os.environ.get(env_key, "").strip()
    if raw:
        return Path(raw)
    return default


ICON_ICO = _icon_path("MEDIAMERGE_ICON_ICO", IMAGES / "icon.ico")
ICON_PNG = _icon_path("MEDIAMERGE_ICON_PNG", IMAGES / "icon.png")

# Stable ID so Windows groups the window under our icon, not python.exe
APP_USER_MODEL_ID = "mediamerge.app.1.0"


def project_root() -> Path:
    return ROOT


def set_windows_app_id() -> None:
    if sys.platform != "win32":
        return
    try:
        import ctypes

        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_USER_MODEL_ID)
    except Exception:
        pass


def load_png_photo(master: tk.Misc, max_size: int = 256) -> tk.PhotoImage | None:
    """Load icon.png for Tk (Linux window icon + in-window branding)."""
    if not ICON_PNG.is_file():
        return None

    try:
        from PIL import Image, ImageTk

        img = Image.open(ICON_PNG).convert("RGBA")
        img.thumbnail((max_size, max_size), Image.Resampling.LANCZOS)
        return ImageTk.PhotoImage(img, master=master)
    except Exception:
        try:
            photo = tk.PhotoImage(file=str(ICON_PNG), master=master)
            w, h = photo.width(), photo.height()
            factor = max(1, max(w, h) // max_size)
            if factor > 1:
                photo = photo.subsample(factor, factor)
            return photo
        except Exception:
            return None


def apply_window_icon(root: tk.Tk) -> tk.PhotoImage | None:
    """
    Apply the app icon to the Tk window (and taskbar where the DE supports it).

    Windows: prefer .ico via iconbitmap (native taskbar), also set iconphoto.
    Linux:   use .png via iconphoto (DEs generally expect PNG/SVG, not ICO).

    Paths come from app.bat / app.sh via MEDIAMERGE_ICON_* when launched normally.
    """
    set_windows_app_id()
    photo = load_png_photo(root, max_size=256)

    if sys.platform == "win32" and ICON_ICO.is_file():
        try:
            root.iconbitmap(default=str(ICON_ICO))
            root.iconbitmap(str(ICON_ICO))
        except Exception:
            pass

    if photo is not None:
        try:
            root.iconphoto(False, photo)
        except Exception:
            pass

    return photo
