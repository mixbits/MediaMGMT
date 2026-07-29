"use strict";

/**
 * cli/probe.js — ffmpeg/ffprobe resolution, noexec staging, and media probing.
 *
 * Binaries come from the project-local node_modules (ffmpeg-static /
 * ffprobe-static). A system ffmpeg is never required. If a binary cannot
 * execute where it lives (typical on noexec-mounted network shares), it is
 * staged to ${XDG_CACHE_HOME:-~/.cache}/mediasplitter/bin/ and re-tested.
 */

const fs = require("fs");
const os = require("os");
const path = require("path");
const { spawnSync } = require("child_process");

/** Surface every spawn failure with real detail — never a bare "unknown error". */
function describeFailure(result) {
  if (!result) return "unknown error";
  const stderr = result.stderr ? String(result.stderr).trim() : "";
  const stdout = result.stdout ? String(result.stdout).trim() : "";
  const detail =
    (result.error && result.error.message) || stderr || stdout || "unknown error";
  if (typeof result.status === "number" && result.status !== 0) {
    return `${detail} (exit code ${result.status})`;
  }
  return detail;
}

function canExecute(binPath) {
  const result = spawnSync(binPath, ["-version"], {
    encoding: "utf8",
    windowsHide: true,
  });
  if (result.error || result.status !== 0) {
    return { ok: false, reason: describeFailure(result) };
  }
  return { ok: true };
}

function cacheBinDir() {
  const base =
    process.env.XDG_CACHE_HOME && process.env.XDG_CACHE_HOME.trim()
      ? process.env.XDG_CACHE_HOME.trim()
      : path.join(os.homedir(), ".cache");
  return path.join(base, "mediasplitter", "bin");
}

/**
 * Copy a non-executable binary to the user cache dir, chmod 755, re-test.
 * Skips the copy when the destination already exists with the same size.
 */
function stageBinary(srcPath, reason, emit) {
  const destDir = cacheBinDir();
  fs.mkdirSync(destDir, { recursive: true });
  const dest = path.join(destDir, path.basename(srcPath));

  const srcSize = fs.statSync(srcPath).size;
  let needCopy = true;
  if (fs.existsSync(dest)) {
    try {
      needCopy = fs.statSync(dest).size !== srcSize;
    } catch (_) {
      needCopy = true;
    }
  }
  if (needCopy) {
    emit(`  staging ${path.basename(srcPath)} -> ${dest}`);
    fs.copyFileSync(srcPath, dest);
  } else {
    emit(`  reusing staged copy ${dest}`);
  }
  try {
    fs.chmodSync(dest, 0o755);
  } catch (_) {
    /* chmod is a no-op on some filesystems (e.g. NTFS) */
  }

  const retest = canExecute(dest);
  if (!retest.ok) {
    throw new Error(
      `Cannot execute ${path.basename(srcPath)}.\n` +
        `  original: ${srcPath}\n    -> ${reason}\n` +
        `  staged  : ${dest}\n    -> ${retest.reason}\n` +
        `  Hint: the project may live on a noexec mount (common on NAS ` +
        `and network shares). Check with: mount | grep noexec`
    );
  }
  return dest;
}

function resolveOne(name, srcPath, emit) {
  if (!srcPath || !fs.existsSync(srcPath)) {
    throw new Error(
      `${name} binary not found at "${srcPath || "(unresolved)"}". ` +
        `node_modules looks incomplete — run the deploy script for this OS ` +
        `(deploy.ps1 on Windows, ./deploy.sh on Linux/macOS).`
    );
  }
  const test = canExecute(srcPath);
  if (test.ok) return srcPath;
  emit(`NOTE: ${name} at ${srcPath} is not executable in place: ${test.reason}`);
  return stageBinary(srcPath, test.reason, emit);
}

let cachedBinaries = null;

/**
 * Resolve (and if necessary stage) ffmpeg + ffprobe.
 * @param {(line: string) => void} [log] optional sink for staging notes.
 * @returns {{ffmpeg: string, ffprobe: string}}
 */
