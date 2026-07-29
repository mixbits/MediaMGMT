"""MediaRemux desktop GUI (tkinter)."""

from __future__ import annotations

import os
import subprocess
import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, scrolledtext, ttk

# Allow `python gui/app.py` and package-style imports
_GUI_DIR = Path(__file__).resolve().parent
_APP_DIR = _GUI_DIR.parent
if str(_APP_DIR) not in sys.path:
    sys.path.insert(0, str(_APP_DIR))

from gui.remux_engine import (  # noqa: E402
    CONTAINERS,
    VERSION,
    app_dir,
    ensure_tcl_env,
    find_media_files,
    library_root,
    resolve_tools,
    run_batch,
)

# Must run before any Tk() is constructed. Python 3.13 venvs on Windows do not
# inherit TCL_LIBRARY/TK_LIBRARY, so Tk() dies with "Can't find a usable
# init.tcl" even though `import tkinter` succeeded.
ensure_tcl_env()

# ---------------------------------------------------------------------------
# Shared MediaMGMT palette
# ---------------------------------------------------------------------------
# Deliberately NOT a colour-tinted background, and no saturated component fills.
BG = "#1a1d23"           # window background (neutral dark slate)
PANEL = "#232833"        # card / section background
PANEL_HOVER = "#2a3140"  # button hover
INPUT_BG = "#2b3140"     # combobox / entry field + dropdown list background
FG = "#e8eaed"           # primary text
MUTED = "#9aa3b2"        # secondary text
ACCENT = "#3d8bfd"       # the ONE accent hue - progress bar only
TRACK = "#2e3440"        # progress trough
CONSOLE_BG = "#12151a"   # activity log background
CONSOLE_FG = "#d7dde8"   # activity log text


