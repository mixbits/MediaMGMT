/**
 * Legacy one-shot merge for a fixed set of three clips in the project root.
 * Prefer app.bat / app.sh for interactive / batch merges.
 */
const path = require("path");
const { mergeVideos } = require("../cli/merge");

const root = path.join(__dirname, "..");
const inputs = [
  path.join(root, "clip1.mkv"),
  path.join(root, "clip2.mkv"),
  path.join(root, "clip3.mkv"),
];

mergeVideos(inputs, { outputName: "legacy_merged.mkv" });
