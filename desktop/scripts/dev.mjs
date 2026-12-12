/** Development: Vite dev server (hot reload) + Electron + the Python backend from ../.venv. */
import { spawn, execFileSync } from "node:child_process";
import net from "node:net";
import path from "node:path";
import { fileURLToPath } from "node:url";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const URL = "http://127.0.0.1:5173";
const children = [];
const stop = () => {
  for (const c of children) c.kill();
  process.exit(0);
};
process.on("SIGINT", stop);
process.on("SIGTERM", stop);

const vite = spawn(process.platform === "win32" ? "npx.cmd" : "npx", ["vite", "--config", "vite.config.mts"], { cwd: root, stdio: "inherit", shell: process.platform === "win32" });
children.push(vite);

await new Promise((resolve) => {
  const tryConnect = () => {
    const s = net.connect(5173, "127.0.0.1", () => (s.end(), resolve()));
    s.on("error", () => setTimeout(tryConnect, 250));
  };
  tryConnect();
});

execFileSync(process.execPath, [path.join(root, "scripts", "build-electron.mjs")], { cwd: root, stdio: "inherit" });
const electronBin = (await import("electron")).default;
const app = spawn(electronBin, ["."], { cwd: root, stdio: "inherit", env: { ...process.env, VITE_DEV_SERVER_URL: URL } });
children.push(app);
app.on("exit", stop);
