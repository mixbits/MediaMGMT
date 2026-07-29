#!/usr/bin/env python3
"""
MediaMerge GUI shell — branded Tk window with taskbar/dock icon.

Hosts the same merge/queue actions as the Node CLI, so Windows and Linux
show images/icon.ico (Windows) / images/icon.png (Linux) on the window
and taskbar/dock instead of a generic interpreter icon.
"""

from __future__ import annotations

import os
import queue
import subprocess
import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, scrolledtext, ttk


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

# Ensure project python/ is importable when launched as a script
_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

from icons import ICON_PNG, apply_window_icon, project_root  # noqa: E402

ROOT = project_root()
NODE_CLI = ROOT / "cli" / "index.js"

# Launched from pythonw (no console), child console apps like node.exe would
# otherwise pop their own console window per job.
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0


def find_node() -> str:
    return "node"


def ensure_project_dirs() -> None:
    """MediaMerge.lnk launches the GUI directly, skipping app.bat's mkdir steps."""
    try:
        (ROOT / "output").mkdir(exist_ok=True)
        (ROOT / "batch").mkdir(exist_ok=True)
        queue_file = ROOT / "batch" / "queue.txt"
        if not queue_file.exists():
            queue_file.touch()
    except OSError:
        pass


class MediaMergeApp(tk.Tk):
    def __init__(self) -> None:
        # className sets WM_CLASS so Linux docks match StartupWMClass=MediaMerge
        super().__init__(className="MediaMerge")
        self.title("MediaMerge")
        self.minsize(720, 480)
        self.geometry("860x560")
        self.configure(bg="#111111")

        self._icon_photo = apply_window_icon(self)
        self._log_queue: queue.Queue[str] = queue.Queue()
        self._worker: subprocess.Popen[str] | None = None

        self._build_ui()
        self.after(80, self._drain_log_queue)
        self.protocol("WM_DELETE_WINDOW", self._on_close)

        if not NODE_CLI.is_file():
            self._append("ERROR: cli/index.js missing. Is the project complete?\n")
        if not (ROOT / "node_modules").is_dir():
            self._append("WARNING: node_modules missing — run deploy.ps1 / deploy.sh first.\n")

    def _build_ui(self) -> None:
        header = tk.Frame(self, bg="#111111")
        header.pack(fill=tk.X, padx=12, pady=(12, 6))

        if self._icon_photo is not None:
            badge = tk.Label(header, image=self._icon_photo, bg="#111111")
            badge.image = self._icon_photo  # keep reference
            badge.pack(side=tk.LEFT, padx=(0, 12))

        titles = tk.Frame(header, bg="#111111")
        titles.pack(side=tk.LEFT, fill=tk.Y)
        tk.Label(
            titles,
            text="MediaMerge",
            fg="#f5f5f5",
            bg="#111111",
            font=("Segoe UI", 18, "bold"),
        ).pack(anchor="w")
        tk.Label(
            titles,
            text="Validate · choose strategy · merge",
            fg="#aaaaaa",
            bg="#111111",
            font=("Segoe UI", 10),
        ).pack(anchor="w")

        toolbar = ttk.Frame(self)
        toolbar.pack(fill=tk.X, padx=12, pady=6)

        ttk.Button(toolbar, text="Merge files…", command=self.merge_files).pack(
            side=tk.LEFT, padx=(0, 6)
        )
        ttk.Button(toolbar, text="Process queue", command=self.process_queue).pack(
            side=tk.LEFT, padx=(0, 6)
        )
        ttk.Button(toolbar, text="Show queue", command=self.show_queue).pack(
            side=tk.LEFT, padx=(0, 6)
        )
        ttk.Button(toolbar, text="Help", command=self.show_help).pack(
            side=tk.LEFT, padx=(0, 6)
        )
        ttk.Button(toolbar, text="Clear log", command=self.clear_log).pack(
            side=tk.LEFT, padx=(0, 6)
        )

        self.log = scrolledtext.ScrolledText(
            self,
            wrap=tk.WORD,
            bg="#1a1a1a",
            fg="#e8e8e8",
            insertbackground="#ffffff",
            font=("Consolas", 10),
            relief=tk.FLAT,
            borderwidth=0,
        )
        self.log.pack(fill=tk.BOTH, expand=True, padx=12, pady=(0, 8))
        self.log.configure(state=tk.DISABLED)

        cmd_row = ttk.Frame(self)
        cmd_row.pack(fill=tk.X, padx=12, pady=(0, 12))
        ttk.Label(cmd_row, text="CLI args").pack(side=tk.LEFT)
        self.cmd_var = tk.StringVar()
        entry = ttk.Entry(cmd_row, textvariable=self.cmd_var)
        entry.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=8)
        entry.bind("<Return>", lambda _e: self.run_typed_command())
        ttk.Button(cmd_row, text="Run", command=self.run_typed_command).pack(side=tk.LEFT)

        self._append(
            "MediaMerge GUI ready.\n"
            f"Icons: {ICON_PNG.name} (Linux/branding) · icon.ico (Windows taskbar)\n"
            "Use the buttons above, or type CLI args (e.g. queue-show) and press Run.\n\n"
        )

    def _append(self, text: str) -> None:
        self.log.configure(state=tk.NORMAL)
        self.log.insert(tk.END, text)
        self.log.see(tk.END)
        self.log.configure(state=tk.DISABLED)

    def clear_log(self) -> None:
        self.log.configure(state=tk.NORMAL)
        self.log.delete("1.0", tk.END)
        self.log.configure(state=tk.DISABLED)

    def _drain_log_queue(self) -> None:
        try:
            while True:
                self._append(self._log_queue.get_nowait())
        except queue.Empty:
            pass
        self.after(80, self._drain_log_queue)

    def _run_node(self, args: list[str], title: str) -> None:
        if self._worker and self._worker.poll() is None:
            messagebox.showwarning("Busy", "A merge/CLI job is already running.")
            return

        cmd = [find_node(), str(NODE_CLI), *args]
        self._append(f"\n—— {title} ——\n$ {' '.join(cmd)}\n")

        def worker() -> None:
            try:
                proc = subprocess.Popen(
                    cmd,
                    cwd=str(ROOT),
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    env={**os.environ},
                    creationflags=NO_WINDOW,
                )
                self._worker = proc
                assert proc.stdout is not None
                for line in proc.stdout:
                    self._log_queue.put(line)
                code = proc.wait()
                self._log_queue.put(f"\n[exit {code}]\n")
            except FileNotFoundError:
                self._log_queue.put(
                    "ERROR: node not found on PATH. Install Node.js and re-run deploy.\n"
                )
            except Exception as exc:
                self._log_queue.put(f"ERROR: {exc}\n")
            finally:
                self._worker = None

        threading.Thread(target=worker, daemon=True).start()

    def merge_files(self) -> None:
        paths = filedialog.askopenfilenames(
            title="Select videos to merge (order = selection order where supported)",
            filetypes=[
                ("Video files", "*.mkv *.mp4 *.mov *.avi *.webm *.m4v *.ts *.mts *.flv *.wmv *.mpg *.mpeg"),
                ("All files", "*.*"),
            ],
            initialdir=str(ROOT),
        )
        if not paths:
            return
        if len(paths) < 2:
            messagebox.showinfo("MediaMerge", "Select at least two video files.")
            return
        self._run_node(["merge", *paths], "Merge files")

    def process_queue(self) -> None:
        self._run_node(["queue"], "Process batch queue")

    def show_queue(self) -> None:
        self._run_node(["queue-show"], "Show queue")

    def show_help(self) -> None:
        self._run_node(["help"], "Help")

    def run_typed_command(self) -> None:
        raw = self.cmd_var.get().strip()
        if not raw:
            return
        # Simple split; paths with spaces should use the Merge files button
        args = raw.split()
        self.cmd_var.set("")
        self._run_node(args, f"CLI: {raw}")

    def _on_close(self) -> None:
        if self._worker and self._worker.poll() is None:
            if not messagebox.askyesno("Quit", "A job is still running. Quit anyway?"):
                return
            try:
                self._worker.terminate()
            except Exception:
                pass
        self.destroy()


def main() -> None:
    # Headless passthrough: python app_window.py --cli merge a b
    if len(sys.argv) > 1 and sys.argv[1] in ("--cli", "--no-gui"):
        cmd = [find_node(), str(NODE_CLI), *sys.argv[2:]]
        raise SystemExit(subprocess.call(cmd, cwd=str(ROOT)))

    ensure_project_dirs()
    app = MediaMergeApp()
    app.mainloop()


if __name__ == "__main__":
    main()
