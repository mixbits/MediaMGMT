const fs = require("fs");
const path = require("path");
const { root } = require("./probe");

const QUEUE_PATH = path.join(root, "batch", "queue.txt");

/**
 * Parse queue.txt into operations.
 * Each non-empty line is a media path. Blank lines separate operations.
 * Lines starting with # are comments.
 */
function parseQueue(text) {
  const lines = text.replace(/\r\n/g, "\n").replace(/\r/g, "\n").split("\n");
  const operations = [];
  let current = [];

  const flush = () => {
    if (current.length >= 1) {
      operations.push(current);
      current = [];
    }
  };

  for (const raw of lines) {
    const line = raw.trim();
    if (!line || line.startsWith("#")) {
      if (!line) flush();
      continue;
    }
    current.push(line);
  }
  flush();

  // Only keep ops with 2+ files (a single file cannot be merged)
  return operations.filter((op) => op.length >= 2);
}

function readQueue(queuePath = QUEUE_PATH) {
  if (!fs.existsSync(queuePath)) {
    throw new Error(
      `Queue file not found: ${queuePath}\nRun ./deploy.sh or create batch/queue.txt`
    );
  }
  const text = fs.readFileSync(queuePath, "utf8");
  return parseQueue(text);
}

function queuePath() {
  return QUEUE_PATH;
}

function describeQueue(operations) {
  if (!operations.length) {
    return "Queue is empty (or has no valid 2+ file operations).";
  }
  return operations
    .map((op, i) => {
      const files = op.map((f, j) => `    ${j + 1}. ${f}`).join("\n");
      return `Operation ${i + 1} (${op.length} files):\n${files}`;
    })
    .join("\n\n");
}

module.exports = {
  QUEUE_PATH,
  parseQueue,
  readQueue,
  queuePath,
  describeQueue,
};
