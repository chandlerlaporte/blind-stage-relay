/**
 * Build the Windows installer from Linux or macOS without Wine.
 *  1. electron-builder --dir (unpacked win-x64 app, no executable editing)
 *  2. makensis (native binary shipped with electron-builder) with installer-cross/chessvision.nsi
 * On Windows use `npm run dist:win` (electron-builder's NSIS target) instead.
 */
import { execFileSync } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const pkg = JSON.parse(fs.readFileSync(path.join(root, "package.json"), "utf8"));
const run = (cmd, args, opts = {}) => execFileSync(cmd, args, { stdio: "inherit", cwd: root, ...opts });

run("npx", ["electron-builder", "--win", "--x64", "--dir", "--publish", "never", "-c.win.signAndEditExecutable=false"]);

const cache = process.env.ELECTRON_BUILDER_CACHE || path.join(os.homedir(), process.platform === "darwin" ? "Library/Caches/electron-builder" : ".cache/electron-builder");
const nsisRoot = fs.readdirSync(cache).filter((d) => d.startsWith("nsis-") && !d.startsWith("nsis-resources")).map((d) => path.join(cache, d));
let nsisDir = null;
for (const d of nsisRoot) for (const sub of fs.readdirSync(d)) if (fs.existsSync(path.join(d, sub, "Stubs"))) nsisDir = path.join(d, sub);
if (!nsisDir) {
  // Fetch the toolset once via electron-builder's own downloader.
  console.error("NSIS toolset not in cache. Run `npx electron-builder --win nsis` once (it downloads NSIS) and retry.");
  process.exit(1);
}
const makensis = path.join(nsisDir, process.platform === "darwin" ? "mac" : "linux", "makensis");
fs.chmodSync(makensis, 0o755);
const out = path.join(root, "release", `ChessVision-AI-Setup-${pkg.version}.exe`);
run(makensis, ["-V2", "-INPUTCHARSET", "UTF8", `-DVERSION=${pkg.version}`, `-DSRC=${path.join(root, "release", "win-unpacked")}`, `-DOUTFILE=${out}`, path.join(root, "installer-cross", "chessvision.nsi")], {
  env: { ...process.env, NSISDIR: nsisDir },
  cwd: path.join(root, "build"),
});
const mb = (fs.statSync(out).size / 1024 / 1024).toFixed(1);
console.log(`Installer: ${out} (${mb} MiB)`);
