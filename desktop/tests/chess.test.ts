import { describe, expect, it } from "vitest";

import { evalTone, gridToPlacement, numberLine, parsePlacement, sideToMove, START_FEN, uciSquares, whiteWin, withSideToMove } from "../frontend/lib/chess";

describe("chess helpers", () => {
  it("round-trips piece placement", () => {
    const fens = [START_FEN, "r3k3/8/8/1N6/8/8/8/4K3 w - - 0 1", "8/8/8/8/8/8/8/8 w - - 0 1"];
    for (const f of fens) expect(gridToPlacement(parsePlacement(f))).toBe(f.split(" ")[0]);
  });

  it("reads and sets the side to move", () => {
    expect(sideToMove(START_FEN)).toBe("white");
    const b = withSideToMove(START_FEN, "black");
    expect(sideToMove(b)).toBe("black");
    expect(b.split(" ")[0]).toBe(START_FEN.split(" ")[0]);
  });

  it("numbers a line from either side", () => {
    expect(numberLine(START_FEN, ["e4", "e5", "Nf3"])).toBe("1. e4 e5 2. Nf3");
    expect(numberLine("rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq - 0 1", ["e5", "Nf3"])).toBe("1... e5 2. Nf3");
  });

  it("splits UCI moves including promotions", () => {
    expect(uciSquares("e2e4")).toEqual({ from: "e2", to: "e4" });
    expect(uciSquares("a7a8q")).toEqual({ from: "a7", to: "a8" });
    expect(uciSquares("bad")).toBeNull();
  });

  it("maps evaluations to White's winning chances", () => {
    expect(whiteWin(0, null)).toBeCloseTo(50, 0);
    expect(whiteWin(300, null)).toBeGreaterThan(70);
    expect(whiteWin(-300, null)).toBeLessThan(30);
    expect(whiteWin(null, 3)).toBe(100);
    expect(whiteWin(null, -2)).toBe(0);
    expect(evalTone("+1.50")).toBe("good");
    expect(evalTone("-1.50")).toBe("bad");
  });
});
