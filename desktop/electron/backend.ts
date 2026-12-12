/** Spawns and supervises the Python backend (FastAPI + Stockfish). */
import { app } from "electron";
import { ChildProcess, spawn } from "node:child_process";
import crypto from "node:crypto";
import { EventEmitter } from "node:events";
import fs from "node:fs";
import path from "node:path";

export type BackendState = "starting" | "ready" | "restarting" | "failed" | "stopped";

export interface BackendInfo {
  state: BackendState;
  baseUrl: string | null;
  token: string;
  message?: string;
  restarts: number;
}

interface Launch { command: string; args: string[]; cwd: string; env: Record<string, string> }

export function repoRoot(): string {
  // dist-electron/main.js -> desktop -> repository root
  return path.resolve(__dirname, "..", "..");
}

export function resourcesRoot(): string {
  return app.isPackaged ? path.join(process.resourcesPath, "resources") : path.join(repoRoot(), "resources");
}

function resolveLaunch(): Launch {
  if (process.env.CHESSVISION_BACKEND_URL) throw new Error("external backend");
  if (app.isPackaged) {
    const base = process.resourcesPath;
    const py = process.platform === "win32" ? path.join(base, "python", "python.exe") : path.join(base, "python", "bin", "python3");
    // The backend is installed in the private interpreter's site-packages; -I (isolated mode)
    // ignores PYTHON* variables and user site-packages on the user's machine.
    return { command: py, args: ["-I", "-m", "chessvision.server"], cwd: path.join(base, "python"), env: {} };
  }
  const root = repoRoot();
  const venvPy = process.platform === "win32" ? path.join(root, ".venv", "Scripts", "python.exe") : path.join(root, ".venv", "bin", "python");
  const command = process.env.CHESSVISION_PYTHON || (fs.existsSync(venvPy) ? venvPy : process.platform === "win32" ? "python" : "python3");
  return { command, args: ["-m", "chessvision.server"], cwd: path.join(root, "backend"), env: { PYTHONPATH: path.join(root, "backend") } };
}

export class BackendManager extends EventEmitter {
  readonly token = crypto.randomBytes(32).toString("base64url");
  readonly adminToken = crypto.randomBytes(32).toString("base64url");
  private proc: ChildProcess | null = null;
  private info: BackendInfo = { state: "stopped", baseUrl: null, token: this.token, restarts: 0 };
  private stopping = false;
  private logStream: fs.WriteStream | null = null;

  constructor(private apiKey: () => string | null) {
    super();
  }

  get status(): BackendInfo {
    return { ...this.info };
  }

  private setInfo(patch: Partial<BackendInfo>) {
    this.info = { ...this.info, ...patch };
    this.emit("status", this.status);
  }

