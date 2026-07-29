"use strict";

/**
 * cli/split.js — cut-time parsing, segment planning, and ffmpeg execution.
 *
 * Modes:
 *   precise (default) — per-segment re-encode (libx264 CRF 20 + AAC 192k),
 *                       frame-accurate cuts, always .mp4 output.
 *   copy              — per-segment stream copy (-c copy), very fast, but cut
 *                       points snap to keyframes; keeps the source extension.
 *
 * Progress: ffmpeg runs with `-progress pipe:1 -nostats`; out_time is parsed
 * against the segment duration and machine-readable `PROGRESS <seg> <pct>`
 * lines are emitted on stdout for the GUI progress bar.
 */

const fs = require("fs");
const path = require("path");
const { spawn } = require("child_process");

const { resolveBinaries, probeFile, formatProbeSummary, formatTimestamp } = require("./probe");

const MAX_CUTS = 4; // -> at most 5 segments

/**
 * Parse one cut time: plain seconds ("93.5") or "HH:MM:SS(.mmm)" / "H:MM:SS".
 * Throws naming the bad value.
 */
function parseTime(raw) {
  const value = String(raw).trim();
  if (!value) {
    throw new Error(`Empty cut time — expected seconds (e.g. 93.5) or HH:MM:SS(.mmm).`);
  }
  if (/^\d+(\.\d+)?$/.test(value)) {
    return parseFloat(value);
  }
  const m = value.match(/^(\d{1,3}):([0-5]?\d):([0-5]?\d)(\.\d{1,3})?$/);
  if (!m) {
    throw new Error(
      `Invalid cut time "${raw}" — use seconds (e.g. 93.5) or HH:MM:SS(.mmm) (e.g. 00:01:33.500).`
    );
  }
  const hours = parseInt(m[1], 10);
  const minutes = parseInt(m[2], 10);
  const seconds = parseInt(m[3], 10);
  const fraction = m[4] ? parseFloat(`0${m[4]}`) : 0;
  return hours * 3600 + minutes * 60 + seconds + fraction;
}

/**
 * Parse a comma-separated --at list into sorted, deduplicated seconds.
 */
function parseCutList(atValue) {
  const parts = String(atValue)
    .split(",")
    .map((p) => p.trim())
    .filter((p) => p.length > 0);
  if (parts.length === 0) {
    throw new Error(`--at needs at least one cut time (e.g. --at 93.5 or --at 00:01:30,00:03:00).`);
  }
  const times = parts.map(parseTime);
  // Dedupe at millisecond resolution, then sort ascending.
  const seen = new Set();
  const unique = [];
  for (const t of times) {
    const key = Math.round(t * 1000);
    if (!seen.has(key)) {
      seen.add(key);
      unique.push(t);
    }
  }
  unique.sort((a, b) => a - b);
  return unique;
}

/**
 * Validate cuts against the media duration and return the segment plan.
 * Each segment: { index (1-based), start, end, duration }.
 */
function planSegments(duration, cuts) {
  if (cuts.length < 1) {
    throw new Error(`At least 1 cut point is required (you provided none).`);
  }
  if (cuts.length > MAX_CUTS) {
    throw new Error(
      `Too many cut points: ${cuts.length} (maximum is ${MAX_CUTS}, producing 5 segments).`
    );
  }
  for (const t of cuts) {
    if (!(t > 0 && t < duration)) {
      throw new Error(
        `Cut point ${formatTimestamp(t)} (${t.toFixed(3)}s) is outside the video — ` +
          `cuts must fall strictly between 0 and the duration ${formatTimestamp(duration)}.`
      );
    }
  }
  const bounds = [0, ...cuts, duration];
  const segments = [];
  for (let i = 0; i < bounds.length - 1; i++) {
    segments.push({
      index: i + 1,
      start: bounds[i],
      end: bounds[i + 1],
      duration: bounds[i + 1] - bounds[i],
    });
  }
  return segments;
}

/** Local-time stamp: YYYY-MM-DDTHH-MM-SS */
function jobStamp(now) {
  const d = now || new Date();
  const pad = (n) => String(n).padStart(2, "0");
  return (
    `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}` +
    `T${pad(d.getHours())}-${pad(d.getMinutes())}-${pad(d.getSeconds())}`
  );
}

