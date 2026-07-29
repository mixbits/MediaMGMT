"""ffmpeg-backed preview helpers for the MediaSplitter GUI.

Everything here decodes with the project-bundled ffmpeg — never an OS media
player or Qt multimedia — so old AVI/mpeg4 sources preview exactly as well
as they split.

Components:
    FrameServer       single-frame extraction (PNG over a pipe) for scrubbing
    ScrubWorker       latest-request-wins background worker (debounces seeks)
    PlaybackStreamer  sequential rawvideo frames for Play mode (best-effort fps)
    AudioPreview      decoded-PCM audio playback via sounddevice (optional —
                      degrades to silent preview when sounddevice is missing)

Threading contract: all classes deliver results through caller-supplied
callbacks that are invoked on worker threads. The GUI passes queue.put-style
callbacks and drains them with Tk `after()` polling. Nothing here touches Tk.
"""

import io
import subprocess
import sys
import threading

# Optional audio stack — the GUI must keep working without it.
try:
    import sounddevice as _sd

    _SD_IMPORT_ERROR = None
except Exception as _exc:  # pragma: no cover - environment dependent
    _sd = None
    _SD_IMPORT_ERROR = str(_exc)

CREATE_NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0

AUDIO_RATE = 48000
AUDIO_CHANNELS = 2
AUDIO_BYTES_PER_FRAME = AUDIO_CHANNELS * 4  # float32
AUDIO_CHUNK = AUDIO_RATE * AUDIO_BYTES_PER_FRAME // 10  # ~100 ms


class PreviewError(RuntimeError):
    pass


def _popen_kwargs():
    kwargs = {"stdin": subprocess.DEVNULL}
    if CREATE_NO_WINDOW:
        kwargs["creationflags"] = CREATE_NO_WINDOW
    return kwargs