  async start(): Promise<BackendInfo> {
    if (process.env.CHESSVISION_BACKEND_URL) {
      // Developer mode: use an already running backend (token must be supplied).
      this.setInfo({ state: "ready", baseUrl: process.env.CHESSVISION_BACKEND_URL, token: process.env.CHESSVISION_API_TOKEN || "dev-token" });
      return this.status;
    }
    this.stopping = false;
    this.setInfo({ state: this.info.restarts ? "restarting" : "starting", message: undefined });
    const launch = resolveLaunch();
    const dataDir = app.getPath("userData");
    const logDir = path.join(dataDir, "logs");
    fs.mkdirSync(logDir, { recursive: true });
    this.logStream?.end();
    this.logStream = fs.createWriteStream(path.join(logDir, "backend-stdio.log"), { flags: "a" });

    const env: Record<string, string> = {
      ...(process.env as Record<string, string>),
      ...launch.env,
      CHESSVISION_API_TOKEN: this.token,
      CHESSVISION_ADMIN_TOKEN: this.adminToken,
      CHESSVISION_DATA_DIR: dataDir,
      CHESSVISION_RESOURCES_DIR: resourcesRoot(),
      CHESSVISION_PORT: "0",
      CHESSVISION_UI_PID: String(process.pid),
      CHESSVISION_WATCH_STDIN: "1",
      PYTHONUNBUFFERED: "1",
    };
    delete env.ELECTRON_RUN_AS_NODE;
    const key = this.apiKey();
    if (key) env.ANTHROPIC_API_KEY = key;
    else delete env.ANTHROPIC_API_KEY;

    return new Promise((resolve) => {
      let settled = false;
      const finish = (info: BackendInfo) => {
        if (!settled) {
          settled = true;
          resolve(info);
        }
      };
      let proc: ChildProcess;
      try {
        proc = spawn(launch.command, launch.args, { cwd: launch.cwd, env, stdio: ["pipe", "pipe", "pipe"], windowsHide: true });
      } catch (err) {
        this.setInfo({ state: "failed", message: `Could not start the backend: ${String(err)}` });
        return finish(this.status);
      }
      this.proc = proc;
      const timeout = setTimeout(() => {
        if (this.info.state !== "ready") {
          this.setInfo({ state: "failed", message: "The analysis backend did not start within 90 seconds." });
          proc.kill();
          finish(this.status);
        }
      }, 90_000);
      let buf = "";
      proc.stdout?.on("data", (chunk: Buffer) => {
        this.logStream?.write(chunk);
        buf += chunk.toString("utf8");
        let idx: number;
        while ((idx = buf.indexOf("\n")) >= 0) {
          const line = buf.slice(0, idx).trim();
          buf = buf.slice(idx + 1);
          const m = /^CHESSVISION_READY (\{.*\})$/.exec(line);
          if (m) {
            const { port } = JSON.parse(m[1]);
            clearTimeout(timeout);
            this.setInfo({ state: "ready", baseUrl: `http://127.0.0.1:${port}`, message: undefined });
            finish(this.status);
          }
        }
      });
      proc.stderr?.on("data", (chunk: Buffer) => this.logStream?.write(chunk));
      proc.on("error", (err) => {
        clearTimeout(timeout);
        this.setInfo({ state: "failed", message: `Backend process error: ${err.message}` });
        finish(this.status);
      });
      proc.on("exit", (code, signal) => {
        clearTimeout(timeout);
        this.proc = null;
        if (this.stopping) {
          this.setInfo({ state: "stopped", baseUrl: null });
          return finish(this.status);
        }
        const msg = `Backend exited (code ${code ?? "?"}${signal ? `, ${signal}` : ""}).`;
        if (this.info.restarts < 3) {
          this.setInfo({ state: "restarting", baseUrl: null, message: msg, restarts: this.info.restarts + 1 });
          setTimeout(() => this.start().then(finish), 1000 * this.info.restarts);
        } else {
          this.setInfo({ state: "failed", baseUrl: null, message: `${msg} It was restarted 3 times; see the log in ${logDir}.` });
          finish(this.status);
        }
      });
    });
  }

  /** Pass a new API key to the running backend over the admin channel. */
  async pushCredentials(key: string | null): Promise<boolean> {
    if (!this.info.baseUrl || this.info.state !== "ready") return false;
    const res = await fetch(`${this.info.baseUrl}/api/internal/credentials`, {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-ChessVision-Admin": this.adminToken },
      body: JSON.stringify({ anthropic_api_key: key }),
    });
    return res.ok;
  }

  async stop(): Promise<void> {
    this.stopping = true;
    const proc = this.proc;
    if (!proc) return;
    const exited = new Promise<void>((r) => proc.once("exit", () => r()));
    try {
      if (this.info.baseUrl) {
        await fetch(`${this.info.baseUrl}/api/internal/shutdown`, {
          method: "POST",
          headers: { "X-ChessVision-Admin": this.adminToken },
          signal: AbortSignal.timeout(2000),
        });
      }
    } catch {
      /* fall through to stdin close / kill */
    }
    proc.stdin?.end(); // the backend exits when stdin closes
    const timer = new Promise<void>((r) => setTimeout(r, 6000));
    await Promise.race([exited, timer]);
    if (this.proc) {
      this.proc.kill();
    }
    this.logStream?.end();
  }
}
