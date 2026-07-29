const fs = require("fs");
const path = require("path");
const { root, resolveBinary, run, probeFile, planMerge, summarizeProbe } = require("./probe");

function ensureOutputDir() {
  const outDir = path.join(root, "output");
  fs.mkdirSync(outDir, { recursive: true });
  return outDir;
}

function defaultOutputName(inputs, ext) {
  const stamp = new Date().toISOString().replace(/[:.]/g, "-").slice(0, 19);
  const base = path.basename(inputs[0], path.extname(inputs[0])).replace(/\s+/g, "_");
  return `merge_${base}_${stamp}.${ext}`;
}

function writeConcatList(inputs) {
  const listPath = path.join(root, "output", `.concat-${process.pid}.txt`);
  const body = inputs
    .map((file) => {
      const abs = path.resolve(file).replace(/\\/g, "/").replace(/'/g, "'\\''");
      return `file '${abs}'`;
    })
    .join("\n");
  fs.writeFileSync(listPath, body, "utf8");
  return listPath;
}

function mergeCopy(inputs, outputPath) {
  const ffmpeg = resolveBinary("ffmpeg");
  const listPath = writeConcatList(inputs);
  try {
    const result = run(ffmpeg, [
      "-y",
      "-f",
      "concat",
      "-safe",
      "0",
      "-i",
      listPath,
      "-c",
      "copy",
      outputPath,
    ]);
    if (result.status !== 0) {
      const detail =
        (result.error && result.error.message) ||
        result.stderr ||
        result.stdout ||
        "ffmpeg concat copy failed";
      throw new Error(detail);
    }
  } finally {
    if (fs.existsSync(listPath)) fs.unlinkSync(listPath);
  }
}

function mergeReencode(inputs, outputPath, target) {
  const ffmpeg = resolveBinary("ffmpeg");
  const n = inputs.length;
  const args = ["-y"];

  for (const file of inputs) {
    args.push("-i", path.resolve(file));
  }

  // Scale+pad each input to target, then concat. Handle optional audio.
  const probes = inputs.map((f) => probeFile(f));
  const hasAudio = probes.every((p) => !!p.audio);

  const filterParts = [];
  for (let i = 0; i < n; i++) {
    filterParts.push(
      `[${i}:v]scale=${target.width}:${target.height}:force_original_aspect_ratio=decrease,` +
        `pad=${target.width}:${target.height}:(ow-iw)/2:(oh-ih)/2,setsar=1,fps=30,format=yuv420p[v${i}]`
    );
    if (hasAudio) {
      filterParts.push(
        `[${i}:a]aformat=sample_fmts=fltp:sample_rates=44100:channel_layouts=stereo[a${i}]`
      );
    }
  }

  let concatIn = "";
  for (let i = 0; i < n; i++) {
    concatIn += `[v${i}]`;
    if (hasAudio) concatIn += `[a${i}]`;
  }
  const aCount = hasAudio ? 1 : 0;
  filterParts.push(
    `${concatIn}concat=n=${n}:v=1:a=${aCount}[vout]${hasAudio ? "[aout]" : ""}`
  );

  args.push("-filter_complex", filterParts.join(";"));
  args.push("-map", "[vout]");
  if (hasAudio) {
    args.push("-map", "[aout]");
    args.push("-c:a", "aac", "-b:a", "192k");
  }
  args.push("-c:v", "libx264", "-preset", "medium", "-crf", "20");
  args.push("-movflags", "+faststart");
  args.push(outputPath);

  const result = run(ffmpeg, args);
  if (result.status !== 0) {
    const detail =
      (result.error && result.error.message) ||
      result.stderr ||
      result.stdout ||
      "ffmpeg re-encode failed";
    throw new Error(detail);
  }
}

/**
 * Merge a list of media paths into one file under ./output/
 * @returns {{ outputPath, plan, sizeMb }}
 */
function mergeVideos(inputPaths, options = {}) {
  if (!inputPaths || inputPaths.length < 2) {
    throw new Error("Need at least 2 input videos to merge");
  }

  const resolved = inputPaths.map((p) => path.resolve(p));
  for (const file of resolved) {
    if (!fs.existsSync(file)) {
      throw new Error(`Missing input: ${file}`);
    }
  }

  console.log("\nProbing inputs…");
  const probes = resolved.map((f) => {
    const info = probeFile(f);
    console.log(`  • ${summarizeProbe(info)}`);
    return info;
  });

  const plan = planMerge(probes);
  console.log(`\nStrategy: ${plan.mode.toUpperCase()}`);
  console.log(`  ${plan.reason}`);

  const outDir = ensureOutputDir();
  const ext = plan.mode === "copy" ? path.extname(resolved[0]).slice(1) || "mkv" : "mp4";
  const outName = options.outputName || defaultOutputName(resolved, ext);
  const outputPath = path.isAbsolute(outName)
    ? outName
    : path.join(outDir, outName);

  if (plan.mode === "copy") {
    mergeCopy(resolved, outputPath);
  } else {
    mergeReencode(resolved, outputPath, plan.target);
  }

  const sizeMb = (fs.statSync(outputPath).size / (1024 * 1024)).toFixed(1);
  console.log(`\nDone → ${outputPath} (${sizeMb} MB)`);
  return { outputPath, plan, sizeMb };
}

module.exports = {
  mergeVideos,
  ensureOutputDir,
  defaultOutputName,
};
