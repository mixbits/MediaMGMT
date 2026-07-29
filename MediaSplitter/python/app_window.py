"""MediaSplitter — branded desktop GUI.

Tk shell over the Node CLI engine:
  * probing + splitting are delegated to `node cli/index.js` (probe --json,
    split, paths --json) — the GUI never runs its own validation logic for
    split jobs;
  * preview/timeline rendering is done in-process with the SAME bundled
    ffmpeg binaries (resolved once at startup via `paths --json`).

Threading contract: worker threads never touch Tk.
They push events onto a queue.Queue which the main thread drains with a
recurring `after()` poll.
"""

import json
import os
import queue
import shutil
import subprocess
import sys
import threading

try:
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk
    from tkinter.scrolledtext import ScrolledText
except ImportError:
    sys.stderr.write(
        "ERROR: Tkinter is not available in this Python build.\n"
        "  Windows: reinstall Python from python.org with the 'tcl/tk' option.\n"
        "  Debian/Ubuntu: sudo apt install python3-tk\n"
        "  NAS / headless: install a Python package that bundles Tk, or use CLI mode "
        "(./app.sh split ...).\n"
    )
    sys.exit(1)


def _ensure_tcl_env() -> None:
    """Repair Tcl/Tk discovery for venvs that do not inherit it.

    Python 3.13 venvs on Windows do not propagate TCL_LIBRARY / TK_LIBRARY, so
    `import tkinter` succeeds but constructing `Tk()` dies with
    "Can't find a usable init.tcl" - Tcl falls back to a Unix-style search
    (<base>/lib/tcl8.6) instead of the Windows layout (<base>/tcl/tcl8.6).
    Points the variables at the BASE interpreter's tcl tree; no-op elsewhere.
    """
    from pathlib import Path as _Path

    _base = _Path(getattr(sys, "base_prefix", sys.prefix))
    _tcl_root = _base / "tcl"
    if not _tcl_root.is_dir():
        return
    for _var, _stem in (("TCL_LIBRARY", "tcl"), ("TK_LIBRARY", "tk")):
        if os.environ.get(_var):
            continue
        _matches = sorted(d for d in _tcl_root.glob(f"{_stem}8.*") if d.is_dir())
        if _matches:
            os.environ[_var] = str(_matches[-1])


_ensure_tcl_env()

import icons
from preview import (
    CREATE_NO_WINDOW,
    AudioPreview,
    FrameServer,
    PlaybackStreamer,
    ScrubWorker,
)

try:
    from PIL import ImageTk

    PILLOW_OK = True
    PILLOW_ERROR = None
except Exception as _exc:  # pragma: no cover - environment dependent
    ImageTk = None
    PILLOW_OK = False
    PILLOW_ERROR = str(_exc)

APP_TITLE = "MediaSplitter"
MAX_CUTS = 4

# Dark theme palette
BG = "#0f0f13"
PANEL = "#17171d"
PANEL_2 = "#1f1f28"
PANEL_HOVER = "#2a2a35"
FG = "#e8e8ec"
FG_DIM = "#9a9aa5"
ACCENT = "#4f9cf9"
CUT_COLOR = "#ffb454"
CUT_SELECTED = "#ffe08a"
PLAYHEAD_COLOR = "#ff5252"
CONSOLE_BG = "#0a0a0d"
CONSOLE_FG = "#c9d1d9"
TRACK_BG = "#26262f"

MONO_FONT = ("Consolas" if sys.platform == "win32" else "Monospace", 9)
UI_FONT = ("Segoe UI" if sys.platform == "win32" else "TkDefaultFont", 10)
UI_FONT_SMALL = ("Segoe UI" if sys.platform == "win32" else "TkDefaultFont", 9)

VIDEO_FILETYPES = [
    (
        "Video files",
        "*.mp4 *.mkv *.avi *.mov *.m4v *.mpg *.mpeg *.wmv *.flv *.webm *.ts "
        "*.m2ts *.vob *.3gp",
    ),
    ("All files", "*.*"),
]


