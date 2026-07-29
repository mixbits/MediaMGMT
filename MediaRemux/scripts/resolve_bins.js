#!/usr/bin/env node
/**
 * Prints absolute paths to the ffmpeg and ffprobe binaries provided by the npm
 * packages in ./node_modules. Output (two lines):
 *   <ffmpegPath>
 *   <ffprobePath>
 *
 * Lets the Python engine source its FFmpeg from npm without duplicating
 * package-resolution logic.
 */
"use strict";

const path = require("path");

function resolveFfmpeg() {
  try {
    return require("ffmpeg-static");
  } catch (err) {
    console.error("ffmpeg-static is not installed. Run deploy.ps1 / deploy.sh first.");
    process.exit(1);
  }
}

function resolveFfprobe() {
  try {
    const mod = require("ffprobe-static");
    return mod.path;
  } catch (err) {
    console.error("ffprobe-static is not installed. Run deploy.ps1 / deploy.sh first.");
    process.exit(1);
  }
}

const ffmpeg = resolveFfmpeg();
const ffprobe = resolveFfprobe();

if (!ffmpeg || !ffprobe) {
  console.error("Could not resolve FFmpeg / FFprobe binaries.");
  process.exit(1);
}

process.stdout.write(`${path.resolve(ffmpeg)}\n${path.resolve(ffprobe)}\n`);