def fit_size(src_w, src_h, box_w, box_h):
    """Largest (w, h) that fits src aspect inside the box; even, >= 2."""
    src_w = max(1, int(src_w))
    src_h = max(1, int(src_h))
    box_w = max(2, int(box_w))
    box_h = max(2, int(box_h))
    scale = min(box_w / src_w, box_h / src_h)
    w = max(2, int(src_w * scale) // 2 * 2)
    h = max(2, int(src_h * scale) // 2 * 2)
    return w, h


class FrameServer:
    """Extract one frame at time t as a PIL image, scaled to fit a box."""

    def __init__(self, ffmpeg, source):
        self.ffmpeg = ffmpeg
        self.source = source

    def render(self, t, box_w, box_h):
        from PIL import Image  # deferred so a missing Pillow fails gracefully

        w = max(16, int(box_w))
        h = max(16, int(box_h))
        args = [
            self.ffmpeg,
            "-hide_banner", "-loglevel", "error",
            "-ss", f"{max(0.0, t):.3f}",
            "-i", self.source,
            "-frames:v", "1",
            "-vf", f"scale={w}:{h}:force_original_aspect_ratio=decrease",
            "-f", "image2pipe",
            "-vcodec", "png",
            "pipe:1",
        ]
        result = subprocess.run(
            args, capture_output=True, timeout=30, **_popen_kwargs()
        )
        if result.returncode != 0 or not result.stdout:
            stderr = (result.stderr or b"").decode("utf-8", "replace").strip()
            tail = "\n".join(stderr.splitlines()[-4:]) or "no frame produced"
            raise PreviewError(f"frame render failed at t={t:.3f}s: {tail}")
        img = Image.open(io.BytesIO(result.stdout))
        img.load()
        return img


class ScrubWorker:
    """Background worker that only ever renders the LATEST requested job.

    request() replaces any not-yet-started job, so dragging the timeline
    queues at most one pending render instead of a backlog.
    """

    def __init__(self, work_fn, deliver):
        """work_fn(job) -> result (worker thread); deliver(job, result, error)."""
        self._work_fn = work_fn
        self._deliver = deliver
        self._cond = threading.Condition()
        self._pending = None
        self._stopped = False
        self._thread = threading.Thread(
            target=self._run, name="mediasplitter-scrub", daemon=True
        )
        self._thread.start()

    def request(self, job):
        with self._cond:
            self._pending = job
            self._cond.notify()

    def stop(self):
        with self._cond:
            self._stopped = True
            self._cond.notify()

    def _run(self):
        while True:
            with self._cond:
                while self._pending is None and not self._stopped:
                    self._cond.wait()
                if self._stopped:
                    return
                job = self._pending
                self._pending = None
            try:
                result = self._work_fn(job)
                self._deliver(job, result, None)
            except Exception as exc:
                self._deliver(job, None, str(exc))


class PlaybackStreamer:
    """Sequential frame playback: one ffmpeg process piping rawvideo RGB24.

    Frames are paced against the wall clock at the target fps (best effort)
    and handed to `deliver(kind, payload)` on the reader thread:
        deliver("frame", (t_seconds, pil_image))
        deliver("eof", None)      natural end of stream
        deliver("error", message)
    """

    def __init__(self, ffmpeg, source, deliver):
        self.ffmpeg = ffmpeg
        self.source = source
        self.deliver = deliver
        self._proc = None
        self._thread = None
        self._stop_flag = threading.Event()

    def start(self, t0, src_w, src_h, box_w, box_h, fps):
        from PIL import Image

        self.stop()
        self._stop_flag.clear()
        w, h = fit_size(src_w, src_h, box_w, box_h)
        fps = max(5.0, min(15.0, float(fps or 15.0)))
        args = [
            self.ffmpeg,
            "-hide_banner", "-loglevel", "error",
            "-ss", f"{max(0.0, t0):.3f}",
            "-i", self.source,
            "-vf", f"scale={w}:{h},fps={fps:.3f}",
            "-f", "rawvideo",
            "-pix_fmt", "rgb24",
            "pipe:1",
        ]
        try:
            self._proc = subprocess.Popen(
                args,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                **_popen_kwargs(),
            )
        except Exception as exc:
            self.deliver("error", f"playback start failed: {exc}")
            return

        frame_bytes = w * h * 3
        proc = self._proc
        stop_flag = self._stop_flag
        deliver = self.deliver

        def reader():
            import time as _time

            wall_start = _time.monotonic()
            index = 0
            try:
                while not stop_flag.is_set():
                    data = proc.stdout.read(frame_bytes)
                    if not data or len(data) < frame_bytes:
                        if not stop_flag.is_set():
                            deliver("eof", None)
                        return
                    t = t0 + index / fps
                    img = Image.frombytes("RGB", (w, h), data)
                    due = wall_start + index / fps
                    delay = due - _time.monotonic()
                    if delay > 0:
                        _time.sleep(delay)
                    if stop_flag.is_set():
                        return
                    deliver("frame", (t, img))
                    index += 1
            except Exception as exc:
                if not stop_flag.is_set():
                    deliver("error", f"playback stream failed: {exc}")

        self._thread = threading.Thread(
            target=reader, name="mediasplitter-playback", daemon=True
        )
        self._thread.start()

    def stop(self):
        self._stop_flag.set()
        proc, self._proc = self._proc, None
        if proc is not None:
            try:
                proc.kill()
            except Exception:
                pass
        thread, self._thread = self._thread, None
        if thread is not None and thread.is_alive():
            thread.join(timeout=1.0)


class AudioPreview:
    """Best-effort audio during playback: ffmpeg-decoded PCM -> sounddevice.

    Optional by design — if sounddevice/PortAudio is unavailable or fails at
    runtime, playback continues silently and `last_error` explains why.
    """

    def __init__(self, ffmpeg, source):
        self.ffmpeg = ffmpeg
        self.source = source
        self.available = _sd is not None
        self.last_error = _SD_IMPORT_ERROR
        self._proc = None
        self._thread = None
        self._stop_flag = threading.Event()

    def start(self, t0):
        if not self.available:
            return False
        self.stop()
        self._stop_flag.clear()
        args = [
            self.ffmpeg,
            "-hide_banner", "-loglevel", "error",
            "-ss", f"{max(0.0, t0):.3f}",
            "-i", self.source,
            "-vn",
            "-f", "f32le",
            "-acodec", "pcm_f32le",
            "-ac", str(AUDIO_CHANNELS),
            "-ar", str(AUDIO_RATE),
            "pipe:1",
        ]
        try:
            self._proc = subprocess.Popen(
                args,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                **_popen_kwargs(),
            )
        except Exception as exc:
            self.last_error = str(exc)
            return False

        proc = self._proc
        stop_flag = self._stop_flag

        def pump():
            stream = None
            try:
                stream = _sd.RawOutputStream(
                    samplerate=AUDIO_RATE,
                    channels=AUDIO_CHANNELS,
                    dtype="float32",
                )
                stream.start()
                while not stop_flag.is_set():
                    chunk = proc.stdout.read(AUDIO_CHUNK)
                    if not chunk:
                        return
                    stream.write(chunk)
            except Exception as exc:
                # Degrade to silent preview; the GUI reports last_error once.
                self.available = False
                self.last_error = str(exc)
            finally:
                if stream is not None:
                    try:
                        stream.abort()
                        stream.close()
                    except Exception:
                        pass

        self._thread = threading.Thread(
            target=pump, name="mediasplitter-audio", daemon=True
        )
        self._thread.start()
        return True

    def stop(self):
        self._stop_flag.set()
        proc, self._proc = self._proc, None
        if proc is not None:
            try:
                proc.kill()
            except Exception:
                pass
        thread, self._thread = self._thread, None
        if thread is not None and thread.is_alive():
            thread.join(timeout=1.0)
