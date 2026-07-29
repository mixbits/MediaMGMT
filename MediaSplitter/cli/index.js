#!/usr/bin/env node
"use strict";

/**
 * cli/index.js — MediaSplitter headless CLI entry point.
 *
 * Commands:
 *   split <file> --at <t1,t2[,t3,t4]> [--mode precise|copy] [--out-dir DIR]
 *   probe <file> [--json]
 *   paths [--json]
 *   help
 *
 * The launchers (app.bat / app.sh) forward all arguments here for any
 * non-GUI invocation; the routing flags --cli / --no-gui are stripped below.
 */

const { resolveBinaries, probeFile, formatProbeSummary } = require("./probe");
const { runJob } = require("./split");

const VERSION = "1.0";

let bannerPrinted = false;
function banner() {
  if (bannerPrinted) return;
  bannerPrinted = true;
  console.log(`MediaSplitter CLI v${VERSION}`);
}

function usage() {
  console.log(`
Usage (via the launchers — never call node directly on NAS/desktop installs):

  app.sh / app.bat                          launch the branded GUI
  app.sh / app.bat --gui                    same
  app.sh / app.bat split <file> --at <t1,t2[,t3,t4]> [--mode precise|copy] [--out-dir DIR]
  app.sh / app.bat probe <file> [--json]    media summary (or raw JSON)
  app.sh / app.bat paths --json             resolved ffmpeg/ffprobe paths
  app.sh / app.bat help                     this text

Cut times accept plain seconds (93.5) or HH:MM:SS(.mmm) (00:01:33.500).
1-4 cut points produce 2-5 segments. Every cut must fall strictly inside
the video's duration.

Modes:
  precise (default)  frame-accurate re-encode (libx264 CRF 20, AAC 192k, .mp4)
  copy               stream copy: fast, lossless, but cut points snap to the
                     nearest keyframe and may be off by a few seconds on
                     long-GOP sources; keeps the source container extension.

Outputs land in ./output/<inputName>_<YYYY-MM-DDTHH-MM-SS>/part_<i>_of_<N>.*
`.trimEnd());
}

/** Split argv into { command, positionals, flags } — flags map values or true. */
function parseArgv(argv) {
  const args = argv.filter((a) => a !== "--cli" && a !== "--no-gui");
  const flags = {};
  const positionals = [];
  for (let i = 0; i < args.length; i++) {
    const a = args[i];
    if (a.startsWith("--")) {
      const name = a.slice(2);
      const valueFlags = ["at", "mode", "out-dir"];
      if (valueFlags.includes(name) && i + 1 < args.length) {
        flags[name] = args[++i];
      } else {
        flags[name] = true;
      }
    } else {
      positionals.push(a);
    }
  }
  return { command: positionals[0] || null, positionals: positionals.slice(1), flags };
}

async function main() {
  const { command, positionals, flags } = parseArgv(process.argv.slice(2));
  const jsonMode = flags.json === true;
  // In --json mode keep stdout machine-clean; notes go to stderr.
  const note = (line) => (jsonMode ? console.error(line) : console.log(line));

  try {
    switch (command) {
      case null:
      case "help": {
        banner();
        usage();
        return;
      }

      case "paths": {
        const bins = resolveBinaries(note);
        if (jsonMode) {
          console.log(JSON.stringify({ ffmpeg: bins.ffmpeg, ffprobe: bins.ffprobe }));
        } else {
          banner();
          console.log(`ffmpeg : ${bins.ffmpeg}`);
          console.log(`ffprobe: ${bins.ffprobe}`);
        }
        return;
      }

      case "probe": {
        const file = positionals[0];
        if (!file) {
          throw new Error(`probe needs a file: app.sh probe <file> [--json]`);
        }
        const info = probeFile(file, note);
        if (jsonMode) {
          console.log(JSON.stringify(info));
        } else {
          banner();
          console.log(`File  : ${info.path}`);
          console.log(`Media : ${formatProbeSummary(info)}`);
          if (info.sizeBytes) {
            console.log(`Size  : ${(info.sizeBytes / (1024 * 1024)).toFixed(1)} MB`);
          }
        }
        return;
      }

      case "split": {
        const file = positionals[0];
        if (!file) {
          throw new Error(
            `split needs a file: app.sh split <file> --at <t1,t2[,t3,t4]> [--mode precise|copy]`
          );
        }
        if (!flags.at || flags.at === true) {
          throw new Error(`split needs cut points: --at <t1,t2[,t3,t4]> (seconds or HH:MM:SS.mmm)`);
        }
        banner();
        const result = await runJob({
          input: file,
          at: flags.at,
          mode: flags.mode && flags.mode !== true ? String(flags.mode) : "precise",
          outDir: flags["out-dir"] && flags["out-dir"] !== true ? String(flags["out-dir"]) : undefined,
        });
        process.exitCode = result.ok ? 0 : 1;
        return;
      }

      default:
        banner();
        console.error(`ERROR: unknown command "${command}"`);
        usage();
        process.exitCode = 1;
        return;
    }
  } catch (err) {
    if (!jsonMode) banner();
    console.error(`ERROR: ${err.message}`);
    process.exitCode = 1;
  }
}

main();
