import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { Board } from "../frontend/components/Board";
import { BestMoveCard, CandidateList } from "../frontend/components/Candidates";
import { BarList, TrendChart } from "../frontend/components/charts";
import { EvalBar } from "../frontend/components/EvalBar";
import { ExplanationPanel } from "../frontend/components/ExplanationPanel";
import { PositionEditor } from "../frontend/components/PositionEditor";
import { EvalGraph, EvalTable, MoveList } from "../frontend/components/review";
import { SafetyBanner } from "../frontend/components/SafetyBanner";
import { START_FEN } from "../frontend/lib/chess";
import type { Api } from "../frontend/services/api";
import { BreakdownView } from "../frontend/pages/tabs/BreakdownTab";
import { CompareView } from "../frontend/pages/tabs/CompareTab";
import { StatsView } from "../frontend/pages/tabs/StatsTab";
import { fx } from "./fixtures";

describe("Board", () => {
  it("draws all 32 pieces of the start position", () => {
    const { container } = render(<Board fen={START_FEN} />);
    expect(container.querySelectorAll("[data-piece]")).toHaveLength(32);
  });

  it("flips for Black at the bottom", () => {
    const { container } = render(<Board fen="4k3/8/8/8/8/8/8/R3K3 w - - 0 1" orientation="black" />);
    const rook = container.querySelector('[data-piece="R"]') as SVGTextElement;
    // a1 is at the top-right when Black is at the bottom.
    expect(Number(rook.getAttribute("x"))).toBeGreaterThan(700);
    expect(Number(rook.getAttribute("y"))).toBeLessThan(100);
  });

  it("renders arrows and marks uncertain squares", () => {
    const { container } = render(<Board fen={START_FEN} arrows={[{ from: "e2", to: "e4", color: "#53c556", label: "1" }]} uncertain={["e2", "d7"]} />);
    expect(screen.getByTestId("arrow-0")).toBeInTheDocument();
    expect(container.querySelectorAll("[data-uncertain]")).toHaveLength(2);
  });

  it("reports clicked squares", () => {
    const onClick = vi.fn();
    const { container } = render(<Board fen={START_FEN} onSquareClick={onClick} />);
    fireEvent.click(container.querySelector('[data-square="e4"]')!);
    expect(onClick).toHaveBeenCalledWith("e4");
  });
});

describe("engine output", () => {
  it("shows the best move, the candidates and the opponent's threat", () => {
    const a = fx.analysis();
    render(
      <>
        <BestMoveCard analysis={a} />
        <CandidateList analysis={a} />
      </>,
    );
    expect(screen.getByTestId("best-move")).toHaveTextContent("Bb5");
    expect(screen.getByTestId("candidate-1")).toHaveTextContent("Bb5");
    expect(screen.getByTestId("candidate-2")).toHaveTextContent("d4");
    expect(screen.getByTestId("candidate-3")).toHaveTextContent("Bc4");
  });

  it("eval bar exposes the evaluation to assistive tech", () => {
    render(<EvalBar whiteCp={120} whiteMate={null} text="+1.20" />);
    const m = screen.getByRole("meter");
    expect(m).toHaveAttribute("aria-label", expect.stringContaining("+1.20"));
    expect(Number(m.getAttribute("aria-valuenow"))).toBeGreaterThan(50);
  });

  it("compares the top moves with sane win-chance gaps", () => {
    render(<CompareView analysis={fx.analysis()} />);
    const text = screen.getByTestId("compare").textContent!;
    const gaps = [...text.matchAll(/−([\d.]+)% win chance/g)].map((m) => Number(m[1]));
    expect(gaps).toHaveLength(2);
    for (const g of gaps) expect(g).toBeGreaterThanOrEqual(0), expect(g).toBeLessThanOrEqual(100);
  });

  it("breaks the position down and names the opening from the database", () => {
    render(<BreakdownView analysis={fx.analysis()} />);
    const el = screen.getByTestId("breakdown");
    expect(el).toHaveTextContent("Material");
    expect(el).toHaveTextContent("King safety");
    expect(el).toHaveTextContent("C44");
  });

  it("does not invent an opening name outside the database", () => {
    const a = fx.analysis();
    a.opening = null;
    render(<BreakdownView analysis={a} />);
    expect(screen.getByText(/not in the opening database/)).toBeInTheDocument();
  });
});

describe("explanations", () => {
  it("renders sections A to G", () => {
    render(<ExplanationPanel result={fx.explanation()} loading={false} available onExplain={() => undefined} />);
    for (const t of ["Best move", "Strategic purpose", "Tactical ideas", "Expected reply", "Alternatives", "Long-term plan", "Weaknesses"]) {
      expect(screen.getByText(new RegExp(t))).toBeInTheDocument();
    }
  });

  it("flags unverified explanations and lists moves the engine never played", () => {
    const r = fx.explanation();
    r.status = "unverified";
    r.validation.unverified_moves = ["Qh5"];
    render(<ExplanationPanel result={r} loading={false} available onExplain={() => undefined} />);
    expect(screen.getByText("partly unverified")).toBeInTheDocument();
    expect(screen.getByText(/Qh5/)).toBeInTheDocument();
  });

  it("offers only the offline summary when Claude is unavailable", () => {
    const onExplain = vi.fn();
    render(<ExplanationPanel result={null} loading={false} available={false} unavailableReason="No API key." onExplain={onExplain} />);
    expect(screen.queryByText(/Explain with Claude/)).toBeNull();
    fireEvent.click(screen.getByText("Offline summary"));
    expect(onExplain).toHaveBeenCalledWith(true);
  });
});

