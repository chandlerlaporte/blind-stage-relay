/**
 * Anthropic API key storage using Electron safeStorage (DPAPI on Windows).
 * The key never reaches the renderer; it is handed to the local backend only.
 */
import { app, safeStorage } from "electron";
import fs from "node:fs";
import path from "node:path";

const FILE = () => path.join(app.getPath("userData"), "credentials.bin");

export function encryptionAvailable(): boolean {
  return safeStorage.isEncryptionAvailable();
}

export function loadApiKey(): string | null {
  try {
    const buf = fs.readFileSync(FILE());
    if (!encryptionAvailable()) return null;
    const key = safeStorage.decryptString(buf).trim();
    return key || null;
  } catch {
    return null;
  }
}

export function saveApiKey(key: string): void {
  if (!encryptionAvailable()) {
    throw new Error("Secure credential storage is not available on this system. Set ANTHROPIC_API_KEY instead.");
  }
  fs.mkdirSync(path.dirname(FILE()), { recursive: true });
  fs.writeFileSync(FILE(), safeStorage.encryptString(key.trim()), { mode: 0o600 });
}

export function clearApiKey(): void {
  try {
    fs.rmSync(FILE(), { force: true });
  } catch {
    /* ignore */
  }
}

/** Key from secure storage first, then the environment (for developers). */
export function resolveApiKey(): { key: string | null; source: "secure_storage" | "environment" | null } {
  const stored = loadApiKey();
  if (stored) return { key: stored, source: "secure_storage" };
  const env = process.env.ANTHROPIC_API_KEY?.trim();
  if (env) return { key: env, source: "environment" };
  return { key: null, source: null };
}

export function looksLikeAnthropicKey(key: string): boolean {
  return /^sk-ant-[A-Za-z0-9_\-]{20,}$/.test(key.trim());
}
