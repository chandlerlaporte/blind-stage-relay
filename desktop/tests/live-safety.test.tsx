/** The overlay must hide every recommendation when the fair-play gate refuses or a live game is detected. */
import { render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { fx } from "./fixtures";

const state: Record<string, unknown> = {};
vi.mock("../frontend/hooks/useApp", () => ({ useApp: () => state }));

import { LiveTab } from "../frontend/pages/tabs/LiveTab";
import { CompareTab } from "../frontend/pages/tabs/CompareTab";
import { BreakdownTab } from "../frontend/pages/tabs/BreakdownTab";

function setState(over: Record<string, unknown>) {
  for (const k of Object.keys(state)) delete state[k];
  const a = fx.analysis();
  Object.assign(state, {
    analysis: a,
    position: { fen: a.fen, source: "screen", historyUci: [], historySan: [], recognition: null },
    blocked: null,
    locked: false,
    status: fx.status(),
    watch: null,
    analyzing: false,
    progress: null,
    explanation: null,
    explaining: false,
    screenContext: null,
    selectRegion: vi.fn(),
    captureOnce: vi.fn(),
    startWatch: vi.fn(),
    stopWatch: vi.fn(),
    recognizeImage: vi.fn(),
    reanalyze: vi.fn(),
    explain: vi.fn(),
    reportError: vi.fn(),
    ...over,
  });
}

describe("fail-closed overlay", () => {
  beforeEach(() => setState({}));

  it("shows engine suggestions when allowed", () => {
    render(<LiveTab onEdit={() => undefined} />);
    expect(screen.getByTestId("best-move")).toBeInTheDocument();
    expect(screen.queryByTestId("safety-banner")).toBeNull();
    expect(screen.getAllByTestId(/^arrow-/).length).toBeGreaterThan(0);
  });

  it("hides suggestions, arrows and evaluation during a live-game lockout", () => {
    setState({ locked: true });
    render(<LiveTab onEdit={() => undefined} />);
    expect(screen.getByTestId("safety-banner")).toHaveTextContent("live game detected");
    expect(screen.queryByTestId("best-move")).toBeNull();
    expect(screen.queryByTestId(/^candidate-/)).toBeNull();
    expect(screen.queryAllByTestId(/^arrow-/)).toHaveLength(0);
    expect(screen.getByRole("meter")).toHaveAttribute("aria-label", "No evaluation");
  });

  it("hides suggestions when the screen context is unverified", () => {
    setState({ blocked: { allowed: false, reason_code: "screen_context_unverified", message: "Unknown window.", source: "screen", context: null, lockout_remaining_s: 0 } });
    render(<LiveTab onEdit={() => undefined} />);
    expect(screen.getByTestId("safety-banner")).toHaveTextContent("Unknown window.");
    expect(screen.queryByTestId("best-move")).toBeNull();
    expect(screen.queryAllByTestId(/^arrow-/)).toHaveLength(0);
  });

  it("keeps the comparison and breakdown tabs empty while locked", () => {
    setState({ locked: true });
    render(
      <>
        <CompareTab />
        <BreakdownTab />
      </>,
    );
    expect(screen.queryByTestId("compare")).toBeNull();
    expect(screen.queryByTestId("breakdown")).toBeNull();
  });
});
