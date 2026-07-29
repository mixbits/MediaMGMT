"""MediaRename desktop GUI (tkinter).

A bulk renamer needs a PREVIEW TABLE: you must see every old -> new pair and be
able to opt rows out before anything touches disk.

Safety design:
  * Nothing is renamed until you press Apply, and Apply is disabled until a scan
    has produced a plan.
  * Collisions block Apply outright - the same rule the CLI enforces.
  * Every applied run is journalled to data/operations/op_*.json, and Undo
    reverses the selected operation using that journal.
  * The file-moving code is NOT reimplemented here - this GUI calls the very
    same apply_renames() / undo_operation() the CLI uses, passing callbacks for
    output and progress.

Threading contract: worker threads never touch Tk.
They push events onto a queue.Queue drained by a recurring after() poll.
"""

from __future__ import annotations

import queue
import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, scrolledtext, ttk

_GUI_DIR = Path(__file__).resolve().parent
_APP_DIR = _GUI_DIR.parent
_SCRIPTS_DIR = _APP_DIR / "scripts"
# The engine lives at scripts/app.py, so scripts/ - not the project root - is
# what has to be importable. Both entries are added: scripts/ for the engine,
# the project root so `gui.*` resolves when this file is run directly.
for _p in (str(_SCRIPTS_DIR), str(_APP_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)


def _ensure_tcl_env() -> None:
    """Repair Tcl/Tk discovery for venvs that do not inherit it.

    Python 3.13 venvs on Windows do not propagate TCL_LIBRARY / TK_LIBRARY, so
    `import tkinter` succeeds but constructing `Tk()` dies with
    "Can't find a usable init.tcl" - Tcl falls back to a Unix-style search
    (<base>/lib/tcl8.6) instead of the Windows layout (<base>/tcl/tcl8.6).
    Points the variables at the BASE interpreter's tcl tree; no-op elsewhere.
    """
    import os as _os

    _base = Path(getattr(sys, "base_prefix", sys.prefix))
    _tcl_root = _base / "tcl"
    if not _tcl_root.is_dir():
        return
    for _var, _stem in (("TCL_LIBRARY", "tcl"), ("TK_LIBRARY", "tk")):
        if _os.environ.get(_var):
            continue
        _matches = sorted(d for d in _tcl_root.glob(f"{_stem}8.*") if d.is_dir())
        if _matches:
            _os.environ[_var] = str(_matches[-1])


_ensure_tcl_env()

import app as engine  # noqa: E402  - the CLI module is the shared engine

VERSION = "1.0"
APP_USER_MODEL_ID = "mediarename.app.1.0"

# Sizes registered with the window manager: title bar, Alt-Tab, taskbar.
ICON_SIZES = (16, 24, 32, 48, 64, 128, 256)


def _set_app_user_model_id() -> None:
    """Give the process its own taskbar identity (Windows only).

    MUST run BEFORE the first Tk window exists. If it runs afterwards, Explorer
    has already grouped the window under python/pythonw and shows the generic
    Python icon no matter what iconbitmap() is set to later. This is why the
    call lives at module scope rather than inside the window class.
    """
    if sys.platform != "win32":
        return
    try:
        import ctypes

        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(  # type: ignore[attr-defined]
            APP_USER_MODEL_ID
        )
    except Exception:  # noqa: BLE001 - branding must never crash the GUI
        pass


_set_app_user_model_id()

# ---------------------------------------------------------------------------
# Dark palette
# ---------------------------------------------------------------------------
BG = "#1a1d23"
PANEL = "#232833"
PANEL_HOVER = "#2a3140"
INPUT_BG = "#2b3140"
FG = "#e8eaed"
MUTED = "#9aa3b2"
ACCENT = "#3d8bfd"
TRACK = "#2e3440"
CONSOLE_BG = "#12151a"
CONSOLE_FG = "#d7dde8"
WARN = "#e0a03a"


class MediaRenameApp(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title(f"MediaRename {VERSION}")
        self.minsize(900, 660)
        self.geometry("1040x760")
        self.configure(bg=BG)

        self._app_dir = _APP_DIR
        self._plan: list = []
        self._collisions: list[str] = []
        self._excluded: set[str] = set()   # src paths the user unticked
        self._worker: threading.Thread | None = None
        self._busy = False
        self._ui_queue: "queue.Queue[tuple]" = queue.Queue()

        self._apply_icon()
        self._build_style()
        self._build_ui()
        self.after(100, self._drain_queue)
        self.protocol("WM_DELETE_WINDOW", self._on_close)

    # -- chrome ------------------------------------------------------------
    def _icon_file(self, env_var: str, filename: str) -> Path | None:
        """Launcher-exported path first, then images/ under the project root."""
        import os

        candidate = os.environ.get(env_var)
        if candidate and Path(candidate).is_file():
            return Path(candidate)
        fallback = self._app_dir / "images" / filename
        return fallback if fallback.is_file() else None

    def _apply_icon(self) -> None:
        """Brand the window, Alt-Tab entry and taskbar. Never raises.

        The AppUserModelID is set at module import (see _set_app_user_model_id)
        because it has to precede window creation to affect the taskbar.
        """
        ico = self._icon_file("MEDIARENAME_ICON_ICO", "icon.ico")
        png = self._icon_file("MEDIARENAME_ICON_PNG", "icon.png")

        if sys.platform == "win32" and ico is not None:
            for attempt in (lambda: self.iconbitmap(default=str(ico)),
                            lambda: self.wm_iconbitmap(str(ico))):
                try:
                    attempt()
                except tk.TclError:
                    pass
            # Tk occasionally drops the title-bar icon while the window is
            # still being realised; re-apply once the event loop is running.
            self.after(50, lambda: self._reapply_ico(str(ico)))

        self._set_iconphoto(png)

    def _reapply_ico(self, ico: str) -> None:
        for attempt in (lambda: self.iconbitmap(ico), lambda: self.wm_iconbitmap(ico)):
            try:
                attempt()
            except tk.TclError:
                pass

    def _set_iconphoto(self, png: Path | None) -> None:
        """Register several sizes so the WM picks a crisp one per context."""
        if png is None:
            return
        # Pillow gives properly resampled sizes. It is optional here - the
        # plain-Tk fallback below still works, just coarser.
        try:
            from PIL import Image, ImageTk  # type: ignore

            photos = []
            with Image.open(png) as src:
                src = src.convert("RGBA")
                for size in ICON_SIZES:
                    img = src.copy()
                    img.thumbnail((size, size), Image.LANCZOS)
                    photos.append(ImageTk.PhotoImage(img, master=self))
            self.iconphoto(True, *photos)
            self._icon_refs = photos  # keep references alive
            return
        except Exception:  # noqa: BLE001 - Pillow absent or image unreadable
            pass
        try:
            photo = tk.PhotoImage(file=str(png), master=self)
            while photo.width() > 512 or photo.height() > 512:
                photo = photo.subsample(2, 2)
            self.iconphoto(True, photo)
            self._icon_refs = [photo]
        except tk.TclError:
            pass

    def _build_style(self) -> None:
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
        style.configure("Warn.TLabel", background=PANEL, foreground=WARN,
                        font=("Segoe UI Semibold", 9))

        style.configure("TButton", font=("Segoe UI", 10), padding=6)
        # Primary action carries weight, never a coloured fill (family rule).
        style.configure("Accent.TButton", font=("Segoe UI Semibold", 10), padding=8)
        style.map("TButton", background=[("active", PANEL_HOVER)])

        style.configure("TCheckbutton", background=PANEL, foreground=FG,
                        font=("Segoe UI", 10), indicatorbackground=INPUT_BG,
                        indicatorforeground=FG, focuscolor=PANEL)
        style.map("TCheckbutton",
                  background=[("active", PANEL)],
                  indicatorbackground=[("selected", INPUT_BG), ("active", PANEL_HOVER)],
                  indicatorforeground=[("selected", FG), ("!selected", INPUT_BG)])

        style.configure("TRadiobutton", background=PANEL, foreground=FG,
                        font=("Segoe UI", 10), indicatorbackground=INPUT_BG,
                        indicatorforeground=FG, focuscolor=PANEL)
        style.map("TRadiobutton",
                  background=[("active", PANEL)],
                  indicatorbackground=[("selected", ACCENT), ("active", PANEL_HOVER)])

        style.configure("TEntry", fieldbackground=INPUT_BG, foreground=FG,
                        insertcolor=FG, bordercolor=TRACK,
                        lightcolor=INPUT_BG, darkcolor=INPUT_BG)

        style.configure("TCombobox", fieldbackground=INPUT_BG, background=INPUT_BG,
                        foreground=FG, arrowcolor=FG, bordercolor=TRACK,
                        lightcolor=INPUT_BG, darkcolor=INPUT_BG,
                        selectbackground=INPUT_BG, selectforeground=FG)
        style.map("TCombobox",
                  fieldbackground=[("readonly", INPUT_BG), ("disabled", PANEL)],
                  background=[("readonly", INPUT_BG), ("active", PANEL_HOVER)],
                  foreground=[("readonly", FG), ("disabled", MUTED)],
                  selectbackground=[("readonly", INPUT_BG)],
                  selectforeground=[("readonly", FG)],
                  arrowcolor=[("readonly", FG)])
        self.option_add("*TCombobox*Listbox.background", INPUT_BG)
        self.option_add("*TCombobox*Listbox.foreground", FG)
        self.option_add("*TCombobox*Listbox.selectBackground", ACCENT)
        self.option_add("*TCombobox*Listbox.selectForeground", "#ffffff")
        self.option_add("*TCombobox*Listbox.font", ("Segoe UI", 10))

        style.configure("TLabelframe", background=PANEL, foreground=FG)
        style.configure("TLabelframe.Label", background=PANEL, foreground=FG,
                        font=("Segoe UI Semibold", 10))

        # Preview table
        style.configure("Treeview",
                        background=CONSOLE_BG, fieldbackground=CONSOLE_BG,
                        foreground=CONSOLE_FG, rowheight=22,
                        font=("Segoe UI", 9), borderwidth=0)
        style.configure("Treeview.Heading",
                        background=PANEL, foreground=FG,
                        font=("Segoe UI Semibold", 9), relief="flat")
        style.map("Treeview",
                  background=[("selected", ACCENT)],
                  foreground=[("selected", "#ffffff")])
        style.map("Treeview.Heading", background=[("active", PANEL_HOVER)])

        style.configure("Horizontal.TProgressbar", troughcolor=TRACK, background=ACCENT,
                        bordercolor=TRACK, lightcolor=ACCENT, darkcolor=ACCENT)

    # -- layout ------------------------------------------------------------
    def _build_ui(self) -> None:
        root = ttk.Frame(self)
        root.pack(fill=tk.BOTH, expand=True)

        self.var_path = tk.StringVar()
        self.var_mode = tk.StringVar(value="rename")
        self.var_prefix = tk.StringVar()
        self.var_status = tk.StringVar(value="Ready")
        self.var_summary = tk.StringVar(value="No scan yet")

        header = ttk.Frame(root)
        header.pack(fill=tk.X, padx=16, pady=8)
        ttk.Label(header, text="MediaRename", style="Title.TLabel").pack(anchor="w")
        ttk.Label(
            header,
            text="Season-folder aware batch renamer - preview every change before it is applied",
            style="Sub.TLabel",
        ).pack(anchor="w")

        # ---- library ------------------------------------------------------
        lib = ttk.LabelFrame(root, text="Library root", padding=12)
        lib.pack(fill=tk.X, padx=16, pady=6)
        entry = ttk.Entry(lib, textvariable=self.var_path)
        entry.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 8))
        ttk.Button(lib, text="Browse...", command=self._browse).pack(side=tk.LEFT, padx=2)
        ttk.Button(lib, text="Scan", command=self._start_scan).pack(side=tk.LEFT, padx=2)

        # ---- mode ---------------------------------------------------------
        mode = ttk.LabelFrame(root, text="Mode", padding=12)
        mode.pack(fill=tk.X, padx=16, pady=6)
        row = ttk.Frame(mode, style="Card.TFrame")
        row.pack(fill=tk.X)
        ttk.Radiobutton(row, text="Inject S##E## codes", value="rename",
                        variable=self.var_mode, command=self._on_mode_change).pack(side=tk.LEFT)
        ttk.Radiobutton(row, text="Inject show-title prefix", value="prefix",
                        variable=self.var_mode, command=self._on_mode_change).pack(
                            side=tk.LEFT, padx=(16, 0))
        ttk.Label(row, text="Show title:", style="Card.TLabel").pack(side=tk.LEFT, padx=(24, 6))
        self.entry_prefix = ttk.Entry(row, textvariable=self.var_prefix, width=24,
                                      state="disabled")
        self.entry_prefix.pack(side=tk.LEFT)
        ttk.Label(
            mode,
            text="Season folders (Season 1, Series 02, ...) are discovered automatically. "
                 "Files already carrying an S##E## code are skipped.",
            style="CardMuted.TLabel", wraplength=940, justify="left",
        ).pack(anchor="w", pady=(8, 0))

        # ---- preview ------------------------------------------------------
        prev = ttk.LabelFrame(root, text="Preview - untick a row to leave that file alone",
                              padding=8)
        prev.pack(fill=tk.BOTH, expand=True, padx=16, pady=6)

        cols = ("apply", "season", "ep", "from", "to")
        self.tree = ttk.Treeview(prev, columns=cols, show="headings", selectmode="extended")
        self.tree.heading("apply", text="Apply")
        self.tree.heading("season", text="S")
        self.tree.heading("ep", text="E")
        self.tree.heading("from", text="From")
        self.tree.heading("to", text="To")
        self.tree.column("apply", width=52, anchor="center", stretch=False)
        self.tree.column("season", width=40, anchor="e", stretch=False)
        self.tree.column("ep", width=40, anchor="e", stretch=False)
        self.tree.column("from", width=380, anchor="w")
        self.tree.column("to", width=380, anchor="w")
        vsb = ttk.Scrollbar(prev, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=vsb.set)
        self.tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        vsb.pack(side=tk.RIGHT, fill=tk.Y)
        self.tree.bind("<space>", self._toggle_selected)
        self.tree.bind("<Double-1>", self._toggle_selected)

        meta = ttk.Frame(root)
        meta.pack(fill=tk.X, padx=16)
        ttk.Label(meta, textvariable=self.var_summary, style="Muted.TLabel").pack(side=tk.LEFT)
        ttk.Button(meta, text="Tick all", command=lambda: self._set_all(True)).pack(side=tk.RIGHT, padx=2)
        ttk.Button(meta, text="Untick all", command=lambda: self._set_all(False)).pack(side=tk.RIGHT, padx=2)

        # ---- actions ------------------------------------------------------
        btns = ttk.Frame(root)
        btns.pack(fill=tk.X, padx=16, pady=8)
        self.btn_apply = ttk.Button(btns, text="Apply renames", style="Accent.TButton",
                                    command=self._start_apply, state="disabled")
        self.btn_apply.pack(side=tk.LEFT)
        self.btn_undo = ttk.Button(btns, text="Undo an operation...", command=self._open_undo)
        self.btn_undo.pack(side=tk.LEFT, padx=8)
        ttk.Button(btns, text="Open logs", command=self._open_logs).pack(side=tk.LEFT)

        # ---- progress + log -------------------------------------------------
        prog = ttk.LabelFrame(root, text="Progress", padding=12)
        prog.pack(fill=tk.X, padx=16, pady=6)
        self.progress = ttk.Progressbar(prog, mode="determinate", maximum=100)
        self.progress.pack(fill=tk.X)
        ttk.Label(prog, textvariable=self.var_status, style="CardMuted.TLabel").pack(
            anchor="w", pady=(8, 0))

        log_frame = ttk.LabelFrame(root, text="Activity", padding=8)
        log_frame.pack(fill=tk.BOTH, expand=False, padx=16, pady=(6, 16))
        self.log = scrolledtext.ScrolledText(
            log_frame, height=8, bg=CONSOLE_BG, fg=CONSOLE_FG,
            insertbackground=CONSOLE_FG, relief=tk.FLAT, font=("Consolas", 9),
        )
        self.log.pack(fill=tk.BOTH, expand=True)
        self.log.configure(state="disabled")

    # -- helpers -----------------------------------------------------------
    def _log(self, message: str) -> None:
        self.log.configure(state="normal")
        self.log.insert("end", message + "\n")
        self.log.see("end")
        self.log.configure(state="disabled")

    def _on_mode_change(self) -> None:
        self.entry_prefix.configure(
            state="normal" if self.var_mode.get() == "prefix" else "disabled"
        )

    def _browse(self) -> None:
        chosen = filedialog.askdirectory(title="Choose the library root to scan")
        if chosen:
            self.var_path.set(chosen)

    def _open_logs(self) -> None:
        import os
        import subprocess

        path = self._app_dir / "logs"
        path.mkdir(parents=True, exist_ok=True)
        try:
            if sys.platform.startswith("win"):
                os.startfile(path)  # type: ignore[attr-defined]
            elif sys.platform == "darwin":
                subprocess.Popen(["open", str(path)])
            else:
                subprocess.Popen(["xdg-open", str(path)])
        except OSError as exc:
            messagebox.showerror("MediaRename", str(exc))

    def _set_all(self, ticked: bool) -> None:
        for iid in self.tree.get_children():
            src = self.tree.item(iid, "tags")[0]
            if ticked:
                self._excluded.discard(src)
            else:
                self._excluded.add(src)
            self.tree.set(iid, "apply", "x" if ticked else "")
        self._refresh_summary()

    def _toggle_selected(self, _event=None) -> str:
        for iid in self.tree.selection():
            src = self.tree.item(iid, "tags")[0]
            if src in self._excluded:
                self._excluded.discard(src)
                self.tree.set(iid, "apply", "x")
            else:
                self._excluded.add(src)
                self.tree.set(iid, "apply", "")
        self._refresh_summary()
        return "break"

    def _selected_items(self) -> list:
        return [i for i in self._plan if i.src not in self._excluded]

    def _refresh_summary(self) -> None:
        chosen = len(self._selected_items())
        total = len(self._plan)
        text = f"{chosen} of {total} file(s) selected"
        if self._collisions:
            text += f"  |  {len(self._collisions)} collision(s) - Apply is blocked"
        self.var_summary.set(text)
        can_apply = bool(chosen) and not self._collisions and not self._busy
        self.btn_apply.configure(state="normal" if can_apply else "disabled")

    def _set_busy(self, busy: bool) -> None:
        self._busy = busy
        state = "disabled" if busy else "normal"
        self.btn_undo.configure(state=state)
        self._refresh_summary()

    # -- worker plumbing ----------------------------------------------------
    def _drain_queue(self) -> None:
        try:
            while True:
                kind, payload = self._ui_queue.get_nowait()
                if kind == "log":
                    self._log(payload)
                elif kind == "status":
                    self.var_status.set(payload)
                elif kind == "progress":
                    done, total = payload
                    self.progress.configure(value=0 if not total else int(done / total * 100))
                elif kind == "plan":
                    self._populate_plan(*payload)
                elif kind == "done":
                    self._set_busy(False)
                    self.var_status.set(payload)
                elif kind == "error":
                    self._set_busy(False)
                    self.var_status.set("Error")
                    messagebox.showerror("MediaRename", payload)
        except queue.Empty:
            pass
        self.after(100, self._drain_queue)

    def _post(self, kind: str, payload=None) -> None:
        self._ui_queue.put((kind, payload))

    def _spawn(self, target) -> None:
        if self._busy:
            return
        self._set_busy(True)
        self.progress.configure(value=0)
        self._worker = threading.Thread(target=target, daemon=True)
        self._worker.start()

    # -- scan ---------------------------------------------------------------
    def _start_scan(self) -> None:
        raw = self.var_path.get().strip()
        if not raw:
            messagebox.showwarning("MediaRename", "Choose a library root first.")
            return
        mode = self.var_mode.get()
        prefix = self.var_prefix.get().strip()
        if mode == "prefix" and not prefix:
            messagebox.showwarning("MediaRename", "Enter the show title to inject.")
            return

        def work() -> None:
            try:
                self._post("status", "Scanning...")
                root = engine.resolve_media_path(raw)
                self._post("log", f"Scanning {root}")
                if mode == "prefix":
                    scan = engine.scan_show_prefix(root, prefix)
                else:
                    scan = engine.scan_library(root)
                collisions = engine.detect_collisions(scan.items)
                self._post("plan", (scan, collisions))
                self._post("done", f"Scan complete - {len(scan.items)} proposed rename(s)")
            except Exception as exc:  # noqa: BLE001 - surfaced in a dialog
                self._post("error", str(exc))

        self._spawn(work)

    def _populate_plan(self, scan, collisions: list[str]) -> None:
        self._plan = list(scan.items)
        self._collisions = list(collisions)
        self._excluded.clear()
        self.tree.delete(*self.tree.get_children())
        for item in self._plan:
            self.tree.insert(
                "", "end",
                values=("x", f"{item.season:02d}", f"{item.episode:02d}",
                        Path(item.src).name, Path(item.dst).name),
                tags=(item.src,),
            )
        if not scan.season_dirs:
            self._log("No Season/Series subdirectories found under that path.")
        for src, reason in scan.skipped[:20]:
            self._log(f"skip  {Path(src).name}: {reason}")
        if len(scan.skipped) > 20:
            self._log(f"...and {len(scan.skipped) - 20} more skipped")
        for issue in self._collisions[:20]:
            self._log(f"COLLISION  {issue}")
        self._refresh_summary()

    # -- apply --------------------------------------------------------------
    def _start_apply(self) -> None:
        items = self._selected_items()
        if not items:
            return
        if self._collisions:
            messagebox.showerror("MediaRename",
                                 "Collisions must be resolved before applying.")
            return
        if not messagebox.askyesno(
            "MediaRename",
            f"Rename {len(items)} file(s)?\n\nThis moves files on disk. "
            f"The operation is journalled and can be undone.",
        ):
            return

        mode = self.var_mode.get()
        root = self.var_path.get().strip()

        def work() -> None:
            try:
                self._post("status", f"Renaming {len(items)} file(s)...")
                session = engine.datetime.now(engine.timezone.utc).strftime("%Y%m%d_%H%M%S")
                logger = engine.setup_logging(session)
                op = engine.apply_renames(
                    items, logger=logger, root=root, mode=mode,
                    emit=lambda m: self._post("log", m),
                    progress=lambda d, t: self._post("progress", (d, t)),
                )
                self._post("progress", (1, 1))
                self._post("done", f"Applied - undo id {op.id}")
            except Exception as exc:  # noqa: BLE001
                self._post("error", str(exc))

        self._spawn(work)

    # -- undo ---------------------------------------------------------------
    def _open_undo(self) -> None:
        ops = engine.list_operations()
        if not ops:
            messagebox.showinfo("MediaRename", "No operations recorded yet.")
            return

        win = tk.Toplevel(self)
        win.title("Undo an operation")
        win.configure(bg=BG)
        win.geometry("760x360")
        win.transient(self)
        win.grab_set()

        ttk.Label(win, text="Choose an operation to reverse", style="Title.TLabel").pack(
            anchor="w", padx=16, pady=(12, 4))

        cols = ("id", "when", "files", "undone", "root")
        tree = ttk.Treeview(win, columns=cols, show="headings", selectmode="browse")
        for col, text, width in (
            ("id", "ID", 150), ("when", "When (UTC)", 190), ("files", "Files", 60),
            ("undone", "Undone", 70), ("root", "Root", 260),
        ):
            tree.heading(col, text=text)
            tree.column(col, width=width, anchor="w")
        for op in ops:
            tree.insert("", "end", values=(op.id, op.created_at, len(op.items),
                                           "yes" if op.undone else "no", op.root))
        tree.pack(fill=tk.BOTH, expand=True, padx=16, pady=8)

        def do_undo() -> None:
            sel = tree.selection()
            if not sel:
                return
            op_id = tree.item(sel[0], "values")[0]
            count = tree.item(sel[0], "values")[2]
            if not messagebox.askyesno(
                "MediaRename",
                f"Reverse operation {op_id} ({count} file(s))?\n\n"
                "Files will be renamed back to their original names.",
                parent=win,
            ):
                return
            win.destroy()

            def work() -> None:
                try:
                    self._post("status", f"Undoing {op_id}...")
                    session = engine.datetime.now(engine.timezone.utc).strftime("%Y%m%d_%H%M%S")
                    logger = engine.setup_logging(f"undo_{session}")
                    engine.undo_operation(
                        op_id, logger=logger, yes=True,
                        emit=lambda m: self._post("log", m),
                        progress=lambda d, t: self._post("progress", (d, t)),
                    )
                    self._post("progress", (1, 1))
                    self._post("done", f"Undo of {op_id} complete")
                except Exception as exc:  # noqa: BLE001
                    self._post("error", str(exc))

            self._spawn(work)

        row = ttk.Frame(win)
        row.pack(fill=tk.X, padx=16, pady=(0, 12))
        ttk.Button(row, text="Undo selected", style="Accent.TButton",
                   command=do_undo).pack(side=tk.LEFT)
        ttk.Button(row, text="Close", command=win.destroy).pack(side=tk.LEFT, padx=8)

    # -- shutdown -----------------------------------------------------------
    def _on_close(self) -> None:
        if self._busy:
            if not messagebox.askyesno(
                "MediaRename",
                "A rename is in progress.\n\n"
                "Quitting will wait for the current batch to finish so its undo "
                "record is complete. Files already renamed stay renamed - use "
                "Undo afterwards to reverse them.\n\nQuit when it finishes?",
            ):
                return
            # Do NOT just destroy(): the worker is a daemon thread, so exiting
            # here would kill apply_renames mid-batch. The journal is flushed per
            # file so nothing is lost either way, but waiting keeps the manifest
            # marked complete and avoids a confusing half-run.
            self.var_status.set("Finishing the current batch before closing...")
            self.update_idletasks()
            worker = self._worker
            if worker is not None and worker.is_alive():
                worker.join(timeout=120)
        self.destroy()


def main() -> int:
    app = MediaRenameApp()
    app.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