describe("safety banner", () => {
  it("explains a live-game lockout", () => {
    render(<SafetyBanner decision={null} locked lockoutRemaining={90} />);
    expect(screen.getByTestId("safety-banner")).toHaveTextContent("live game detected");
    expect(screen.getByTestId("safety-banner")).toHaveTextContent("90 s");
  });

  it("explains an unverified screen context", () => {
    render(
      <SafetyBanner
        decision={{ allowed: false, reason_code: "screen_context_unverified", message: "Could not confirm this is an analysis board.", source: "screen", context: null, lockout_remaining_s: 0 }}
        locked={false}
      />,
    );
    expect(screen.getByTestId("safety-banner")).toHaveTextContent("Could not confirm");
  });

  it("renders nothing when recommendations are allowed", () => {
    const { container } = render(<SafetyBanner decision={null} locked={false} />);
    expect(container).toBeEmptyDOMElement();
  });
});

describe("game review", () => {
  it("draws the eval graph with graded-move markers and a hover tooltip", () => {
    const review = fx.game().review!;
    const onSelect = vi.fn();
    const { container } = render(<EvalGraph review={review} selected={0} onSelect={onSelect} />);
    expect(container.querySelectorAll("circle").length).toBeGreaterThanOrEqual(review.critical_moments.length);
    expect(screen.getByLabelText("Marker legend")).toHaveTextContent("Blunder");
    const svg = container.querySelector("svg")!;
    fireEvent.mouseMove(svg, { clientX: 300 });
    expect(screen.getByRole("status")).toHaveTextContent(/White \d+%/);
    fireEvent.click(svg, { clientX: 300 });
    expect(onSelect).toHaveBeenCalled();
  });

  it("has a table view of the same data", () => {
    const review = fx.game().review!;
    render(<EvalTable review={review} />);
    expect(screen.getAllByRole("row")).toHaveLength(review.moves.length + 1);
    expect(screen.getByText("Blunder")).toBeInTheDocument();
  });

  it("lists moves with grades and selects a ply", () => {
    const review = fx.game().review!;
    const onSelect = vi.fn();
    render(<MoveList moves={review.moves} selected={0} onSelect={onSelect} />);
    const blunder = review.moves.find((m) => m.category === "blunder")!;
    const btn = screen.getByTestId(`move-${blunder.ply}`);
    expect(btn).toHaveTextContent(blunder.san);
    expect(btn.querySelector('[title="Blunder"]')).not.toBeNull();
    fireEvent.click(btn);
    expect(onSelect).toHaveBeenCalledWith(blunder.ply);
  });
});

describe("statistics", () => {
  it("shows totals, grades, mistakes and openings", () => {
    render(<StatsView stats={fx.stats()} />);
    const el = screen.getByTestId("stats");
    expect(el).toHaveTextContent("Games analyzed");
    expect(el).toHaveTextContent("Left material hanging");
    expect(el).toHaveTextContent("Italian Game");
  });

  it("switches the trend to a table", () => {
    const s = fx.stats();
    render(<StatsView stats={s} />);
    fireEvent.click(screen.getAllByRole("button", { name: "Table" })[0]);
    expect(screen.getByText("Student vs Coach")).toBeInTheDocument();
  });

  it("bar list puts the value at the tip and trend chart has a legend", () => {
    render(
      <>
        <BarList label="x" items={[{ label: "Blunder", value: 3 }]} />
        <TrendChart points={[{ label: "g1", value: 80, avg: 80, date: null }, { label: "g2", value: 90, avg: 85, date: null }]} />
      </>,
    );
    expect(screen.getByText("3")).toBeInTheDocument();
    expect(screen.getByText("Moving average")).toBeInTheDocument();
  });
});

describe("position editor", () => {
  const api = (valid: boolean) =>
    ({
      validate: vi.fn(async (fen: string) => (valid ? { valid: true, fen, errors: [], warnings: [], repaired: false } : { valid: false, fen: null, errors: [{ code: "no_king", message: "Black has no king." }], warnings: [], repaired: false })),
    }) as unknown as Api;

  it("confirms only a position the backend validated", async () => {
    const onConfirm = vi.fn();
    render(<PositionEditor api={api(true)} initialFen={START_FEN} onConfirm={onConfirm} />);
    await screen.findByText(/Legal position/);
    fireEvent.click(screen.getByRole("button", { name: "Analyze" }));
    expect(onConfirm).toHaveBeenCalledWith(START_FEN);
  });

  it("shows validation errors and blocks confirmation", async () => {
    const onConfirm = vi.fn();
    render(<PositionEditor api={api(false)} initialFen="4k3/8/8/8/8/8/8/4K3 w - - 0 1" onConfirm={onConfirm} />);
    await screen.findByText("Black has no king.");
    expect(screen.getByRole("button", { name: "Analyze" })).toBeDisabled();
  });

  it("places pieces and switches the side to move", async () => {
    const a = api(true);
    const { container } = render(<PositionEditor api={a} initialFen="4k3/8/8/8/8/8/8/4K3 w - - 0 1" onConfirm={() => undefined} />);
    fireEvent.click(screen.getByLabelText("Place white Q"));
    fireEvent.click(container.querySelector('[data-square="d1"]')!);
    fireEvent.click(screen.getByRole("radio", { name: "black" }));
    await waitFor(() => expect(screen.getByLabelText("FEN")).toHaveValue("4k3/8/8/8/8/8/8/3QK3 b - - 0 1"));
  });
});
