/** Minimal chess helpers for display. Rules and legality are decided by the backend (python-chess). */

export type Grid = (string | null)[][]; // [rank8..rank1][a..h]

export const FILES = "abcdefgh";
export const START_FEN = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1";

export function parsePlacement(fen: string): Grid {
  const placement = (fen || "").trim().split(/\s+/)[0] ?? "";
  const rows = placement.split("/");
  const grid: Grid = [];
  for (let r = 0; r < 8; r++) {
    const row: (string | null)[] = [];
    for (const ch of rows[r] ?? "8") {
      if (/[1-8]/.test(ch)) for (let i = 0; i < Number(ch); i++) row.push(null);
      else if (/[pnbrqkPNBRQK]/.test(ch)) row.push(ch);
    }
    while (row.length < 8) row.push(null);
    grid.push(row.slice(0, 8));
  }
  return grid;
}

export function gridToPlacement(grid: Grid): string {
  return grid
    .map((row) => {
      let out = "";
      let empty = 0;
      for (const p of row) {
        if (!p) empty++;
        else {
          if (empty) out += empty;
          empty = 0;
          out += p;
        }
      }
      return out + (empty ? empty : "");
    })
    .join("/");
}

export function sideToMove(fen: string): "white" | "black" {
  return fen.split(/\s+/)[1] === "b" ? "black" : "white";
}

export function withSideToMove(fen: string, side: "white" | "black"): string {
  const parts = fen.trim().split(/\s+/);
  while (parts.length < 6) parts.push(["w", "-", "-", "0", "1"][parts.length - 1]);
  parts[1] = side === "white" ? "w" : "b";
  parts[3] = "-";
  return parts.join(" ");
}

export function squareName(fileIdx: number, rankIdxFromTop: number): string {
  return `${FILES[fileIdx]}${8 - rankIdxFromTop}`;
}

export function squareCoords(square: string): { file: number; row: number } {
  return { file: FILES.indexOf(square[0]), row: 8 - Number(square[1]) };
}

/** Filled glyphs for both colours (rendered with fill + outline). */
export const GLYPH: Record<string, string> = { k: "♚", q: "♛", r: "♜", b: "♝", n: "♞", p: "♟" };

export const PIECE_NAME: Record<string, string> = { k: "king", q: "queen", r: "rook", b: "bishop", n: "knight", p: "pawn" };

export function uciSquares(uci: string): { from: string; to: string } | null {
  if (!/^[a-h][1-8][a-h][1-8][qrbn]?$/.test(uci)) return null;
  return { from: uci.slice(0, 2), to: uci.slice(2, 4) };
}

/** "1. e4 e5 2. Nf3" style numbering for a SAN line starting from ``fen``. */
export function numberLine(fen: string, sans: string[]): string {
  const parts = fen.split(/\s+/);
  let moveNo = Number(parts[5] ?? 1) || 1;
  let white = parts[1] !== "b";
  const out: string[] = [];
  sans.forEach((s, i) => {
    if (white) out.push(`${moveNo}. ${s}`);
    else out.push(i === 0 ? `${moveNo}... ${s}` : s);
    if (!white) moveNo++;
    white = !white;
  });
  return out.join(" ");
}

/** Win% (0-100) for White from an evaluation; same model as the backend. */
export function whiteWin(cp: number | null, mate: number | null): number {
  if (mate !== null && mate !== undefined) return mate > 0 ? 100 : 0;
  if (cp === null || cp === undefined) return 50;
  const c = Math.max(-1500, Math.min(1500, cp));
  return 50 + 50 * (2 / (1 + Math.exp(-0.00368208 * c)) - 1);
}

export function evalTone(text: string, pov: "white" | "black" = "white"): "good" | "bad" | "neutral" {
  const neg = text.startsWith("-");
  const zero = /^[+-]?0\.0[0-9]$/.test(text) || text === "0.00";
  if (zero) return "neutral";
  const whiteBetter = !neg;
  return (pov === "white") === whiteBetter ? "good" : "bad";
}
