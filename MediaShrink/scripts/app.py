"""
MediaShrink — desktop compressor (Windows / Linux)
1080P H.265 (HEVC) 10-bit 5.1 with Tkinter GUI.
"""

from __future__ import annotations

import os
import queue
import sys
import threading
import traceback
import webbrowser
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox, ttk


def _ensure_tcl_env() -> None:
    """Repair Tcl/Tk discovery for venvs that do not inherit it.

    Python 3.13 venvs on Windows do not propagate TCL_LIBRARY / TK_LIBRARY, so
    `import tkinter` succeeds but constructing `Tk()` dies with
    "Can't find a usable init.tcl" - Tcl falls back to a Unix-style search
    (<base>/lib/tcl8.6) instead of the Windows layout (<base>/tcl/tcl8.6).
    Points the variables at the BASE interpreter's tcl tree; no-op elsewhere.
    """
    import os as _os
    import sys as _sys
    from pathlib import Path as _Path

    _base = _Path(getattr(_sys, "base_prefix", _sys.prefix))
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

# This file lives in scripts/, so the project root is TWO levels up. Every path
# below hangs off ROOT - getting this wrong sends images/, media/, output/ and
# logs/ lookups into scripts/ instead of the project root.
SCRIPTS_DIR = Path(__file__).resolve().parent
ROOT = SCRIPTS_DIR.parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from compressor import (  # noqa: E402  — scripts/ is added to path above
    BinaryResolver,
    EncodeJob,
    EncodeSettings,
    collect_inputs,
    crf_label,
    estimate_output_bytes,
    format_bytes,
    probe_media,
    slider_to_crf,
)

ICON_ICO = ROOT / "images" / "icon.ico"
ICON_PNG = ROOT / "images" / "icon.png"
DEFAULT_MEDIA = ROOT / "media"
DEFAULT_OUTPUT = ROOT / "output"
LOG_DIR = ROOT / "logs"
APP_USER_MODEL_ID = "mediashrink.app.1.0"


def _set_windows_app_id() -> None:
    """So the taskbar does not inherit the generic pythonw.exe icon."""
    if sys.platform != "win32":
        return
    try:
        import ctypes

        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_USER_MODEL_ID)
    except Exception:
        pass


