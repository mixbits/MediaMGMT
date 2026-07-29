#!/usr/bin/env node
const fs = require("fs");
const path = require("path");
const readline = require("readline");
const { mergeVideos } = require("./merge");
const { readQueue, describeQueue, queuePath } = require("./queue");
const { root, resolveBinary, probeFile, summarizeProbe } = require("./probe");

const VERSION = "1.0";

let bannerPrinted = false;
function banner() {
  if (bannerPrinted) return;
  bannerPrinted = true;
  console.log(`MediaMerge CLI v${VERSION}`);
}

function printHelp() {
  console.log(`Usage (Linux/macOS → ./app.sh | Windows → app.bat):
  app.sh / app.bat                     Branded GUI (app icon on taskbar/dock)
  app.sh / app.bat --gui               Same as above
  app.sh / app.bat merge <f1> <f2> …   Headless merge (order preserved)
  app.sh / app.bat queue               Process ./batch/queue.txt (headless)
  app.sh / app.bat queue-show          Show parsed queue operations
  app.sh / app.bat probe <file> [--json]  Media summary (or raw JSON)
  app.sh / app.bat paths --json        Resolved ffmpeg/ffprobe paths
  app.sh / app.bat --cli …             Force headless Node CLI
  app.sh / app.bat help                This help

First-time setup:
  Linux/macOS:  ./deploy.sh
  Windows:      .\\deploy.ps1

Icons:
  images/icon.png  → README + Linux window/dock
  images/icon.ico  → Windows window/taskbar

queue.txt format:
  • One media filepath per line (order = merge order)
  • Blank line separates different merge operations
  • Lines starting with # are comments

Example queue.txt:
  C:/Media/a.mkv
  C:/Media/b.mkv

  /home/user/media/1.mp4
  /home/user/media/2.mp4
  /home/user/media/3.mp4

Outputs are written to ./output/
`);
}

function createRl() {
  return readline.createInterface({
    input: process.stdin,
    output: process.stdout,
  });
}

function ask(rl, question) {
  return new Promise((resolve) => rl.question(question, resolve));
}

async function promptPaths(rl) {
  console.log(
    "Enter video paths in merge order (one per line).\n" +
      "Empty line finishes the list. Relative paths are resolved from the project root.\n"
  );
  const paths = [];
  while (true) {
    const line = (await ask(rl, `  file ${paths.length + 1}> `)).trim();
    if (!line) break;
    const resolved = path.isAbsolute(line) ? line : path.resolve(root, line);
    if (!fs.existsSync(resolved)) {
      console.log(`  ! not found: ${resolved}`);
      continue;
    }
    paths.push(resolved);
  }
  return paths;
}

async function promptPickFromDir(rl) {
  const dirRaw = (
    await ask(rl, "Directory to list (blank = project root): ")
  ).trim();
  const dir = dirRaw
    ? path.isAbsolute(dirRaw)
      ? dirRaw
      : path.resolve(root, dirRaw)
    : root;

  if (!fs.existsSync(dir) || !fs.statSync(dir).isDirectory()) {
    console.log(`Not a directory: ${dir}`);
    return [];
  }

  const mediaExt = new Set([
    ".mkv",
    ".mp4",
    ".mov",
    ".avi",
    ".webm",
    ".m4v",
    ".ts",
    ".mts",
    ".flv",
    ".wmv",
    ".mpg",
    ".mpeg",
  ]);

  const files = fs
    .readdirSync(dir)
    .filter((f) => mediaExt.has(path.extname(f).toLowerCase()))
    .sort((a, b) => a.localeCompare(b, undefined, { numeric: true }));

  if (!files.length) {
    console.log("No media files found in that directory.");
    return [];
  }

  console.log("\nMedia files:");
  files.forEach((f, i) => console.log(`  [${i + 1}] ${f}`));
  console.log(
    "\nEnter numbers in merge order, comma-separated (e.g. 1,2,3):"
  );
  const pick = (await ask(rl, "  selection> ")).trim();
  if (!pick) return [];

  const idxs = pick.split(/[\s,]+/).map((s) => Number(s));
  const chosen = [];
  for (const n of idxs) {
    if (!Number.isInteger(n) || n < 1 || n > files.length) {
      console.log(`  ! invalid index: ${n}`);
      continue;
    }
    chosen.push(path.join(dir, files[n - 1]));
  }
  return chosen;
}

async function runInteractiveMerge(rl) {
  console.log("How do you want to choose files?");
  console.log("  [1] Type paths manually");
  console.log("  [2] Pick from a directory listing");
  const mode = (await ask(rl, "Choice [1/2]: ")).trim() || "1";

  let paths = [];
  if (mode === "2") {
    paths = await promptPickFromDir(rl);
  } else {
    paths = await promptPaths(rl);
  }

  if (paths.length < 2) {
    console.log("Need at least 2 valid files. Aborting.");
    return;
  }

  console.log("\nMerge order:");
  paths.forEach((p, i) => console.log(`  ${i + 1}. ${p}`));
  const ok = (await ask(rl, "Proceed? [Y/n]: ")).trim().toLowerCase();
  if (ok === "n" || ok === "no") {
    console.log("Cancelled.");
    return;
  }

  mergeVideos(paths);
}

