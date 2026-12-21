// node render.mjs preview <scene> <t>...   -> PNG stills
// node render.mjs scenes [from] [to]       -> one mp4 per scene (JPEG frames piped to ffmpeg)
import puppeteer from "/home/claude/seedstake-mvp/web/tests/node_modules/puppeteer-core/lib/esm/puppeteer/puppeteer-core.js";
import { spawn } from "child_process";
import fs from "fs";
const [mode, ...args] = process.argv.slice(2);
const b = await puppeteer.launch({ executablePath: "/usr/bin/google-chrome", args: ["--no-sandbox", "--allow-file-access-from-files", "--force-color-profile=srgb"], defaultViewport: { width: 1920, height: 1080 } });
const page = await b.newPage();
await page.goto("file:///tmp/vid/stage.html", { waitUntil: "networkidle0" });
await page.evaluate(() => document.fonts.ready);
const durs = await page.evaluate(() => window.durations);
if (mode === "preview") {
  const [scene, ...ts] = args;
  for (const t of ts) {
    await page.evaluate((i, t) => window.render(i, t), +scene, +t);
    await page.screenshot({ path: `/tmp/vid/prev-${scene}-${t}.png` });
  }
} else {
  const from = +(args[0] ?? 0), to = +(args[1] ?? durs.length - 1);
  fs.mkdirSync("/tmp/vid/parts", { recursive: true });
  for (let i = from; i <= to; i++) {
    const n = Math.round(durs[i] * 30);
    const tmp = `/tmp/vid/parts/s${String(i).padStart(2, "0")}.tmp.mp4`;
    const ff = spawn("ffmpeg", ["-y", "-loglevel", "error", "-f", "image2pipe", "-framerate", "30", "-c:v", "mjpeg", "-i", "-", "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p", "-r", "30", tmp]);
    const done = new Promise((res, rej) => ff.on("exit", (c) => (c === 0 ? res() : rej(new Error("ffmpeg " + c)))));
    for (let f = 0; f < n; f++) {
      await page.evaluate((i, t) => window.render(i, t), i, f / 30);
      const buf = await page.screenshot({ type: "jpeg", quality: 92 });
      if (!ff.stdin.write(buf)) await new Promise((r) => ff.stdin.once("drain", r));
    }
    ff.stdin.end();
    await done;
    fs.renameSync(tmp, tmp.replace(".tmp.mp4", ".mp4"));
    console.log(`scene ${i}: ${n} frames`);
  }
}
await b.close();