function makeJobDir(outBase, inputPath) {
  const base = path.basename(inputPath, path.extname(inputPath)) || "video";
  let dir = path.join(outBase, `${base}_${jobStamp()}`);
  let suffix = 2;
  while (fs.existsSync(dir)) {
    dir = path.join(outBase, `${base}_${jobStamp()}-${suffix}`);
    suffix += 1;
  }
  fs.mkdirSync(dir, { recursive: true });
  return dir;
}

function buildSegmentArgs(mode, input, seg, outFile, hasAudio) {
  const common = ["-hide_banner", "-loglevel", "warning", "-y"];
  const progress = ["-progress", "pipe:1", "-nostats"];
  const start = seg.start.toFixed(3);
  const dur = seg.duration.toFixed(3);

  if (mode === "copy") {
    // Stream copy: -ss before -i seeks to the nearest keyframe <= start.
    // Fast, no quality loss, but cuts snap to keyframes.
    return [
      ...common,
      "-ss", start,
      "-i", input,
      "-t", dur,
      "-map", "0",
      "-c", "copy",
      "-avoid_negative_ts", "make_zero",
      ...progress,
      outFile,
    ];
  }

  // precise: input-seek (-ss before -i) + full re-encode. With re-encoding,
  // ffmpeg decodes from the preceding keyframe and discards frames up to the
  // exact requested time, so the first output frame lands on the cut point.
  const args = [
    ...common,
    "-ss", start,
    "-i", input,
    "-t", dur,
    "-map", "0:v:0",
  ];
  if (hasAudio) {
    args.push("-map", "0:a:0");
  }
  args.push(
    "-c:v", "libx264",
    "-preset", "medium",
    "-crf", "20",
    "-vf", "format=yuv420p"
  );
  if (hasAudio) {
    args.push("-c:a", "aac", "-b:a", "192k");
  }
  args.push("-movflags", "+faststart", ...progress, outFile);
  return args;
}

/** Parse an ffmpeg -progress key=value line into elapsed output seconds, or null. */
function parseProgressLine(line) {
  const eq = line.indexOf("=");
  if (eq < 0) return null;
  const key = line.slice(0, eq).trim();
  const value = line.slice(eq + 1).trim();
  if (key === "out_time_us" || key === "out_time_ms") {
    // Both are microseconds in practice (out_time_ms is historically misnamed).
    const n = Number(value);
    return Number.isFinite(n) && n >= 0 ? n / 1e6 : null;
  }
  if (key === "out_time") {
    const m = value.match(/^(\d+):(\d+):(\d+(?:\.\d+)?)/);
    if (!m) return null;
    return Number(m[1]) * 3600 + Number(m[2]) * 60 + Number(m[3]);
  }
  return null;
}

/**
 * Run ffmpeg for one segment, emitting PROGRESS lines via log().
 * Resolves { ok, detail } — never rejects.
 */
function runSegment(ffmpeg, args, segIndex, segDuration, log) {
  return new Promise((resolve) => {
    const child = spawn(ffmpeg, args, { windowsHide: true });
    let stdoutBuf = "";
    let stderrTail = [];
    let lastPercent = -1;

    const emitPercent = (pct) => {
      const clamped = Math.max(0, Math.min(100, Math.round(pct)));
      if (clamped !== lastPercent) {
        lastPercent = clamped;
        log(`PROGRESS ${segIndex} ${clamped}`);
      }
    };

    child.stdout.on("data", (chunk) => {
      stdoutBuf += chunk.toString();
      let nl;
      while ((nl = stdoutBuf.indexOf("\n")) >= 0) {
        const line = stdoutBuf.slice(0, nl).trim();
        stdoutBuf = stdoutBuf.slice(nl + 1);
        const outSec = parseProgressLine(line);
        if (outSec !== null && segDuration > 0) {
          emitPercent((outSec / segDuration) * 100);
        }
      }
    });

    child.stderr.on("data", (chunk) => {
      for (const line of chunk.toString().split(/\r?\n/)) {
        if (line.trim()) {
          stderrTail.push(line);
          if (stderrTail.length > 60) stderrTail.shift();
          log(`  [ffmpeg] ${line}`);
        }
      }
    });

    child.on("error", (err) => {
      resolve({ ok: false, detail: err.message || "unknown error" });
    });

    child.on("close", (code) => {
      if (code === 0) {
        emitPercent(100);
        resolve({ ok: true, detail: "" });
      } else {
        resolve({
          ok: false,
          detail:
            stderrTail.slice(-12).join("\n") || `ffmpeg exited with code ${code}`,
        });
      }
    });
  });
}