function runQueue() {
  const ops = readQueue();
  console.log(describeQueue(ops));
  if (!ops.length) {
    console.log(`\nEdit ${queuePath()} then re-run ./app.sh queue`);
    return;
  }

  console.log(`\nProcessing ${ops.length} operation(s)…\n`);
  let ok = 0;
  let fail = 0;
  ops.forEach((files, i) => {
    console.log(`\n======== Operation ${i + 1}/${ops.length} ========`);
    try {
      mergeVideos(files);
      ok += 1;
    } catch (err) {
      fail += 1;
      console.error(`FAILED: ${err.message}`);
    }
  });
  console.log(`\nBatch finished: ${ok} ok, ${fail} failed`);
}

async function interactiveMenu() {
  banner();
  const rl = createRl();
  try {
    while (true) {
      console.log("Main menu");
      console.log("  [1] Merge videos (interactive)");
      console.log("  [2] Process batch queue (batch/queue.txt)");
      console.log("  [3] Show batch queue");
      console.log("  [4] Help");
      console.log("  [5] Exit");
      const choice = (await ask(rl, "\nSelect [1-5]: ")).trim();

      if (choice === "1") {
        await runInteractiveMerge(rl);
      } else if (choice === "2") {
        runQueue();
      } else if (choice === "3") {
        try {
          console.log("\n" + describeQueue(readQueue()) + "\n");
          console.log(`File: ${queuePath()}\n`);
        } catch (err) {
          console.error(err.message);
        }
      } else if (choice === "4") {
        printHelp();
      } else if (choice === "5" || choice === "q" || choice === "quit") {
        console.log("Bye.");
        break;
      } else {
        console.log("Unknown option.\n");
      }
    }
  } finally {
    rl.close();
  }
}

async function main() {
  const args = process.argv.slice(2);
  // Launchers may forward their full argv (app.bat uses %*); drop the
  // force-headless flags so subcommands parse the same on every path.
  while (args.length && (args[0] === "--cli" || args[0] === "--no-gui")) {
    args.shift();
  }
  // `--json` is a global flag: when set, stdout stays pure JSON so agents can
  // parse it directly. Human-readable notes go to stderr.
  const jsonMode = args.includes("--json");
  const positional = args.filter((a) => a !== "--json");
  const cmd = (positional[0] || "").toLowerCase();

  try {
    if (!cmd) {
      await interactiveMenu();
      return;
    }
    if (cmd === "paths") {
      const out = {
        ffmpeg: resolveBinary("ffmpeg"),
        ffprobe: resolveBinary("ffprobe"),
      };
      if (jsonMode) {
        console.log(JSON.stringify(out));
      } else {
        banner();
        console.log(`ffmpeg : ${out.ffmpeg}`);
        console.log(`ffprobe: ${out.ffprobe}`);
      }
      return;
    }
    if (cmd === "probe") {
      const file = positional[1];
      if (!file) {
        throw new Error("probe needs a file path: probe <file> [--json]");
      }
      const info = probeFile(file);
      if (jsonMode) {
        console.log(JSON.stringify(info));
      } else {
        banner();
        console.log(`File  : ${info.path}`);
        console.log(`Media : ${summarizeProbe(info)}`);
        if (info.duration) console.log(`Length: ${info.duration.toFixed(3)}s`);
        if (info.size) {
          console.log(`Size  : ${(info.size / (1024 * 1024)).toFixed(1)} MB`);
        }
      }
      return;
    }
    if (cmd === "help" || cmd === "-h" || cmd === "--help") {
      banner();
      printHelp();
      return;
    }
    if (cmd === "queue" || cmd === "batch") {
      banner();
      runQueue();
      return;
    }
    if (cmd === "queue-show" || cmd === "show-queue") {
      console.log(describeQueue(readQueue()));
      console.log(`\nFile: ${queuePath()}`);
      return;
    }
    if (cmd === "merge") {
      const files = positional.slice(1);
      if (files.length < 2) {
        console.error("merge requires at least 2 file paths");
        printHelp();
        process.exit(1);
      }
      banner();
      mergeVideos(files);
      return;
    }

    // Treat all args as file paths: ./app.sh a.mkv b.mkv
    if (positional.length >= 2 && fs.existsSync(positional[0])) {
      banner();
      mergeVideos(positional);
      return;
    }

    console.error(`Unknown command: ${cmd}\n`);
    printHelp();
    process.exit(1);
  } catch (err) {
    if (!jsonMode) banner();
    console.error(`ERROR: ${err.message}`);
    process.exit(1);
  }
}

main();
