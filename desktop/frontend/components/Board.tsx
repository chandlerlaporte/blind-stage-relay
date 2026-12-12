/** SVG chessboard with candidate arrows, highlights and recognition confidence marks. */
import { FILES, GLYPH, parsePlacement, squareCoords, squareName } from "../lib/chess";

export interface Arrow { from: string; to: string; color: string; /** scale factor, 1 = default */ width?: number; label?: string; dashed?: boolean; opacity?: number }

interface Props {
  fen: string;
  orientation?: "white" | "black";
  arrows?: Arrow[];
  highlights?: { square: string; color: string }[];
  uncertain?: string[];
  selected?: string | null;
  onSquareClick?: (square: string) => void;
  className?: string;
  label?: string;
}

const LIGHT = "#d9d3c4";
const DARK = "#8a7a63";
const S = 100; // square size in viewBox units

function center(square: string, flip: boolean) {
  const { file, row } = squareCoords(square);
  const x = flip ? 7 - file : file;
  const y = flip ? 7 - row : row;
  return { x: x * S + S / 2, y: y * S + S / 2 };
}

function ArrowShape({ a, flip, idx }: { a: Arrow; flip: boolean; idx: number }) {
  const p0 = center(a.from, flip);
  const p1 = center(a.to, flip);
  const dx = p1.x - p0.x;
  const dy = p1.y - p0.y;
  const len = Math.hypot(dx, dy) || 1;
  const ux = dx / len;
  const uy = dy / len;
  const w = 16 * (a.width ?? 1); // width is a scale factor
  const head = w * 2.4;
  const start = { x: p0.x + ux * 18, y: p0.y + uy * 18 };
  const end = { x: p1.x - ux * head * 0.75, y: p1.y - uy * head * 0.75 };
  const tip = { x: p1.x - ux * 10, y: p1.y - uy * 10 };
  const nx = -uy;
  const ny = ux;
  const lx = Math.min(p1.x + 32, 800 - 17);
  const ly = Math.max(p1.y - 32, 17);
  const headPts = [
    `${tip.x},${tip.y}`,
    `${end.x + nx * head * 0.55},${end.y + ny * head * 0.55}`,
    `${end.x - nx * head * 0.55},${end.y - ny * head * 0.55}`,
  ].join(" ");
  return (
    <g opacity={a.opacity ?? 0.85} data-testid={`arrow-${idx}`} pointerEvents="none">
      <line x1={start.x} y1={start.y} x2={end.x} y2={end.y} stroke={a.color} strokeWidth={w} strokeLinecap="round" strokeDasharray={a.dashed ? `${w * 1.4} ${w}` : undefined} />
      <polygon points={headPts} fill={a.color} />
      {a.label && (
        <g>
          <circle cx={lx} cy={ly} r={15} fill="#0e1012" stroke={a.color} strokeWidth={3} />
          <text x={lx} y={ly + 6} textAnchor="middle" fontSize={18} fontWeight={700} fill="#e8eaed">
            {a.label}
          </text>
        </g>
      )}
    </g>
  );
}

export function Board({ fen, orientation = "white", arrows = [], highlights = [], uncertain = [], selected, onSquareClick, className, label }: Props) {
  const grid = parsePlacement(fen);
  const flip = orientation === "black";
  const squares = [];
  const pieces = [];
  for (let r = 0; r < 8; r++) {
    for (let f = 0; f < 8; f++) {
      const sq = squareName(f, r);
      const x = (flip ? 7 - f : f) * S;
      const y = (flip ? 7 - r : r) * S;
      const light = (r + f) % 2 === 0;
      squares.push(
        <rect
          key={sq}
          x={x}
          y={y}
          width={S}
          height={S}
          fill={light ? LIGHT : DARK}
          data-square={sq}
          onClick={onSquareClick ? () => onSquareClick(sq) : undefined}
          style={onSquareClick ? { cursor: "pointer" } : undefined}
        />,
      );
      const p = grid[r][f];
      if (p) {
        const white = p === p.toUpperCase();
        pieces.push(
          <text
            key={`p-${sq}`}
            x={x + S / 2}
            y={y + S * 0.8}
            textAnchor="middle"
            fontSize={S * 0.84}
            fontFamily="ChessGlyphs, 'DejaVu Sans', 'Segoe UI Symbol', sans-serif"
            fill={white ? "#f7f5f0" : "#1d1d1f"}
            stroke={white ? "#1d1d1f" : "#f0ece2"}
            strokeWidth={white ? 2.4 : 1.4}
            paintOrder="stroke"
            pointerEvents="none"
            data-piece={p}
          >
            {GLYPH[p.toLowerCase()]}
          </text>,
        );
      }
    }
  }
  const files = flip ? [...FILES].reverse() : [...FILES];
  const ranks = flip ? ["1", "2", "3", "4", "5", "6", "7", "8"] : ["8", "7", "6", "5", "4", "3", "2", "1"];
  return (
    <svg viewBox="0 0 800 800" className={className} role="img" aria-label={label ?? `Chess position ${fen}`} data-fen={fen}>
      {squares}
      {highlights.map((h) => {
        const c = center(h.square, flip);
        return <rect key={`h-${h.square}`} x={c.x - S / 2} y={c.y - S / 2} width={S} height={S} fill={h.color} pointerEvents="none" />;
      })}
      {selected && (() => {
        const c = center(selected, flip);
        return <rect x={c.x - S / 2 + 3} y={c.y - S / 2 + 3} width={S - 6} height={S - 6} fill="none" stroke="#338ced" strokeWidth={6} pointerEvents="none" />;
      })()}
      {uncertain.map((sq) => {
        const c = center(sq, flip);
        return <rect key={`u-${sq}`} x={c.x - S / 2 + 4} y={c.y - S / 2 + 4} width={S - 8} height={S - 8} fill="none" stroke="#fbb315" strokeWidth={5} strokeDasharray="12 8" pointerEvents="none" data-uncertain={sq} />;
      })}
      {pieces}
      {files.map((f, i) => (
        <text key={`f-${f}`} x={i * S + S - 8} y={800 - 6} textAnchor="end" fontSize={17} fontWeight={600} fill={(i + 7) % 2 === 0 ? DARK : LIGHT} pointerEvents="none">
          {f}
        </text>
      ))}
      {ranks.map((r, i) => (
        <text key={`r-${r}`} x={6} y={i * S + 20} fontSize={17} fontWeight={600} fill={i % 2 === 0 ? DARK : LIGHT} pointerEvents="none">
          {r}
        </text>
      ))}
      {arrows.map((a, i) => (
        <ArrowShape key={`a-${i}-${a.from}${a.to}`} a={a} flip={flip} idx={i} />
      ))}
    </svg>
  );
}