function formatBytes(bytes) {
  if (!Number.isFinite(bytes)) return "?";
  if (bytes >= 1024 * 1024 * 1024) return `${(bytes / (1024 ** 3)).toFixed(2)} GB`;
  if (bytes >= 1024 * 1024) return `${(bytes / (1024 ** 2)).toFixed(1)} MB`;
  return `${(bytes / 1024).toFixed(1)} KB`;
}

/**
 * Full split job: probe, validate, plan, execute sequentially, summarize.
 * @returns {Promise<{ok: boolean, jobDir: string|null}>}
 */
async function runJob({ input, at, mode = "precise", outDir }, log = console.log) {
  if (mode !== "precise" && mode !== "copy") {
    throw new Error(`Unknown --mode "${mode}" — expected "precise" or "copy".`);
  }

  const { ffmpeg } = resolveBinaries(log);
  const info = probeFile(input, log);
  log(`Input : ${info.path}`);
  log(`Media : ${formatProbeSummary(info)}`);

  const cuts = parseCutList(at);
  const segments = planSegments(info.duration, cuts);

  log(`Mode  : ${mode}${mode === "copy"
    ? "  (WARNING: copy mode snaps cut points to keyframes — cuts may land up to a few seconds off on long-GOP sources)"
    : "  (frame-accurate re-encode: libx264 CRF 20, AAC 192k)"}`);
  log(`Plan  : ${segments.length} segments from ${cuts.length} cut point(s)`);
  for (const seg of segments) {
    log(
      `  part ${seg.index}/${segments.length}: ` +
        `${formatTimestamp(seg.start)} -> ${formatTimestamp(seg.end)} ` +
        `(${seg.duration.toFixed(3)}s)`
    );
  }

  const outBase = path.resolve(outDir || path.join(__dirname, "..", "output"));
  fs.mkdirSync(outBase, { recursive: true });
  const jobDir = makeJobDir(outBase, input);
  log(`Output: ${jobDir}`);

  const ext = mode === "copy" ? path.extname(input) || ".mp4" : ".mp4";
  const hasAudio = Boolean(info.audio);
  if (!hasAudio) {
    log(`Note  : source has no audio stream — segments will be video-only.`);
  }

  let okCount = 0;
  let failCount = 0;
  for (const seg of segments) {
    const outFile = path.join(jobDir, `part_${seg.index}_of_${segments.length}${ext}`);
    log(`--- segment ${seg.index}/${segments.length} -> ${path.basename(outFile)}`);
    const args = buildSegmentArgs(mode, input, seg, outFile, hasAudio);
    const result = await runSegment(ffmpeg, args, seg.index, seg.duration, log);
    if (result.ok && fs.existsSync(outFile)) {
      const size = fs.statSync(outFile).size;
      okCount += 1;
      log(
        `  OK part_${seg.index}_of_${segments.length}${ext} ` +
          `(${formatBytes(size)}, ${seg.duration.toFixed(3)}s)`
      );
    } else {
      failCount += 1;
      log(`  FAILED part_${seg.index}_of_${segments.length}${ext}`);
      if (result.detail) {
        for (const line of result.detail.split("\n")) log(`    ${line}`);
      }
    }
  }

  log(`Summary: ${okCount} ok, ${failCount} failed`);
  return { ok: failCount === 0, jobDir };
}

module.exports = {
  parseTime,
  parseCutList,
  planSegments,
  runJob,
  MAX_CUTS,
};
