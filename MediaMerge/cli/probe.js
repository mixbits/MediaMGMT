const { spawnSync } = require("child_process");
const fs = require("fs");
const os = require("os");
const path = require("path");

const root = path.join(__dirname, "..");
const CACHE_BIN_DIR = path.join(
  process.env.XDG_CACHE_HOME || path.join(os.homedir(), ".cache"),
  "mediamerge",
  "bin"
);

/**
 * Some NAS volumes are mounted noexec — binaries under the project
 * tree cannot run. Mirror ffmpeg/ffprobe into a local cache and execute from there.
 */
function ensureRunnableBinary(kind, sourcePath) {
  if (!sourcePath || !fs.existsSync(sourcePath)) {
    throw new Error(
      `${kind} binary not found at ${sourcePath || "(missing)"}. Run ./deploy.sh first.`
    );
  }

  // Fast path: binary already executes where it lives
  const smoke = spawnSync(sourcePath, ["-version"], {
    encoding: "utf8",
    maxBuffer: 1024 * 1024,
  });
  if (smoke.status === 0) {
    return sourcePath;
  }

  fs.mkdirSync(CACHE_BIN_DIR, { recursive: true });
  const dest = path.join(CACHE_BIN_DIR, kind);
  try {
    const srcStat = fs.statSync(sourcePath);
    const needsCopy =
      !fs.existsSync(dest) || fs.statSync(dest).size !== srcStat.size;
    if (needsCopy) {
      fs.copyFileSync(sourcePath, dest);
    }
    fs.chmodSync(dest, 0o755);
  } catch (err) {
    throw new Error(
      `Cannot stage ${kind} into ${dest}: ${err.message}\n` +
        `Source binary at ${sourcePath} is not executable here ` +
        `(often a noexec mount on a NAS share).`
    );
  }

  const cached = spawnSync(dest, ["-version"], {
    encoding: "utf8",
    maxBuffer: 1024 * 1024,
  });
  if (cached.status !== 0) {
    const detail =
      (cached.error && cached.error.message) ||
      cached.stderr ||
      cached.stdout ||
      "unknown error";
    throw new Error(
      `Staged ${kind} at ${dest} still cannot run: ${detail}`
    );
  }
  return dest;
}

function resolveBinary(kind) {
  let sourcePath;
  try {
    if (kind === "ffmpeg") {
      sourcePath = require("ffmpeg-static");
    } else {
      sourcePath = require("ffprobe-static").path;
    }
  } catch (err) {
    throw new Error(
      `${kind} binary not found in node_modules. Run ./deploy.sh first.`
    );
  }
  return ensureRunnableBinary(kind, sourcePath);
}

function run(bin, args, opts = {}) {
  const result = spawnSync(bin, args, {
    encoding: "utf8",
    maxBuffer: 20 * 1024 * 1024,
    ...opts,
  });
  return result;
}

function probeFile(filePath) {
  const abs = path.resolve(filePath);
  if (!fs.existsSync(abs)) {
    throw new Error(`File not found: ${abs}`);
  }

  const ffprobe = resolveBinary("ffprobe");
  const result = run(ffprobe, [
    "-v",
    "error",
    "-show_entries",
    "format=format_name,duration,size:stream=index,codec_type,codec_name,width,height,r_frame_rate,avg_frame_rate,sample_rate,channels,pix_fmt",
    "-of",
    "json",
    abs,
  ]);

  if (result.status !== 0) {
    const detail =
      (result.error && result.error.message) ||
      result.stderr ||
      result.stdout ||
      "unknown error";
    throw new Error(`ffprobe failed for ${abs}:\n${detail}`);
  }

  const data = JSON.parse(result.stdout || "{}");
  const streams = data.streams || [];
  const video = streams.find((s) => s.codec_type === "video") || null;
  const audio = streams.find((s) => s.codec_type === "audio") || null;

  if (!video) {
    throw new Error(`No video stream found in: ${abs}`);
  }

  const parseFps = (rate) => {
    if (!rate || rate === "0/0") return null;
    const [n, d] = rate.split("/").map(Number);
    if (!d) return Number(rate) || null;
    return n / d;
  };

  return {
    path: abs,
    format: (data.format && data.format.format_name) || "unknown",
    duration: data.format ? Number(data.format.duration) || null : null,
    size: data.format ? Number(data.format.size) || null : null,
    video: {
      codec: video.codec_name,
      width: video.width,
      height: video.height,
      fps: parseFps(video.avg_frame_rate || video.r_frame_rate),
      pixFmt: video.pix_fmt || null,
    },
    audio: audio
      ? {
          codec: audio.codec_name,
          sampleRate: audio.sample_rate ? Number(audio.sample_rate) : null,
          channels: audio.channels || null,
        }
      : null,
  };
}

function summarizeProbe(info) {
  const v = `${info.video.width}x${info.video.height} ${info.video.codec}` +
    (info.video.fps ? ` @ ${info.video.fps.toFixed(3)}fps` : "");
  const a = info.audio
    ? `${info.audio.codec} ${info.audio.sampleRate || "?"}Hz ${info.audio.channels || "?"}ch`
    : "no audio";
  return `${path.basename(info.path)} | ${v} | ${a}`;
}

/**
 * Decide merge strategy from probed inputs.
 * - copy: identical video geometry + codecs + audio params (concat demuxer)
 * - reencode: anything mismatched; scale/pad to a common canvas and H.264/AAC
 */
function planMerge(probes) {
  if (!probes.length) {
    throw new Error("No inputs to plan");
  }

  const first = probes[0];
  const sameVideoGeometry = probes.every(
    (p) =>
      p.video.width === first.video.width &&
      p.video.height === first.video.height
  );
  const sameVideoCodec = probes.every(
    (p) => p.video.codec === first.video.codec
  );
  const sameAudio = probes.every((p) => {
    if (!first.audio && !p.audio) return true;
    if (!first.audio || !p.audio) return false;
    return (
      p.audio.codec === first.audio.codec &&
      p.audio.sampleRate === first.audio.sampleRate &&
      p.audio.channels === first.audio.channels
    );
  });
  const allHaveAudio = probes.every((p) => !!p.audio);
  const noneHaveAudio = probes.every((p) => !p.audio);

  const canCopy =
    sameVideoGeometry &&
    sameVideoCodec &&
    sameAudio &&
    (allHaveAudio || noneHaveAudio);

  const targetWidth = Math.max(...probes.map((p) => p.video.width));
  const targetHeight = Math.max(...probes.map((p) => p.video.height));
  // Prefer even dimensions for yuv420p
  const evenW = targetWidth % 2 === 0 ? targetWidth : targetWidth + 1;
  const evenH = targetHeight % 2 === 0 ? targetHeight : targetHeight + 1;

  const mismatches = [];
  if (!sameVideoGeometry) mismatches.push("resolution");
  if (!sameVideoCodec) mismatches.push("video codec");
  if (!sameAudio) mismatches.push("audio params");
  if (!allHaveAudio && !noneHaveAudio) mismatches.push("missing audio on some files");

  return {
    mode: canCopy ? "copy" : "reencode",
    reason: canCopy
      ? "All clips share resolution, video codec, and audio params — stream copy"
      : `Mismatch (${mismatches.join(", ")}) — re-encode to common ${evenW}x${evenH} H.264/AAC`,
    target: { width: evenW, height: evenH },
    probes,
  };
}

module.exports = {
  root,
  resolveBinary,
  run,
  probeFile,
  summarizeProbe,
  planMerge,
};