class MediaRemuxApp(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title(f"MediaRemux {VERSION}")
        self.geometry("820x660")
        self.minsize(640, 480)
        self.configure(bg=BG)

        self._app = app_dir()
        self._scan_root = library_root(self._app)
        self._cancel = threading.Event()
        self._worker: threading.Thread | None = None
        self._running = False
        self._files: list[Path] = []

        self._apply_icon()
        self._build_style()
        self._build_ui()
        self.after(100, self.refresh_scan)
        self.protocol("WM_DELETE_WINDOW", self._on_close)

    def _apply_icon(self) -> None:
        """Apply images/icon.* to the window chrome and taskbar (via app.bat / app.sh → GUI)."""
        png = self._app / "images" / "icon.png"
        ico = self._app / "images" / "icon.ico"

        # Windows: stable AppUserModelID so the taskbar uses this window's icon
        if sys.platform.startswith("win"):
            try:
                import ctypes

                ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(  # type: ignore[attr-defined]
                    "MediaRemux.App"
                )
            except (AttributeError, OSError):
                pass
            try:
                if ico.is_file():
                    self.iconbitmap(default=str(ico))
                    self.wm_iconbitmap(str(ico))
            except tk.TclError:
                pass

        try:
            if png.is_file():
                full = tk.PhotoImage(file=str(png))
                factor = max(1, full.width() // 64)
                self._icon_img = full.subsample(factor, factor)
                self.iconphoto(True, self._icon_img)
        except tk.TclError:
            pass

    def _build_style(self) -> None:
        """Shared MediaMGMT dark theme.

        Rules the theme follows:
          * neutral dark slate background - never a colour-tinted one
          * near-white title, muted grey secondary text
          * buttons stay NEUTRAL; the primary action is weighted with a
            semibold font, not a coloured fill
          * exactly one accent hue, and only on the progress bar
        """
        style = ttk.Style(self)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass

        style.configure(".", background=BG, foreground=FG, fieldbackground=PANEL)
        style.configure("TFrame", background=BG)
        style.configure("Card.TFrame", background=PANEL)
        style.configure("TLabel", background=BG, foreground=FG, font=("Segoe UI", 10))
        style.configure("Muted.TLabel", background=BG, foreground=MUTED, font=("Segoe UI", 9))
        style.configure("Title.TLabel", background=BG, foreground=FG,
                        font=("Segoe UI Semibold", 16))
        style.configure("Sub.TLabel", background=BG, foreground=MUTED, font=("Segoe UI", 10))
        style.configure("Card.TLabel", background=PANEL, foreground=FG, font=("Segoe UI", 10))
        style.configure("CardMuted.TLabel", background=PANEL, foreground=MUTED,
                        font=("Segoe UI", 9))

        style.configure("TButton", font=("Segoe UI", 10), padding=6)
        # Primary action: weight only, no fill.
        style.configure("Accent.TButton", font=("Segoe UI Semibold", 10), padding=8)
        style.map("TButton", background=[("active", PANEL_HOVER)])

        # Checkbutton: clam draws a bright indicator box by default.
        style.configure(
            "TCheckbutton", background=PANEL, foreground=FG, font=("Segoe UI", 10),
            indicatorbackground=INPUT_BG, indicatorforeground=FG, focuscolor=PANEL,
        )
        style.map(
            "TCheckbutton",
            background=[("active", PANEL)],
            indicatorbackground=[
                ("selected", INPUT_BG), ("pressed", PANEL_HOVER), ("active", PANEL_HOVER),
            ],
            indicatorforeground=[("selected", FG), ("!selected", INPUT_BG)],
        )

        # Combobox needs BOTH halves styled:
        #  1. the closed field - `configure` alone is ignored in the readonly
        #     state, so every colour must also be mapped for ("readonly",).
        #  2. the drop-down popup - that is a classic Tk Listbox, not a ttk
        #     widget, so it only responds to the option database (set below).
        style.configure(
            "TCombobox",
            fieldbackground=INPUT_BG, background=INPUT_BG, foreground=FG,
            arrowcolor=FG, bordercolor=TRACK,
            lightcolor=INPUT_BG, darkcolor=INPUT_BG,
            selectbackground=INPUT_BG, selectforeground=FG,
        )
        style.map(
            "TCombobox",
            fieldbackground=[("readonly", INPUT_BG), ("disabled", PANEL), ("focus", INPUT_BG)],
            background=[("readonly", INPUT_BG), ("active", PANEL_HOVER)],
            foreground=[("readonly", FG), ("disabled", MUTED), ("focus", FG)],
            selectbackground=[("readonly", INPUT_BG), ("focus", INPUT_BG)],
            selectforeground=[("readonly", FG), ("focus", FG)],
            arrowcolor=[("readonly", FG), ("disabled", MUTED)],
            bordercolor=[("focus", ACCENT)],
        )

        style.configure(
            "TEntry", fieldbackground=INPUT_BG, foreground=FG, insertcolor=FG,
            bordercolor=TRACK, lightcolor=INPUT_BG, darkcolor=INPUT_BG,
        )

        # Drop-down popup list (plain Tk Listbox - option database only).
        self.option_add("*TCombobox*Listbox.background", INPUT_BG)
        self.option_add("*TCombobox*Listbox.foreground", FG)
        self.option_add("*TCombobox*Listbox.selectBackground", ACCENT)
        self.option_add("*TCombobox*Listbox.selectForeground", "#ffffff")
        self.option_add("*TCombobox*Listbox.borderWidth", 0)
        self.option_add("*TCombobox*Listbox.font", ("Segoe UI", 10))

        style.configure("TLabelframe", background=PANEL, foreground=FG)
        style.configure("TLabelframe.Label", background=PANEL, foreground=FG,
                        font=("Segoe UI Semibold", 10))

        style.configure(
            "Horizontal.TProgressbar",
            troughcolor=TRACK, background=ACCENT,
            bordercolor=TRACK, lightcolor=ACCENT, darkcolor=ACCENT,
        )

    def _build_ui(self) -> None:
        """Card-based layout: a plain header, then LabelFrame sections, an
        action row, a progress card and an activity log."""
        root = ttk.Frame(self)
        root.pack(fill=tk.BOTH, expand=True)

        self.var_library = tk.StringVar(value=str(self._scan_root))
        self.var_status = tk.StringVar(value="Ready")
        self.var_counts = tk.StringVar(value="Media found: -")
        self.var_target = tk.StringVar(value="auto")
        self.var_recursive = tk.BooleanVar(value=True)
        self.var_allow_reencode = tk.BooleanVar(value=False)

        # ---- header ---------------------------------------------------------
        header = ttk.Frame(root)
        header.pack(fill=tk.X, padx=16, pady=8)
        ttk.Label(header, text="MediaRemux", style="Title.TLabel").pack(anchor="w")
        ttk.Label(
            header,
            text="Lossless container conversion - streams are copied, never re-encoded",
            style="Sub.TLabel",
        ).pack(anchor="w")

        # ---- source ---------------------------------------------------------
        src = ttk.LabelFrame(root, text="Source folder", padding=12)
        src.pack(fill=tk.X, padx=16, pady=6)
        ttk.Label(src, textvariable=self.var_library, style="Card.TLabel").pack(
            side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 8)
        )
        ttk.Button(src, text="Browse...", command=self.choose_folder).pack(side=tk.LEFT, padx=2)
        ttk.Button(src, text="Rescan", command=self.refresh_scan).pack(side=tk.LEFT, padx=2)

        # ---- conversion options --------------------------------------------
        opts = ttk.LabelFrame(root, text="Conversion (lossless stream copy)", padding=12)
        opts.pack(fill=tk.X, padx=16, pady=6)

        row = ttk.Frame(opts, style="Card.TFrame")
        row.pack(fill=tk.X)
        ttk.Label(row, text="Convert to", style="Card.TLabel").pack(side=tk.LEFT)
        self.combo_target = ttk.Combobox(
            row, textvariable=self.var_target, values=list(CONTAINERS),
            state="readonly", width=8,
        )
        self.combo_target.pack(side=tk.LEFT, padx=(8, 16))
        ttk.Checkbutton(row, text="Search subfolders", variable=self.var_recursive,
                        command=self.refresh_scan).pack(side=tk.LEFT)
        ttk.Checkbutton(
            row, text="Allow re-encode (NOT lossless)", variable=self.var_allow_reencode
        ).pack(side=tk.LEFT, padx=(16, 0))

        ttk.Label(
            opts,
            text="auto = MP4 when every stream fits, otherwise MKV. Both stay lossless. "
                 "AVI cannot hold H.264/H.265 correctly and will require a re-encode.",
            style="CardMuted.TLabel",
            wraplength=780,
            justify="left",
        ).pack(anchor="w", pady=(8, 0))
        ttk.Label(opts, textvariable=self.var_counts, style="CardMuted.TLabel").pack(
            anchor="w", pady=(6, 0)
        )

        # ---- actions --------------------------------------------------------
        btns = ttk.Frame(root)
        btns.pack(fill=tk.X, padx=16, pady=8)
        self.btn_start = ttk.Button(
            btns, text="Start remux", style="Accent.TButton", command=self.start_remux
        )
        self.btn_start.pack(side=tk.LEFT)
        self.btn_cancel = ttk.Button(
            btns, text="Cancel", command=self.cancel_remux, state="disabled"
        )
        self.btn_cancel.pack(side=tk.LEFT, padx=8)
        self.btn_scan = ttk.Button(btns, text="Open logs", command=self.open_logs)
        self.btn_scan.pack(side=tk.LEFT)

        # ---- progress -------------------------------------------------------
        prog = ttk.LabelFrame(root, text="Progress", padding=12)
        prog.pack(fill=tk.X, padx=16, pady=6)
        self.progress = ttk.Progressbar(prog, mode="determinate", maximum=100)
        self.progress.pack(fill=tk.X)
        ttk.Label(prog, textvariable=self.var_status, style="CardMuted.TLabel").pack(
            anchor="w", pady=(8, 0)
        )

        # ---- activity log ---------------------------------------------------
        log_frame = ttk.LabelFrame(root, text="Activity", padding=8)
        log_frame.pack(fill=tk.BOTH, expand=True, padx=16, pady=(6, 16))
        self.log = scrolledtext.ScrolledText(
            log_frame,
            height=14,
            bg=CONSOLE_BG,
            fg=CONSOLE_FG,
            insertbackground=CONSOLE_FG,
            relief=tk.FLAT,
            font=("Consolas", 9),
        )
        self.log.pack(fill=tk.BOTH, expand=True)
        self.log.configure(state="disabled")

    def _append_log(self, message: str) -> None:
        self.log.configure(state="normal")
        self.log.insert("end", message + "\n")
        self.log.see("end")
        self.log.configure(state="disabled")

    def choose_folder(self) -> None:
        chosen = filedialog.askdirectory(
            title="Choose a folder to scan for media", initialdir=str(self._scan_root)
        )
        if chosen:
            self._scan_root = Path(chosen)
            self.var_library.set(str(self._scan_root))
            self.refresh_scan()

    def refresh_scan(self) -> None:
        self.var_library.set(str(self._scan_root))
        try:
            resolve_tools(self._app)
            tools_ok = True
        except FileNotFoundError as e:
            tools_ok = False
            self.var_status.set(str(e))
        self._files = find_media_files(self._scan_root, recursive=self.var_recursive.get())
        self.var_counts.set(f"Media found: {len(self._files)}")
        if tools_ok:
            self.var_status.set("Ready" if not self._running else "Running...")
        scope = "recursively" if self.var_recursive.get() else "(top level only)"
        self._append_log(f"Scan: {len(self._files)} media file(s) under {self._scan_root} {scope}")

    def start_remux(self) -> None:
        if self._running:
            return
        try:
            resolve_tools(self._app)
        except FileNotFoundError as e:
            messagebox.showerror("MediaRemux", str(e))
            return

        self._cancel.clear()
        self._running = True
        self.btn_start.configure(state="disabled")
        self.btn_cancel.configure(state="normal")
        self.btn_scan.configure(state="disabled")
        self.var_status.set("Running…")
        self.progress.configure(value=0)

        def work() -> None:
            def log_fn(msg: str) -> None:
                self.after(0, lambda m=msg: self._append_log(m))

            def progress_fn(i: int, total: int, name: str) -> None:
                def ui() -> None:
                    pct = 0 if total <= 0 else int((i / total) * 100)
                    self.progress.configure(value=pct)
                    self.var_status.set(f"Processing {i}/{total}: {name}")

                self.after(0, ui)

            try:
                summary = run_batch(
                    app=self._app,
                    scan_root=self._scan_root,
                    recursive=self.var_recursive.get(),
                    prefer=self.var_target.get(),
                    allow_reencode=self.var_allow_reencode.get(),
                    cancel_event=self._cancel,
                    log_fn=log_fn,
                    progress_fn=progress_fn,
                )
            except Exception as e:  # noqa: BLE001
                self.after(0, lambda: messagebox.showerror("MediaRemux", str(e)))
                summary = None

            def done() -> None:
                self._running = False
                self.btn_start.configure(state="normal")
                self.btn_cancel.configure(state="disabled")
                self.btn_scan.configure(state="normal")
                if summary is None:
                    self.var_status.set("Error")
                    return
                self.progress.configure(value=100)
                self.var_status.set(
                    f"Done — ok {summary.ok}, skip {summary.skip}, fail {summary.fail}"
                )
                self.var_counts.set(
                    f"Last run: {summary.total} file(s) (ok {summary.ok} / skip {summary.skip} / fail {summary.fail})"
                )
                if summary.fail:
                    messagebox.showwarning(
                        "MediaRemux",
                        f"Finished with {summary.fail} failure(s). See logs/.",
                    )

            self.after(0, done)

        self._worker = threading.Thread(target=work, daemon=True)
        self._worker.start()

    def cancel_remux(self) -> None:
        if self._running:
            self._cancel.set()
            self.var_status.set("Cancelling…")

    def open_logs(self) -> None:
        path = self._app / "logs"
        path.mkdir(parents=True, exist_ok=True)
        try:
            if sys.platform.startswith("win"):
                os.startfile(path)  # type: ignore[attr-defined]
            elif sys.platform == "darwin":
                subprocess.Popen(["open", str(path)])
            else:
                subprocess.Popen(["xdg-open", str(path)])
        except OSError as e:
            messagebox.showerror("MediaRemux", str(e))

    def _on_close(self) -> None:
        if self._running:
            if not messagebox.askyesno("MediaRemux", "Remux is running. Cancel and exit?"):
                return
            # Signal the worker, then give the engine a moment to terminate the
            # ffmpeg child so we do not leave an orphan encoding in the
            # background after the window is gone.
            self._cancel.set()
            self.var_status.set("Cancelling...")
            worker = self._worker
            if worker is not None and worker.is_alive():
                worker.join(timeout=8)
        self.destroy()


def main() -> int:
    # Ensure working directory is app root for relative assets
    os.chdir(app_dir())
    app = MediaRemuxApp()
    app.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