function resolveBinaries(log) {
  if (cachedBinaries) return cachedBinaries;
  const emit = typeof log === "function" ? log : () => {};
  const ffmpegSrc = require("ffmpeg-static");
  const ffprobeSrc = require("ffprobe-static").path;
  cachedBinaries = {
    ffmpeg: resolveOne("ffmpeg", ffmpegSrc, emit),
    ffprobe: resolveOne("ffprobe", ffprobeSrc, emit),
  };
  return cachedBinaries;
}

function parseFps(stream) {
  for (const key of ["avg_frame_rate", "r_frame_rate"]) {
    const raw = stream[key];
    if (!raw || raw === "0/0") continue;
    const [num, den] = String(raw).split("/").map(Number);
    if (Number.isFinite(num) && Number.isFinite(den) && den > 0 && num > 0) {
      return num / den;
    }
  }
  return null;
}

/**
 * Run ffprobe on a file and return a normalized summary object.
 * Throws with a specific message when the file is missing, unreadable,
 * or has no video stream.
 */
function probeFile(filePath, log) {
  const { ffprobe } = resolveBinaries(log);
  if (!fs.existsSync(filePath)) {
    throw new Error(`Input file not found: ${filePath}`);
  }
  const result = spawnSync(
    ffprobe,
    [
      "-v", "error",
      "-print_format", "json",
      "-show_format",
      "-show_streams",
      filePath,
    ],
    { encoding: "utf8", maxBuffer: 64 * 1024 * 1024, windowsHide: true }
  );
  if (result.error || result.status !== 0) {
    throw new Error(`ffprobe failed for "${filePath}": ${describeFailure(result)}`);
  }

  let data;
  try {
    data = JSON.parse(result.stdout);
  } catch (err) {
    throw new Error(`ffprobe produced unparseable JSON for "${filePath}": ${err.message}`);
  }

  const streams = Array.isArray(data.streams) ? data.streams : [];
  const video = streams.find((s) => s.codec_type === "video");
  if (!video) {
    throw new Error(
      `No video stream found in "${filePath}" — MediaSplitter only splits files with video.`
    );
  }
  const audio = streams.find((s) => s.codec_type === "audio") || null;

  const format = data.format || {};
  let duration = parseFloat(format.duration);
  if (!Number.isFinite(duration) || duration <= 0) {
    duration = parseFloat(video.duration);
  }
  if (!Number.isFinite(duration) || duration <= 0) {
    throw new Error(
      `Could not determine the duration of "${filePath}" — the file may be truncated or corrupt.`
    );
  }

  return {
    path: filePath,
    container: format.format_name || path.extname(filePath).replace(".", "") || "unknown",
    sizeBytes: Number(format.size) || null,
    duration,
    video: {
      codec: video.codec_name || "unknown",
      width: video.width || 0,
      height: video.height || 0,
      fps: parseFps(video),
    },
    audio: audio
      ? {
          codec: audio.codec_name || "unknown",
          sampleRate: Number(audio.sample_rate) || null,
          channels: audio.channels || null,
        }
      : null,
  };
}

/** Seconds -> HH:MM:SS.mmm */
function formatTimestamp(seconds) {
  const total = Math.max(0, seconds);
  const h = Math.floor(total / 3600);
  const m = Math.floor((total % 3600) / 60);
  const s = total % 60;
  const pad = (n) => String(n).padStart(2, "0");
  return `${pad(h)}:${pad(m)}:${s.toFixed(3).padStart(6, "0")}`;
}

/** One-line human summary: WxH codec @ fps | audio codec Hz ch | duration */
function formatProbeSummary(info) {
  const v = info.video;
  const fps = v.fps ? `${(Math.round(v.fps * 100) / 100)} fps` : "unknown fps";
  const videoPart = `${v.width}x${v.height} ${v.codec} @ ${fps}`;
  const audioPart = info.audio
    ? `audio ${info.audio.codec} ${info.audio.sampleRate || "?"} Hz ${info.audio.channels || "?"}ch`
    : "no audio";
  return `${videoPart} | ${audioPart} | duration ${formatTimestamp(info.duration)}`;
}

module.exports = {
  resolveBinaries,
  probeFile,
  formatProbeSummary,
  formatTimestamp,
  describeFailure,
  cacheBinDir,
};