def fmt_time(seconds):
    """Seconds -> HH:MM:SS.mmm"""
    total = max(0.0, float(seconds))
    h = int(total // 3600)
    m = int((total % 3600) // 60)
    s = total % 60
    return f"{h:02d}:{m:02d}:{s:06.3f}"


def parse_time_str(text):
    """Accept plain seconds or H(H):MM:SS(.mmm). Raises ValueError."""
    value = str(text).strip()
    if not value:
        raise ValueError("empty time")
    try:
        return float(value)
    except ValueError:
        pass
    parts = value.split(":")
    if len(parts) != 3:
        raise ValueError(
            f'invalid time "{text}" — use seconds (93.5) or HH:MM:SS(.mmm)'
        )
    try:
        h = int(parts[0])
        m = int(parts[1])
        s = float(parts[2])
    except ValueError:
        raise ValueError(
            f'invalid time "{text}" — use seconds (93.5) or HH:MM:SS(.mmm)'
        )
    if not (0 <= m < 60 and 0 <= s < 60):
        raise ValueError(f'invalid time "{text}" — minutes/seconds must be < 60')
    return h * 3600 + m * 60 + s


class MediaSplitterApp(tk.Tk):
    def __init__(self):
        # className sets WM_CLASS on X11 — must match StartupWMClass in the
        # .desktop entry so Linux docks group/brand the window correctly.
        super().__init__(className="MediaSplitter")
        self.title(APP_TITLE)
        self.configure(bg=BG)
        icons.apply_icons(self)

        # --- engine wiring -------------------------------------------------
        self.root_dir = os.environ.get("MEDIASPLITTER_ROOT") or os.path.dirname(
            os.path.dirname(os.path.abspath(__file__))
        )
        self.cli_path = os.path.join(self.root_dir, "cli", "index.js")
        self.node_exe = shutil.which("node")
        self.bins = None  # {"ffmpeg": ..., "ffprobe": ...}

        # --- media / edit state --------------------------------------------
        self.media = None  # probe --json dict
        self.playhead = 0.0
        self.cuts = []  # sorted floats (seconds)
        self.selected_cut = None  # index into self.cuts
        self.frame_server = None
        self.playback = None
        self.audio = None
        self.playing = False
        self._audio_warned = False
        self._frame_gen = 0  # drop stale scrub renders
        self._photo = None
        self._suppress_cut_apply = False

        # --- job state ------------------------------------------------------
        self.job_running = False
        self.job_proc = None
        self.job_total_segments = 0

        # --- worker plumbing --------------------------------------------------
        self.events = queue.Queue()
        self.scrub_worker = ScrubWorker(self._render_job, self._deliver_frame)

        self._build_styles()
        self._build_ui()
        self._apply_initial_geometry()
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self._bind_keys()
        self.after(50, self._poll_events)
        # Re-assert branding once the window is mapped — the taskbar sometimes
        # samples the icon only after the first show.
        self.after(250, lambda: icons.apply_icons(self))

        self._log(f"{APP_TITLE} GUI starting — project root: {self.root_dir}")
        if not PILLOW_OK:
            self._log(
                "ERROR: Pillow is not installed — preview is disabled. "
                f"Run the deploy script for this OS. ({PILLOW_ERROR})"
            )
        threading.Thread(
            target=self._init_engine_worker, name="engine-init", daemon=True
        ).start()

    # ------------------------------------------------------------------ UI --

    def _build_styles(self):
        style = ttk.Style(self)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        style.configure(
            "Treeview",
            background=PANEL,
            fieldbackground=PANEL,
            foreground=FG,
            borderwidth=0,
            font=UI_FONT_SMALL,
            rowheight=22,
        )
        style.configure(
            "Treeview.Heading",
            background=PANEL_2,
            foreground=FG,
            borderwidth=0,
            font=UI_FONT_SMALL,
        )
        style.map("Treeview", background=[("selected", "#2a3b55")])
        style.configure(
            "Horizontal.TProgressbar",
            troughcolor=PANEL_2,
            background=ACCENT,
            borderwidth=0,
            lightcolor=ACCENT,
            darkcolor=ACCENT,
        )

    def _btn(self, parent, text, command, **kw):
        return tk.Button(
            parent,
            text=text,
            command=command,
            bg=PANEL_2,
            fg=FG,
            activebackground=PANEL_HOVER,
            activeforeground=FG,
            relief=tk.FLAT,
            bd=0,
            highlightthickness=0,
            padx=10,
            pady=4,
            font=UI_FONT_SMALL,
            cursor="hand2",
            **kw,
        )

    def _entry(self, parent, textvariable=None, width=None):
        return tk.Entry(
            parent,
            textvariable=textvariable,
            width=width,
            bg=PANEL_2,
            fg=FG,
            insertbackground=FG,
            relief=tk.FLAT,
            highlightthickness=1,
            highlightbackground="#33333f",
            highlightcolor=ACCENT,
            font=UI_FONT_SMALL,
        )

    def _build_ui(self):
        main = tk.Frame(self, bg=BG)
        main.pack(fill=tk.BOTH, expand=True, padx=12, pady=10)

        # -- file row
        file_row = tk.Frame(main, bg=BG)
        file_row.pack(fill=tk.X)
        tk.Label(file_row, text="Video:", bg=BG, fg=FG, font=UI_FONT).pack(
            side=tk.LEFT
        )
        self.path_var = tk.StringVar()
        self.path_entry = self._entry(file_row, textvariable=self.path_var)
        self.path_entry.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=8)
        self.path_entry.bind("<Return>", lambda e: self._load_from_entry())
        self.browse_btn = self._btn(file_row, "Browse…", self._browse)
        self.browse_btn.pack(side=tk.LEFT)

        self.info_var = tk.StringVar(value="No video loaded.")
        tk.Label(
            main,
            textvariable=self.info_var,
            bg=BG,
            fg=FG_DIM,
            font=UI_FONT_SMALL,
            anchor="w",
        ).pack(fill=tk.X, pady=(4, 6))

        # -- preview pane (requested height is set by _apply_initial_geometry
        #    to whatever fits the screen; expand=True grows it when maximized)
        self.preview_canvas = tk.Canvas(
            main, bg="black", highlightthickness=0, height=100
        )
        self.preview_canvas.pack(fill=tk.BOTH, expand=True)
        self.preview_canvas.bind("<Configure>", lambda e: self._request_frame())

        # -- transport row
        transport = tk.Frame(main, bg=BG)
        transport.pack(fill=tk.X, pady=(8, 4))
        controls = tk.Frame(transport, bg=BG)
        controls.pack(side=tk.LEFT)
        self._btn(controls, "⏮ −1s", lambda: self._step_seconds(-1.0)).pack(
            side=tk.LEFT, padx=2
        )
        self._btn(controls, "◀ frame", lambda: self._step_frames(-1)).pack(
            side=tk.LEFT, padx=2
        )
        self.play_btn = self._btn(controls, "▶ Play", self._toggle_play, width=8)
        self.play_btn.pack(side=tk.LEFT, padx=6)
        self._btn(controls, "frame ▶", lambda: self._step_frames(1)).pack(
            side=tk.LEFT, padx=2
        )
        self._btn(controls, "+1s ⏭", lambda: self._step_seconds(1.0)).pack(
            side=tk.LEFT, padx=2
        )

        seek_box = tk.Frame(transport, bg=BG)
        seek_box.pack(side=tk.RIGHT)
        tk.Label(
            seek_box, text="Playhead:", bg=BG, fg=FG_DIM, font=UI_FONT_SMALL
        ).pack(side=tk.LEFT)
        self.readout_var = tk.StringVar(value="00:00:00.000")
        tk.Label(
            seek_box,
            textvariable=self.readout_var,
            bg=BG,
            fg=FG,
            font=MONO_FONT,
        ).pack(side=tk.LEFT, padx=(4, 10))
        self.seek_var = tk.StringVar(value="00:00:00.000")
        self.seek_entry = self._entry(seek_box, textvariable=self.seek_var, width=14)
        self.seek_entry.pack(side=tk.LEFT)
        self.seek_entry.bind("<Return>", lambda e: self._seek_from_entry())

        # -- timeline
        self.timeline = tk.Canvas(main, bg=PANEL, height=56, highlightthickness=0)
        self.timeline.pack(fill=tk.X, pady=(2, 8))
        self.timeline.bind("<Configure>", lambda e: self._redraw_timeline())
        self.timeline.bind("<Button-1>", self._timeline_click)
        self.timeline.bind("<B1-Motion>", self._timeline_drag)

        # -- cuts + segments
        cuts_area = tk.Frame(main, bg=BG)
        cuts_area.pack(fill=tk.X, pady=(0, 8))

        cuts_left = tk.Frame(cuts_area, bg=BG)
        cuts_left.pack(side=tk.LEFT, fill=tk.Y)
        cut_btns = tk.Frame(cuts_left, bg=BG)
        cut_btns.pack(anchor="w")
        self._btn(cut_btns, "Add cut at playhead", self._add_cut).pack(
            side=tk.LEFT, padx=(0, 6)
        )
        self._btn(cut_btns, "Remove selected cut", self._remove_cut).pack(side=tk.LEFT)
        self.cut_count_var = tk.StringVar(value="0 cuts → 1 segment")
        tk.Label(
            cuts_left,
            textvariable=self.cut_count_var,
            bg=BG,
            fg=FG_DIM,
            font=UI_FONT_SMALL,
            anchor="w",
        ).pack(anchor="w", pady=(4, 2))
        self.cut_rows = tk.Frame(cuts_left, bg=BG)
        self.cut_rows.pack(anchor="w", fill=tk.X)

        seg_right = tk.Frame(cuts_area, bg=BG)
        seg_right.pack(side=tk.RIGHT, fill=tk.BOTH, expand=True, padx=(16, 0))
        tk.Label(
            seg_right, text="Segments", bg=BG, fg=FG_DIM, font=UI_FONT_SMALL
        ).pack(anchor="w")
        self.seg_tree = ttk.Treeview(
            seg_right,
            columns=("num", "start", "end", "dur"),
            show="headings",
            height=5,
            selectmode="none",
        )
        for col, text, width in (
            ("num", "#", 40),
            ("start", "Start", 120),
            ("end", "End", 120),
            ("dur", "Duration", 120),
        ):
            self.seg_tree.heading(col, text=text)
            self.seg_tree.column(col, width=width, anchor="center", stretch=True)
        self.seg_tree.pack(fill=tk.X)

        # -- split row
        split_row = tk.Frame(main, bg=BG)
        split_row.pack(fill=tk.X, pady=(0, 8))
        self.mode_var = tk.StringVar(value="precise")
        for value, label in (
            ("precise", "Precise re-encode (frame-accurate)"),
            ("copy", "Fast copy (cuts snap to keyframes)"),
        ):
            tk.Radiobutton(
                split_row,
                text=label,
                value=value,
                variable=self.mode_var,
                command=self._mode_changed,
                bg=BG,
                fg=FG,
                selectcolor=PANEL_2,
                activebackground=BG,
                activeforeground=FG,
                font=UI_FONT_SMALL,
                highlightthickness=0,
            ).pack(side=tk.LEFT, padx=(0, 10))
        self.split_btn = self._btn(split_row, "Split video", self._start_split)
        self.split_btn.configure(bg="#2a4d7a", padx=16, pady=6)
        self.split_btn.pack(side=tk.RIGHT)

        self.mode_note_var = tk.StringVar(value="")
        tk.Label(
            main,
            textvariable=self.mode_note_var,
            bg=BG,
            fg=CUT_COLOR,
            font=UI_FONT_SMALL,
            anchor="w",
        ).pack(fill=tk.X)

        # -- progress
        progress_row = tk.Frame(main, bg=BG)
        progress_row.pack(fill=tk.X, pady=(2, 8))
        self.progress = ttk.Progressbar(
            progress_row, mode="determinate", maximum=100.0
        )
        self.progress.pack(side=tk.LEFT, fill=tk.X, expand=True)
        self.progress_var = tk.StringVar(value="Idle")
        tk.Label(
            progress_row,
            textvariable=self.progress_var,
            bg=BG,
            fg=FG_DIM,
            font=UI_FONT_SMALL,
            width=24,
            anchor="e",
        ).pack(side=tk.LEFT, padx=(8, 0))

        # -- console
        console_head = tk.Frame(main, bg=BG)
        console_head.pack(fill=tk.X)
        tk.Label(
            console_head, text="Console", bg=BG, fg=FG_DIM, font=UI_FONT_SMALL
        ).pack(side=tk.LEFT)
        self._btn(console_head, "Clear log", self._clear_log).pack(side=tk.RIGHT)
        self.console = ScrolledText(
            main,
            height=8,
            bg=CONSOLE_BG,
            fg=CONSOLE_FG,
            insertbackground=CONSOLE_FG,
            relief=tk.FLAT,
            font=MONO_FONT,
            state=tk.DISABLED,
            wrap=tk.NONE,
        )
        self.console.pack(fill=tk.BOTH, expand=False, pady=(4, 0))

    def _apply_initial_geometry(self):
        """Open at a size that fits the screen with every control visible.

        The fixed rows (file/transport/timeline/cuts/split/console) are
        measured, then the preview pane gets whatever height remains within
        the screen budget. Tk reports DPI-virtualized dimensions, so this
        also handles Windows display scaling. Maximizing simply grows the
        preview (expand=True) — the rest of the layout is unchanged.
        """
        self.update_idletasks()
        screen_w = self.winfo_screenwidth()
        screen_h = self.winfo_screenheight()
        avail_w = max(760, screen_w - 80)
        avail_h = max(540, screen_h - 130)  # title bar + taskbar allowance
        width = min(1120, avail_w)
        height = min(920, avail_h)

        base_h = self.winfo_reqheight() - int(self.preview_canvas.cget("height"))
        preview_h = max(150, min(430, height - base_h))
        self.preview_canvas.configure(height=preview_h)
        height = min(height, base_h + preview_h)

        x = max(0, (screen_w - width) // 2)
        y = max(0, (screen_h - height) // 2 - 20)
        self.geometry(f"{width}x{height}+{x}+{y}")
        self.minsize(min(900, width), min(620, height))

    def _bind_keys(self):
        self.bind("<Left>", lambda e: self._key_step(self._step_frames, -1))
        self.bind("<Right>", lambda e: self._key_step(self._step_frames, 1))
        self.bind("<Shift-Left>", lambda e: self._key_step(self._step_seconds, -1.0))
        self.bind("<Shift-Right>", lambda e: self._key_step(self._step_seconds, 1.0))
        self.bind("<space>", self._key_space)

    def _typing(self):
        widget = self.focus_get()
        return isinstance(widget, (tk.Entry, ttk.Entry, tk.Text))

    def _key_step(self, fn, arg):
        if not self._typing():
            fn(arg)
            return "break"

    def _key_space(self, _event):
        if not self._typing():
            self._toggle_play()
            return "break"

    # ------------------------------------------------------------- engine --

    def _cli_cmd(self, *args):
        return [self.node_exe or "node", self.cli_path, *args]

    def _run_cli(self, args, timeout=300):
        kwargs = {}
        if CREATE_NO_WINDOW:
            kwargs["creationflags"] = CREATE_NO_WINDOW
        return subprocess.run(
            self._cli_cmd(*args),
            capture_output=True,
            text=True,
            timeout=timeout,
            stdin=subprocess.DEVNULL,  # no console under pythonw
            **kwargs,
        )

    def _init_engine_worker(self):
        if not self.node_exe:
            self.events.put(
                (
                    "log",
                    "ERROR: node was not found on PATH — the GUI cannot resolve "
                    "the bundled ffmpeg/ffprobe. Install Node.js and run the "
                    "deploy script for this OS.",
                )
            )
            return
        if not os.path.isfile(self.cli_path):
            self.events.put(
                ("log", f"ERROR: Node CLI missing at {self.cli_path} — broken checkout?")
            )
            return
        try:
            result = self._run_cli(["paths", "--json"], timeout=120)
        except Exception as exc:
            self.events.put(("log", f"ERROR: could not run the Node CLI: {exc}"))
            return
        if result.returncode != 0:
            detail = (result.stderr or result.stdout or "unknown error").strip()
            self.events.put(
                ("log", f"ERROR: ffmpeg/ffprobe resolution failed:\n{detail}")
            )
            return
        try:
            bins = json.loads(result.stdout.strip())
        except json.JSONDecodeError as exc:
            self.events.put(
                ("log", f"ERROR: paths --json returned unparseable output: {exc}")
            )
            return
        notes = (result.stderr or "").strip()
        self.events.put(("bins", bins, notes))

    # -------------------------------------------------------- file loading --

    def _browse(self):
        if self.job_running:
            return
        path = filedialog.askopenfilename(
            title="Choose a video to split", filetypes=VIDEO_FILETYPES
        )
        if path:
            self.path_var.set(path)
            self._load_file(path)

    def _load_from_entry(self):
        path = self.path_var.get().strip().strip('"')
        if path:
            self._load_file(path)

    def _load_file(self, path):
        if self.job_running:
            self._log("A split job is running — wait for it to finish.")
            return
        self._stop_playback()
        if not os.path.isfile(path):
            self._log(f"ERROR: file not found: {path}")
            return
        self._log(f"Probing: {path}")
        threading.Thread(
            target=self._probe_worker, args=(path,), daemon=True
        ).start()

    def _probe_worker(self, path):
        try:
            result = self._run_cli(["probe", path, "--json"], timeout=180)
        except Exception as exc:
            self.events.put(("log", f"ERROR: probe failed to run: {exc}"))
            return
        if result.returncode != 0:
            detail = (result.stderr or result.stdout or "unknown error").strip()
            self.events.put(("log", f"ERROR: probe failed:\n{detail}"))
            return
        try:
            info = json.loads(result.stdout.strip())
        except json.JSONDecodeError as exc:
            self.events.put(("log", f"ERROR: probe returned unparseable JSON: {exc}"))
            return
        self.events.put(("probe", info))

    def _on_probe(self, info):
        self.media = info
        self.cuts = []
        self.selected_cut = None
        self.playhead = 0.0

        v = info.get("video") or {}
        a = info.get("audio")
        fps = v.get("fps")
        fps_text = f"{fps:.2f} fps" if fps else "unknown fps"
        audio_text = (
            f"audio {a['codec']} {a.get('sampleRate') or '?'} Hz "
            f"{a.get('channels') or '?'}ch"
            if a
            else "no audio"
        )
        self.info_var.set(
            f"{v.get('width')}x{v.get('height')} {v.get('codec')} @ {fps_text}  |  "
            f"{audio_text}  |  duration {fmt_time(info['duration'])}"
        )
        self._log(f"Loaded: {os.path.basename(info['path'])} — {self.info_var.get()}")

        if self.bins:
            self._wire_preview()
        else:
            self._log(
                "NOTE: engine paths not resolved yet — preview will start once "
                "ffmpeg is available."
            )
        self._refresh_cuts()
        self._refresh_segments()
        self._redraw_timeline()
        self._set_playhead(0.0)

    def _wire_preview(self):
        if not (self.media and self.bins):
            return
        src = self.media["path"]
        ffmpeg = self.bins["ffmpeg"]
        self.frame_server = FrameServer(ffmpeg, src)
        self.playback = PlaybackStreamer(
            ffmpeg, src, lambda kind, payload: self.events.put(("play", kind, payload))
        )
        self.audio = AudioPreview(ffmpeg, src)
        self._audio_warned = False
        self._request_frame()

    # ---------------------------------------------------- scrubbing frames --

    def _render_job(self, job):
        gen, t, w, h = job
        if self.frame_server is None:
            raise RuntimeError("no frame server")
        return gen, self.frame_server.render(t, w, h)

    def _deliver_frame(self, job, result, error):
        self.events.put(("frame", job[0], result, error))

    def _request_frame(self):
        if not (self.media and self.frame_server and PILLOW_OK):
            return
        w = self.preview_canvas.winfo_width()
        h = self.preview_canvas.winfo_height()
        if w < 20 or h < 20:
            return
        self._frame_gen += 1
        self.scrub_worker.request((self._frame_gen, self.playhead, w, h))

    def _show_image(self, pil_image):
        if not PILLOW_OK:
            return
        photo = ImageTk.PhotoImage(pil_image, master=self)
        self._photo = photo  # keep reference alive
        canvas = self.preview_canvas
        canvas.delete("all")
        canvas.create_image(
            canvas.winfo_width() // 2,
            canvas.winfo_height() // 2,
            image=photo,
            anchor="center",
        )

    # ---------------------------------------------------------- transport --

    def _fps(self):
        if self.media and self.media.get("video", {}).get("fps"):
            return float(self.media["video"]["fps"])
        return 25.0

    def _duration(self):
        return float(self.media["duration"]) if self.media else 0.0

    def _set_playhead(self, t, from_playback=False):
        if not self.media:
            return
        t = max(0.0, min(self._duration(), float(t)))
        if self.playing and not from_playback:
            self._stop_playback()
        self.playhead = t
        self.readout_var.set(fmt_time(t))
        if self.focus_get() is not self.seek_entry:
            self.seek_var.set(fmt_time(t))
        self._redraw_timeline()
        if not from_playback:
            self._request_frame()

    def _seek_from_entry(self):
        try:
            t = parse_time_str(self.seek_var.get())
        except ValueError as exc:
            self._log(f"Seek: {exc}")
            return
        self._set_playhead(t)

    def _step_frames(self, count):
        if self.media:
            self._set_playhead(self.playhead + count / self._fps())

    def _step_seconds(self, seconds):
        if self.media:
            self._set_playhead(self.playhead + seconds)

    def _toggle_play(self):
        if not (self.media and self.playback and PILLOW_OK):
            return
        if self.playing:
            self._stop_playback()
        else:
            self._start_playback()

    def _start_playback(self):
        if self.playing or not (self.media and self.playback):
            return
        if self.playhead >= self._duration() - 0.05:
            self._set_playhead(0.0)
        v = self.media.get("video") or {}
        box_w = max(64, self.preview_canvas.winfo_width())
        box_h = max(64, self.preview_canvas.winfo_height())
        target_fps = min(15.0, self._fps())
        self.playback.start(
            self.playhead,
            v.get("width") or 640,
            v.get("height") or 360,
            box_w,
            box_h,
            target_fps,
        )
        if self.audio and self.media.get("audio"):
            started = self.audio.start(self.playhead)
            if not started and not self._audio_warned:
                self._audio_warned = True
                self._log(
                    "Audio preview unavailable — continuing silently "
                    f"({self.audio.last_error or 'unknown reason'})."
                )
        self.playing = True
        self.play_btn.configure(text="⏸ Pause")

    def _stop_playback(self):
        was_playing = self.playing
        self.playing = False
        if self.playback:
            self.playback.stop()
        if self.audio:
            self.audio.stop()
        self.play_btn.configure(text="▶ Play")
        if was_playing:
            # Re-render an exact frame at the paused position.
            self._request_frame()

    # ----------------------------------------------------------- timeline --

    TL_MARGIN = 12

    def _t_to_x(self, t, width):
        dur = self._duration()
        if dur <= 0:
            return self.TL_MARGIN
        usable = max(1, width - 2 * self.TL_MARGIN)
        return self.TL_MARGIN + (t / dur) * usable

    def _x_to_t(self, x, width):
        dur = self._duration()
        usable = max(1, width - 2 * self.TL_MARGIN)
        frac = (x - self.TL_MARGIN) / usable
        return max(0.0, min(dur, frac * dur))

    def _redraw_timeline(self):
        tl = self.timeline
        tl.delete("all")
        w = tl.winfo_width()
        h = tl.winfo_height()
        if w < 30:
            return
        if not self.media:
            tl.create_rectangle(
                self.TL_MARGIN, 22, w - self.TL_MARGIN, 36, fill=TRACK_BG, width=0
            )
            tl.create_text(
                w // 2,
                29,
                text="Load a video to enable the timeline",
                fill=FG_DIM,
                font=UI_FONT_SMALL,
            )
            return

        tl.create_rectangle(
            self.TL_MARGIN, 22, w - self.TL_MARGIN, 36, fill=TRACK_BG, width=0
        )

        for i, cut in enumerate(self.cuts):
            x = self._t_to_x(cut, w)
            selected = i == self.selected_cut
            color = CUT_SELECTED if selected else CUT_COLOR
            tl.create_line(x, 10, x, h - 8, fill=color, width=3 if selected else 2)
            tl.create_polygon(
                x - 5, 4, x + 5, 4, x, 12, fill=color, outline=color
            )

        px = self._t_to_x(self.playhead, w)
        tl.create_line(px, 4, px, h - 4, fill=PLAYHEAD_COLOR, width=2)
        tl.create_polygon(
            px - 6, h - 4, px + 6, h - 4, px, h - 12,
            fill=PLAYHEAD_COLOR, outline=PLAYHEAD_COLOR,
        )

    def _timeline_click(self, event):
        if not self.media:
            return
        w = self.timeline.winfo_width()
        # Marker hit-test first (within 6 px selects the cut).
        for i, cut in enumerate(self.cuts):
            if abs(self._t_to_x(cut, w) - event.x) <= 6:
                self.selected_cut = i
                self._refresh_cuts()
                self._set_playhead(cut)
                return
        if self.selected_cut is not None:
            self.selected_cut = None
            self._refresh_cuts()
        self._set_playhead(self._x_to_t(event.x, w))

    def _timeline_drag(self, event):
        if self.media:
            self._set_playhead(self._x_to_t(event.x, self.timeline.winfo_width()))

    # ---------------------------------------------------------------- cuts --

    def _add_cut(self):
        if not self.media:
            self._log("Load a video before adding cuts.")
            return
        t = self.playhead
        dur = self._duration()
        if not (0.0 < t < dur):
            self._log(
                f"Cut rejected: {fmt_time(t)} — cuts must be strictly inside "
                f"(0, {fmt_time(dur)})."
            )
            return
        if any(abs(t - c) < 0.001 for c in self.cuts):
            self._log(f"Cut rejected: a cut already exists at {fmt_time(t)}.")
            return
        if len(self.cuts) >= MAX_CUTS:
            self._log(
                f"Maximum reached: {MAX_CUTS} cuts / {MAX_CUTS + 1} segments. "
                "Remove a cut before adding another."
            )
            messagebox.showwarning(
                APP_TITLE,
                f"Maximum {MAX_CUTS} cut points ({MAX_CUTS + 1} segments) allowed.",
            )
            return
        self.cuts.append(t)
        self.cuts.sort()
        self.selected_cut = self.cuts.index(t)
        self._log(f"Added cut {self.selected_cut + 1} at {fmt_time(t)}.")
        self._refresh_cuts()
        self._refresh_segments()
        self._redraw_timeline()

    def _remove_cut(self):
        if self.selected_cut is None or not (0 <= self.selected_cut < len(self.cuts)):
            self._log("Select a cut first (click its marker or its row).")
            return
        removed = self.cuts.pop(self.selected_cut)
        self.selected_cut = None
        self._log(f"Removed cut at {fmt_time(removed)}.")
        self._refresh_cuts()
        self._refresh_segments()
        self._redraw_timeline()

    def _refresh_cuts(self):
        self._suppress_cut_apply = True
        try:
            for child in self.cut_rows.winfo_children():
                child.destroy()
            for i, cut in enumerate(self.cuts):
                selected = i == self.selected_cut
                row_bg = PANEL_2 if selected else BG
                row = tk.Frame(self.cut_rows, bg=row_bg)
                row.pack(anchor="w", pady=1, fill=tk.X)
                label = tk.Label(
                    row,
                    text=f"Cut {i + 1}",
                    bg=row_bg,
                    fg=CUT_SELECTED if selected else CUT_COLOR,
                    font=UI_FONT_SMALL,
                    width=6,
                    anchor="w",
                    cursor="hand2",
                )
                label.pack(side=tk.LEFT)
                label.bind("<Button-1>", lambda e, idx=i: self._select_cut(idx))
                entry = self._entry(row, width=14)
                entry.insert(0, fmt_time(cut))
                entry.pack(side=tk.LEFT, padx=4)
                entry.bind(
                    "<Return>", lambda e, idx=i, w=entry: self._apply_cut_edit(idx, w)
                )
                entry.bind(
                    "<FocusOut>",
                    lambda e, idx=i, w=entry: self._apply_cut_edit(idx, w),
                )
                entry.bind("<FocusIn>", lambda e, idx=i: self._select_cut(idx, False))
        finally:
            self._suppress_cut_apply = False
        n = len(self.cuts)
        seg_word = "segment" if n == 0 else "segments"
        self.cut_count_var.set(f"{n} cut{'s' if n != 1 else ''} → {n + 1} {seg_word}")

    def _select_cut(self, index, redraw_rows=True):
        if not (0 <= index < len(self.cuts)):
            return
        if self.selected_cut != index:
            self.selected_cut = index
            if redraw_rows:
                self._refresh_cuts()
            self._redraw_timeline()

    def _apply_cut_edit(self, index, entry):
        if self._suppress_cut_apply or not (0 <= index < len(self.cuts)):
            return
        try:
            text = entry.get()
        except tk.TclError:
            return  # widget already destroyed
        try:
            t = parse_time_str(text)
        except ValueError as exc:
            self._log(f"Cut edit rejected: {exc}")
            try:
                entry.delete(0, tk.END)
                entry.insert(0, fmt_time(self.cuts[index]))
            except tk.TclError:
                pass
            return
        if abs(t - self.cuts[index]) < 0.0005:
            return  # unchanged
        dur = self._duration()
        if not (0.0 < t < dur):
            self._log(
                f"Cut edit rejected: {fmt_time(t)} is outside (0, {fmt_time(dur)})."
            )
            try:
                entry.delete(0, tk.END)
                entry.insert(0, fmt_time(self.cuts[index]))
            except tk.TclError:
                pass
            return
        if any(abs(t - c) < 0.001 for j, c in enumerate(self.cuts) if j != index):
            self._log(f"Cut edit rejected: duplicate cut at {fmt_time(t)}.")
            try:
                entry.delete(0, tk.END)
                entry.insert(0, fmt_time(self.cuts[index]))
            except tk.TclError:
                pass
            return
        self.cuts[index] = t
        self.cuts.sort()
        self.selected_cut = self.cuts.index(t)
        self._log(f"Cut moved to {fmt_time(t)}.")
        self._refresh_cuts()
        self._refresh_segments()
        self._redraw_timeline()

    def _refresh_segments(self):
        self.seg_tree.delete(*self.seg_tree.get_children())
        if not self.media:
            return
        bounds = [0.0] + list(self.cuts) + [self._duration()]
        for i in range(len(bounds) - 1):
            self.seg_tree.insert(
                "",
                tk.END,
                values=(
                    i + 1,
                    fmt_time(bounds[i]),
                    fmt_time(bounds[i + 1]),
                    fmt_time(bounds[i + 1] - bounds[i]),
                ),
            )

    # ---------------------------------------------------------------- split --

    def _mode_changed(self):
        if self.mode_var.get() == "copy":
            self.mode_note_var.set(
                "Copy mode: cut points snap to the nearest keyframe — cuts may "
                "land a few seconds off on long-GOP sources."
            )
        else:
            self.mode_note_var.set("")

    def _start_split(self):
        if self.job_running:
            self._log("A split job is already running.")
            return
        if not self.media:
            self._log("Load a video first.")
            return
        if not self.cuts:
            self._log("Add at least one cut point before splitting.")
            return
        if not self.node_exe:
            self._log("ERROR: node not found on PATH — cannot start the split.")
            return
        self._stop_playback()

        mode = self.mode_var.get()
        at = ",".join(f"{c:.3f}" for c in self.cuts)
        self.job_total_segments = len(self.cuts) + 1
        args = self._cli_cmd("split", self.media["path"], "--at", at, "--mode", mode)

        self.job_running = True
        self.split_btn.configure(state=tk.DISABLED, text="Splitting…")
        self.progress["value"] = 0
        self.progress_var.set(f"Segment 1/{self.job_total_segments} — 0%")
        self._log(f"Starting split: mode={mode}, cuts=[{at}]")
        if mode == "copy":
            self._log(
                "WARNING: copy mode snaps cuts to keyframes — expect up to a few "
                "seconds of drift on long-GOP sources."
            )
        threading.Thread(
            target=self._split_worker, args=(args,), daemon=True
        ).start()

    def _split_worker(self, args):
        kwargs = {}
        if CREATE_NO_WINDOW:
            kwargs["creationflags"] = CREATE_NO_WINDOW
        try:
            proc = subprocess.Popen(
                args,
                stdin=subprocess.DEVNULL,  # no console under pythonw
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                bufsize=1,
                encoding="utf-8",
                errors="replace",
                **kwargs,
            )
        except Exception as exc:
            self.events.put(("log", f"ERROR: failed to start split: {exc}"))
            self.events.put(("job_done", -1))
            return
        self.job_proc = proc
        try:
            for line in proc.stdout:
                line = line.rstrip("\r\n")
                if not line:
                    continue
                if line.startswith("PROGRESS "):
                    parts = line.split()
                    if len(parts) == 3:
                        try:
                            self.events.put(
                                ("progress", int(parts[1]), int(parts[2]))
                            )
                            continue
                        except ValueError:
                            pass
                self.events.put(("log", line))
            code = proc.wait()
        except Exception as exc:
            self.events.put(("log", f"ERROR: lost contact with split job: {exc}"))
            code = -1
        finally:
            self.job_proc = None
        self.events.put(("job_done", code))

    def _on_progress(self, seg, pct):
        total = max(1, self.job_total_segments)
        seg = max(1, min(total, seg))
        overall = ((seg - 1) + pct / 100.0) / total * 100.0
        self.progress["value"] = overall
        self.progress_var.set(f"Segment {seg}/{total} — {pct}%")

    def _on_job_done(self, code):
        self.job_running = False
        self.split_btn.configure(state=tk.NORMAL, text="Split video")
        if code == 0:
            self.progress["value"] = 100
            self.progress_var.set("Done")
            self._log("Split finished successfully — files are in ./output/.")
        else:
            self.progress_var.set("Failed")
            self._log(f"Split FAILED (exit code {code}) — see log above.")

    # -------------------------------------------------------------- console --

    def _log(self, message):
        self.console.configure(state=tk.NORMAL)
        self.console.insert(tk.END, message + "\n")
        self.console.see(tk.END)
        self.console.configure(state=tk.DISABLED)

    def _clear_log(self):
        self.console.configure(state=tk.NORMAL)
        self.console.delete("1.0", tk.END)
        self.console.configure(state=tk.DISABLED)

    # ---------------------------------------------------------- event pump --

    def _poll_events(self):
        latest_play_frame = None
        try:
            while True:
                event = self.events.get_nowait()
                kind = event[0]
                if kind == "log":
                    self._log(event[1])
                elif kind == "bins":
                    self.bins = event[1]
                    if event[2]:
                        self._log(event[2])
                    self._log(
                        f"Engine ready — ffmpeg: {self.bins['ffmpeg']}\n"
                        f"               ffprobe: {self.bins['ffprobe']}"
                    )
                    if self.media and not self.frame_server:
                        self._wire_preview()
                elif kind == "probe":
                    self._on_probe(event[1])
                elif kind == "frame":
                    gen, result, error = event[1], event[2], event[3]
                    if error:
                        self._log(f"Preview: {error}")
                    elif result and result[0] == self._frame_gen:
                        self._show_image(result[1])
                elif kind == "play":
                    sub, payload = event[1], event[2]
                    if sub == "frame":
                        latest_play_frame = payload
                    elif sub == "eof":
                        if self.playing:
                            self._stop_playback()
                            self._log("Playback reached end of file.")
                    elif sub == "error":
                        self._log(f"Playback: {payload}")
                        if self.playing:
                            self._stop_playback()
                elif kind == "progress":
                    self._on_progress(event[1], event[2])
                elif kind == "job_done":
                    self._on_job_done(event[1])
        except queue.Empty:
            pass
        except Exception as exc:
            # Never let one bad event kill the pump.
            try:
                self._log(f"Internal event error: {exc}")
            except Exception:
                pass

        if latest_play_frame is not None and self.playing:
            t, img = latest_play_frame
            self._set_playhead(t, from_playback=True)
            self._show_image(img)

        self.after(50, self._poll_events)

    # ------------------------------------------------------------- shutdown --

    def _on_close(self):
        if self.job_running:
            if not messagebox.askyesno(
                APP_TITLE,
                "A split job is still running.\nQuit anyway and terminate it?",
            ):
                return
            proc = self.job_proc
            if proc is not None:
                try:
                    proc.kill()
                except Exception:
                    pass
        self._stop_playback()
        self.scrub_worker.stop()
        self.destroy()


def main():
    # Must happen BEFORE the Tk root exists, or the Windows taskbar groups
    # the window under python/pythonw and shows the Python icon.
    icons.set_app_user_model_id()
    app = MediaSplitterApp()
    app.mainloop()


if __name__ == "__main__":
    main()
