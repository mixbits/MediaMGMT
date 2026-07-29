"""Window/taskbar icon helpers for MediaSplitter.

Env contract (exported by app.bat / app.sh):
    MEDIASPLITTER_ICON_ICO  absolute path to images/icon.ico
    MEDIASPLITTER_ICON_PNG  absolute path to images/icon.png
Falls back to <project root>/images/ when the env vars are unset.

Windows taskbar note: SetCurrentProcessExplicitAppUserModelID must run BEFORE
the first Tk window is created, otherwise Explorer groups the window under
python/pythonw and shows the Python icon. app_window.main() calls
set_app_user_model_id() first for exactly that reason.

Every failure in this module is a silent no-op — branding must never crash
the GUI.
"""

import os
import sys
import tkinter as tk

APP_USER_MODEL_ID = "mediasplitter.app.1.0"

# Sizes registered with the window manager: title bar, Alt-Tab, taskbar.
ICON_SIZES = (16, 24, 32, 48, 64, 128, 256)

_app_id_done = False


def set_app_user_model_id():
    """Give the process its own taskbar identity (Windows only, idempotent).

    Must be called before the Tk root window exists to take effect.
    """
    global _app_id_done
    if _app_id_done or sys.platform != "win32":
        return
    _app_id_done = True
    try:
        import ctypes

        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
            APP_USER_MODEL_ID
        )
    except Exception:
        pass


def _project_root():
    root = os.environ.get("MEDIASPLITTER_ROOT")
    if root and os.path.isdir(root):
        return root
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _icon_path(env_var, filename):
    candidate = os.environ.get(env_var)
    if candidate and os.path.isfile(candidate):
        return candidate
    fallback = os.path.join(_project_root(), "images", filename)
    return fallback if os.path.isfile(fallback) else None


def _set_iconphoto(root, png_path):
    if not png_path:
        return
    try:
        from PIL import Image, ImageTk

        photos = []
        with Image.open(png_path) as src:
            src = src.convert("RGBA")
            for size in ICON_SIZES:
                img = src.copy()
                img.thumbnail((size, size), Image.LANCZOS)
                photos.append(ImageTk.PhotoImage(img, master=root))
        root.iconphoto(True, *photos)
        root._mediasplitter_icon_refs = photos  # keep references alive
        return
    except Exception:
        pass
    try:
        photo = tk.PhotoImage(file=png_path, master=root)
        while photo.width() > 512 or photo.height() > 512:
            photo = photo.subsample(2, 2)
        root.iconphoto(True, photo)
        root._mediasplitter_icon_refs = [photo]
    except Exception:
        pass


def apply_icons(root):
    """Brand the Tk window + taskbar entry. Never raises."""
    ico = _icon_path("MEDIASPLITTER_ICON_ICO", "icon.ico")
    png = _icon_path("MEDIASPLITTER_ICON_PNG", "icon.png")

    if sys.platform == "win32":
        set_app_user_model_id()
        if ico:
            try:
                root.iconbitmap(default=ico)
            except Exception:
                pass
        _set_iconphoto(root, png)
    else:
        _set_iconphoto(root, png)