class MediaShrinkApp(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title("MediaShrink")
        self.minsize(780, 620)
        self.geometry("860x680")
        self.configure(bg="#1a1d23")

        self.bins = BinaryResolver(ROOT)
        self._worker: threading.Thread | None = None
        self._job: EncodeJob | None = None
        self._cancel_flag = threading.Event()
        self._ui_queue: queue.Queue = queue.Queue()
        self._busy = False

        self._apply_icon()
        self._build_style()
        self._build_ui()
        self._seed_defaults()
        self.after(100, self._drain_queue)
        self.protocol("WM_DELETE_WINDOW", self._on_close)

        # Verify binaries early (non-fatal toast in status).
        self.after(200, self._warmup_bins)

    def _apply_icon(self) -> None:
        # Windows: .ico for title bar / taskbar via AppUserModelID
        if ICON_ICO.exists():
            ico = str(ICON_ICO.resolve())
            try:
                self.iconbitmap(ico)
            except tk.TclError:
                try:
                    self.iconbitmap(default=ico)
                except tk.TclError:
                    pass
            self.after(50, lambda: self._reapply_icon(ico))

        # Linux / fallback: PNG via iconphoto (skip if Tk cannot load a huge PNG)
        if ICON_PNG.exists():
            try:
                self._icon_img = tk.PhotoImage(file=str(ICON_PNG))
                # Downscale if extremely large so Tk stays happy.
                w, h = self._icon_img.width(), self._icon_img.height()
                if w > 256 or h > 256:
                    factor = max(int(w / 256), int(h / 256), 1)
                    self._icon_img = self._icon_img.subsample(factor, factor)
                self.iconphoto(True, self._icon_img)
            except tk.TclError:
                pass

    def _reapply_icon(self, ico: str) -> None:
        try:
            self.iconbitmap(ico)
        except tk.TclError:
            pass
        try:
            self.wm_iconbitmap(ico)
        except tk.TclError:
            pass

    def _build_style(self) -> None:
        style = ttk.Style(self)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass

        bg = "#1a1d23"
        panel = "#232833"
        fg = "#e8eaed"
        muted = "#9aa3b2"
        accent = "#3d8bfd"
        track = "#2e3440"

        style.configure(".", background=bg, foreground=fg, fieldbackground=panel)
        style.configure("TFrame", background=bg)
        style.configure("Card.TFrame", background=panel)
        style.configure("TLabel", background=bg, foreground=fg, font=("Segoe UI", 10))
        style.configure("Muted.TLabel", background=bg, foreground=muted, font=("Segoe UI", 9))
        style.configure("Header.TLabel", background=bg, foreground=fg, font=("Segoe UI Semibold", 16))
        style.configure("Sub.TLabel", background=bg, foreground=muted, font=("Segoe UI", 10))
        style.configure("Card.TLabel", background=panel, foreground=fg, font=("Segoe UI", 10))
        style.configure("CardMuted.TLabel", background=panel, foreground=muted, font=("Segoe UI", 9))
        style.configure("TButton", font=("Segoe UI", 10), padding=6)
        style.configure("Accent.TButton", font=("Segoe UI Semibold", 10), padding=8)
        style.configure("TEntry", fieldbackground=panel, foreground=fg, insertcolor=fg)
        style.configure("Horizontal.TScale", background=bg, troughcolor=track)
        style.configure(
            "Green.Horizontal.TProgressbar",
            troughcolor=track,
            background=accent,
            bordercolor=track,
            lightcolor=accent,
            darkcolor=accent,
        )
        style.configure("TLabelframe", background=panel, foreground=fg)
        style.configure("TLabelframe.Label", background=panel, foreground=fg, font=("Segoe UI Semibold", 10))
        style.map("TButton", background=[("active", "#2a3140")])

        self._colors = {"bg": bg, "panel": panel, "fg": fg, "muted": muted, "accent": accent}

    def _build_ui(self) -> None:
        pad = {"padx": 16, "pady": 8}
        root = ttk.Frame(self)
        root.pack(fill=tk.BOTH, expand=True)

        # Header
        header = ttk.Frame(root)
        header.pack(fill=tk.X, **pad)
        ttk.Label(header, text="MediaShrink", style="Header.TLabel").pack(anchor="w")
        ttk.Label(
            header,
            text="Compress to 1080P H.265 (HEVC) 10-bit 5.1 — Windows & Linux",
            style="Sub.TLabel",
        ).pack(anchor="w")

        # Input row
        input_frame = ttk.LabelFrame(root, text="Source", padding=12)
        input_frame.pack(fill=tk.X, padx=16, pady=6)

        self.input_var = tk.StringVar()
        entry = ttk.Entry(input_frame, textvariable=self.input_var)
        entry.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 8))
        entry.bind("<KeyRelease>", lambda _e: self._schedule_estimate())
        entry.bind("<FocusOut>", lambda _e: self._schedule_estimate())

        ttk.Button(input_frame, text="Browse file…", command=self._browse_file).pack(side=tk.LEFT, padx=2)
        ttk.Button(input_frame, text="Browse folder…", command=self._browse_folder).pack(side=tk.LEFT, padx=2)

        # Output row
        out_frame = ttk.LabelFrame(root, text="Output folder", padding=12)
        out_frame.pack(fill=tk.X, padx=16, pady=6)
        self.output_var = tk.StringVar(value=str(DEFAULT_OUTPUT))
        ttk.Entry(out_frame, textvariable=self.output_var).pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 8))
        ttk.Button(out_frame, text="Browse…", command=self._browse_output).pack(side=tk.LEFT)
        ttk.Button(out_frame, text="Open folder", command=self._open_output).pack(side=tk.LEFT, padx=(6, 0))

        # Compression card
        comp = ttk.LabelFrame(root, text="Compression (always 1080P · HEVC · 10-bit · 5.1)", padding=12)
        comp.pack(fill=tk.X, padx=16, pady=6)

        slider_row = ttk.Frame(comp, style="Card.TFrame")
        slider_row.pack(fill=tk.X)
        ttk.Label(slider_row, text="Least", style="CardMuted.TLabel").pack(side=tk.LEFT)
        self.slider_var = tk.DoubleVar(value=40)  # ~CRF 22.4 balanced-leaning
        self.slider = ttk.Scale(
            slider_row,
            from_=0,
            to=100,
            orient=tk.HORIZONTAL,
            variable=self.slider_var,
            command=self._on_slider,
        )
        self.slider.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=10)
        ttk.Label(slider_row, text="Most", style="CardMuted.TLabel").pack(side=tk.LEFT)

        self.crf_var = tk.StringVar(value="")
        self.estimate_var = tk.StringVar(value="Estimated output: —")
        self.source_info_var = tk.StringVar(value="Select a media file or folder to begin.")
        ttk.Label(comp, textvariable=self.crf_var, style="Card.TLabel").pack(anchor="w", pady=(10, 2))
        ttk.Label(comp, textvariable=self.estimate_var, style="Card.TLabel").pack(anchor="w")
        ttk.Label(comp, textvariable=self.source_info_var, style="CardMuted.TLabel").pack(anchor="w", pady=(6, 0))

        # Actions
        actions = ttk.Frame(root)
        actions.pack(fill=tk.X, padx=16, pady=8)
        self.start_btn = ttk.Button(actions, text="Start compression", style="Accent.TButton", command=self._start)
        self.start_btn.pack(side=tk.LEFT)
        self.cancel_btn = ttk.Button(actions, text="Cancel", command=self._cancel, state=tk.DISABLED)
        self.cancel_btn.pack(side=tk.LEFT, padx=8)
        ttk.Button(actions, text="Refresh estimate", command=self._refresh_estimate).pack(side=tk.LEFT)

        # Progress
        prog = ttk.LabelFrame(root, text="Progress", padding=12)
        prog.pack(fill=tk.X, padx=16, pady=6)
        self.progress = ttk.Progressbar(prog, style="Green.Horizontal.TProgressbar", mode="determinate", maximum=100)
        self.progress.pack(fill=tk.X)
        self.status_var = tk.StringVar(value="Ready.")
        ttk.Label(prog, textvariable=self.status_var, style="CardMuted.TLabel").pack(anchor="w", pady=(8, 0))

        # Log
        log_frame = ttk.LabelFrame(root, text="Activity", padding=8)
        log_frame.pack(fill=tk.BOTH, expand=True, padx=16, pady=(6, 16))
        self.log = tk.Text(
            log_frame,
            height=10,
            wrap=tk.WORD,
            bg="#12151a",
            fg="#d7dde8",
            insertbackground="#d7dde8",
            relief=tk.FLAT,
            font=("Consolas", 9),
        )
        self.log.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scroll = ttk.Scrollbar(log_frame, command=self.log.yview)
        scroll.pack(side=tk.RIGHT, fill=tk.Y)
        self.log.configure(yscrollcommand=scroll.set, state=tk.DISABLED)

        self._on_slider(self.slider_var.get())

    def _seed_defaults(self) -> None:
        DEFAULT_OUTPUT.mkdir(parents=True, exist_ok=True)
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        if DEFAULT_MEDIA.exists():
            videos = collect_inputs(str(DEFAULT_MEDIA))
            if videos:
                # Prefer folder so both sample movies can be queued together.
                self.input_var.set(str(DEFAULT_MEDIA))
                self._schedule_estimate()

    def _append_log(self, message: str) -> None:
        self.log.configure(state=tk.NORMAL)
        self.log.insert(tk.END, message.rstrip() + "\n")
        self.log.see(tk.END)
        self.log.configure(state=tk.DISABLED)

    def _warmup_bins(self) -> None:
        try:
            ffmpeg, ffprobe = self.bins.resolve()
            self._append_log(f"FFmpeg ready: {ffmpeg}")
            self._append_log(f"FFprobe ready: {ffprobe}")
            self.status_var.set("Ready — binaries resolved.")
        except Exception as exc:  # noqa: BLE001
            self.status_var.set("FFmpeg not ready — run deploy.ps1")
            self._append_log(f"Binary resolve error: {exc}")
            messagebox.showwarning(
                "Setup needed",
                "FFmpeg binaries were not found.\n\nRun deploy.ps1 once, then relaunch app.bat.",
            )

    def _browse_file(self) -> None:
        path = filedialog.askopenfilename(
            title="Select media file",
            initialdir=str(DEFAULT_MEDIA if DEFAULT_MEDIA.exists() else ROOT),
            filetypes=[
                ("Video files", "*.mkv *.mp4 *.m4v *.mov *.avi *.wmv *.webm *.ts *.m2ts"),
                ("All files", "*.*"),
            ],
        )
        if path:
            self.input_var.set(path)
            self._refresh_estimate()

    def _browse_folder(self) -> None:
        path = filedialog.askdirectory(
            title="Select folder of media files",
            initialdir=str(DEFAULT_MEDIA if DEFAULT_MEDIA.exists() else ROOT),
        )
        if path:
            self.input_var.set(path)
            self._refresh_estimate()

    def _browse_output(self) -> None:
        path = filedialog.askdirectory(title="Select output folder", initialdir=self.output_var.get() or str(DEFAULT_OUTPUT))
        if path:
            self.output_var.set(path)

    def _open_output(self) -> None:
        out = Path(self.output_var.get().strip() or str(DEFAULT_OUTPUT))
        out.mkdir(parents=True, exist_ok=True)
        webbrowser.open(out.as_uri())

    def _on_slider(self, _value: object = None) -> None:
        crf = slider_to_crf(self.slider_var.get())
        self.crf_var.set(f"CRF {crf:.1f} — {crf_label(crf)} (slider {int(self.slider_var.get())}/100)")
        self._schedule_estimate()

    def _schedule_estimate(self) -> None:
        # Debounce rapid slider / typing updates.
        if hasattr(self, "_estimate_after_id"):
            self.after_cancel(self._estimate_after_id)
        self._estimate_after_id = self.after(250, self._refresh_estimate)

    def _refresh_estimate(self) -> None:
        paths = collect_inputs(self.input_var.get())
        if not paths:
            self.estimate_var.set("Estimated output: —")
            self.source_info_var.set("Select a media file or folder to begin.")
            return

        try:
            _, ffprobe = self.bins.resolve()
        except Exception as exc:  # noqa: BLE001
            self.estimate_var.set("Estimated output: unavailable (FFmpeg not ready)")
            self.source_info_var.set(str(exc))
            return

        crf = slider_to_crf(self.slider_var.get())
        total_in = 0
        total_out = 0
        lines = []
        try:
            for path in paths:
                info = probe_media(ffprobe, path)
                est = estimate_output_bytes(info, crf)
                total_in += info.size_bytes
                total_out += est
                lines.append(
                    f"{path.name}: {info.width}x{info.height} · {format_bytes(info.size_bytes)} → ~{format_bytes(est)}"
                )
        except Exception as exc:  # noqa: BLE001
            self.estimate_var.set("Estimated output: probe failed")
            self.source_info_var.set(str(exc))
            return

        saved = total_in - total_out
        if saved >= 0:
            pct = (saved / total_in) * 100 if total_in else 0
            self.estimate_var.set(
                f"Estimated output: ~{format_bytes(total_out)} "
                f"(from {format_bytes(total_in)}, ~{pct:.0f}% smaller / saves ~{format_bytes(saved)}; approx.)"
            )
        else:
            self.estimate_var.set(
                f"Estimated output: ~{format_bytes(total_out)} "
                f"(from {format_bytes(total_in)} - source may already be efficient; "
                f"slide toward Most to shrink further; approx.)"
            )
        count = len(paths)
        self.source_info_var.set(f"{count} file(s) queued. " + " | ".join(lines[:3]) + (" …" if count > 3 else ""))

    def _set_busy(self, busy: bool) -> None:
        self._busy = busy
        state = tk.DISABLED if busy else tk.NORMAL
        self.start_btn.configure(state=state)
        self.cancel_btn.configure(state=tk.NORMAL if busy else tk.DISABLED)
        self.slider.configure(state=state)

    def _start(self) -> None:
        if self._busy:
            return
        paths = collect_inputs(self.input_var.get())
        if not paths:
            messagebox.showinfo("No media", "Choose a video file or a folder that contains videos.")
            return
        out = Path(self.output_var.get().strip() or str(DEFAULT_OUTPUT))
        try:
            out.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            messagebox.showerror("Output folder", str(exc))
            return

        try:
            self.bins.resolve()
        except Exception as exc:  # noqa: BLE001
            messagebox.showerror("FFmpeg missing", f"{exc}\n\nRun deploy.ps1 first.")
            return

        crf = slider_to_crf(self.slider_var.get())
        settings = EncodeSettings(crf=crf, output_dir=out)
        self._cancel_flag.clear()
        self.progress["value"] = 0
        self._set_busy(True)
        self.status_var.set("Starting…")
        self._append_log(f"Queue: {len(paths)} file(s) @ CRF {crf:.1f}")

        def worker() -> None:
            completed = []
            try:
                for index, path in enumerate(paths):
                    if self._cancel_flag.is_set():
                        raise RuntimeError("Cancelled by user")

                    def on_progress(frac: float, msg: str, idx=index, total=len(paths)) -> None:
                        overall = (idx + frac) / total
                        self._ui_queue.put(("progress", overall * 100, msg))

                    def on_log(msg: str) -> None:
                        self._ui_queue.put(("log", msg))

                    job = EncodeJob(
                        binaries=self.bins,
                        source=path,
                        settings=settings,
                        on_progress=on_progress,
                        on_log=on_log,
                    )
                    self._job = job
                    result = job.run()
                    completed.append(result)
                    self._ui_queue.put(("log", f"Wrote {result} ({format_bytes(result.stat().st_size)})"))

                self._ui_queue.put(("done", completed))
            except Exception as exc:  # noqa: BLE001
                self._ui_queue.put(("error", str(exc), traceback.format_exc()))

        self._worker = threading.Thread(target=worker, daemon=True)
        self._worker.start()

    def _cancel(self) -> None:
        self._cancel_flag.set()
        if self._job:
            self._job.cancel()
        self.status_var.set("Cancelling…")
        self._append_log("Cancel requested…")

    def _drain_queue(self) -> None:
        try:
            while True:
                item = self._ui_queue.get_nowait()
                kind = item[0]
                if kind == "progress":
                    _, value, msg = item
                    self.progress["value"] = value
                    self.status_var.set(msg)
                elif kind == "log":
                    self._append_log(item[1])
                elif kind == "done":
                    completed = item[1]
                    self._set_busy(False)
                    self.progress["value"] = 100
                    self.status_var.set(f"Done — {len(completed)} file(s) written.")
                    self._append_log("All jobs finished.")
                    messagebox.showinfo(
                        "Compression complete",
                        f"Created {len(completed)} file(s) in:\n{self.output_var.get()}",
                    )
                elif kind == "error":
                    _, message, tb = item
                    self._set_busy(False)
                    self.status_var.set("Error — see activity log")
                    self._append_log(message)
                    if "Cancelled" not in message:
                        self._append_log(tb)
                        messagebox.showerror("Encode failed", message)
                    else:
                        self.status_var.set("Cancelled.")
                        self.progress["value"] = 0
        except queue.Empty:
            pass
        self.after(100, self._drain_queue)

    def _on_close(self) -> None:
        if self._busy:
            if not messagebox.askyesno("Quit", "A compression is running. Cancel and exit?"):
                return
            self._cancel()
        self.destroy()


def main() -> None:
    # Ensure working directory is project root (important when launched via shortcut).
    os.chdir(ROOT)
    _set_windows_app_id()
    app = MediaShrinkApp()
    app.mainloop()
    # Explicit exit so any lingering non-daemon work cannot keep pythonw alive.
    sys.exit(0)


if __name__ == "__main__":
    main()
