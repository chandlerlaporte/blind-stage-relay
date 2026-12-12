/** Every IPC payload from a renderer is validated here before use. */
import { z } from "zod";

export const PrefsPatch = z
  .object({
    opacity: z.number().min(0.35).max(1).optional(),
    alwaysOnTop: z.boolean().optional(),
    compact: z.boolean().optional(),
    contentProtection: z.boolean().optional(),
    toggleShortcut: z
      .string()
      .max(60)
      .regex(/^[A-Za-z0-9+]+$/)
      .optional(),
    lastRegion: z
      .object({
        left: z.number().int().min(-100000).max(100000),
        top: z.number().int().min(-100000).max(100000),
        width: z.number().int().min(64).max(16384),
        height: z.number().int().min(64).max(16384),
        displayId: z.number().int().optional(),
      })
      .strict()
      .nullable()
      .optional(),
  })
  .strict();

export const RegionResult = z
  .object({
    x: z.number().finite(),
    y: z.number().finite(),
    width: z.number().finite().min(16).max(20000),
    height: z.number().finite().min(16).max(20000),
  })
  .strict()
  .nullable();

export const ApiKeyInput = z.object({ key: z.string().min(10).max(400) }).strict();

export const OpenSettings = z.object({ section: z.enum(["engine", "claude", "capture", "overlay", "safety", "data", "about"]).optional() }).strict().optional();

export const ExternalUrl = z.object({ url: z.string().url().max(300) }).strict();

/** Only these sites can be opened from the UI (documentation and downloads). */
export const EXTERNAL_ALLOWLIST = [
  "https://console.anthropic.com/",
  "https://docs.anthropic.com/",
  "https://stockfishchess.org/",
  "https://github.com/official-stockfish/",
  "https://github.com/lichess-org/chess-openings",
  "https://www.gnu.org/licenses/",
];

export function isAllowedExternal(url: string): boolean {
  return EXTERNAL_ALLOWLIST.some((p) => url.startsWith(p));
}
