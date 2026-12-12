/** Coach-style review: per-move comments, grade table, and one-click review of your latest online game. */
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { fx } from "./fixtures";

const state: Record<string, unknown> = {};
vi.mock("../frontend/hooks/useApp", () => ({ useApp: () => state }));

import { CoachCard, GradeTable } from "../frontend/components/review";
import { ReviewTab } from "../frontend/pages/tabs/ReviewTab";

describe("coach card", () => {
  it("shows the grade, the headline and every engine-grounded detail", () => {
    const be2 = fx.game().review!.moves[12];
    render(<CoachCard move={be2} />);
    const card = screen.getByTestId("coach-card");
    expect(within(card).getByText("Blunder")).toBeInTheDocument();
    expect(screen.getByTestId("coach-headline")).toHaveTextContent("Be2 is a blunder.");
    expect(card).toHaveTextContent("forced mate in 1");
    expect(card).toHaveTextContent("Nf3#");
    expect(card).toHaveTextContent(`Better was ${be2.best_san}`);
  });

  it("falls back gracefully for reviews made before comments existed", () => {
    const m = fx.game().review!.moves[8];
    delete m.comment;
    render(<CoachCard move={m} />);
    expect(screen.getByTestId("coach-card")).toHaveTextContent("Review the game again for a full comment.");
  });
});

describe("grade table", () => {
  it("lists accuracy and the grade counts for both players", () => {
    const review = fx.game().review!;
    render(<GradeTable review={review} white="Student" black="Coach" />);
    const table = screen.getByTestId("grade-table");
    expect(within(table).getByText("Student")).toBeInTheDocument();
    expect(within(table).getByText(review.summary.white.accuracy!.toFixed(1))).toBeInTheDocument();
    const blunderRow = within(table).getByText("Blunder").closest("tr")!;
    expect(within(blunderRow).getAllByRole("cell").map((c) => c.textContent)).toEqual(["1", "0"]);
    // Grades nobody played are left out.
    expect(within(table).queryByText("Brilliant")).toBeNull();
  });
});

function makeApi(over: Record<string, unknown> = {}) {
  const game = fx.game();
  const unreviewed = { ...game, review: null, review_id: null };
  return {
    games: vi.fn().mockResolvedValue({ games: [] }),
    game: vi.fn().mockResolvedValue(unreviewed),
    importOnline: vi.fn().mockResolvedValue({ site: "chesscom", username: "me_player", fetched: 1, imported: 1, duplicates: 0, newest_id: game.game.id, games: [{ id: game.game.id, duplicate: false, white: "Student", black: "Coach", result: "0-1", date: null, plies: 14 }] }),
    startReview: vi.fn().mockResolvedValue({ id: "job1", game_id: game.game.id, status: "running", done: 1, total: 15, message: "", review_id: null, elapsed_s: 0 }),
    reviewJob: vi.fn().mockResolvedValue({ id: "job1", game_id: game.game.id, status: "running", done: 3, total: 15, message: "", review_id: null, elapsed_s: 1 }),
    explainReview: vi.fn().mockResolvedValue(fx.reviewExplanation()),
    samplePgns: vi.fn(),
    ...over,
  };
}

function setState(over: Record<string, unknown>) {
  for (const k of Object.keys(state)) delete state[k];
  Object.assign(state, { connected: true, status: fx.status(), settings: fx.settings(), locked: false, updateSettings: vi.fn().mockResolvedValue(null), ...over });
}

describe("review my latest game", () => {
  beforeEach(() => setState({}));

  it("imports the newest finished game and starts its review in one click", async () => {
    const api = makeApi();
    setState({ api });
    render(<ReviewTab />);
    fireEvent.change(screen.getByLabelText("Chess.com username"), { target: { value: "me_player" } });
    await act(async () => fireEvent.click(screen.getByTestId("review-latest")));
    expect(state.updateSettings).toHaveBeenCalledWith({ chesscom_username: "me_player" });
    expect(api.importOnline).toHaveBeenCalledWith("chesscom", "me_player", 10);
    await waitFor(() => expect(api.startReview).toHaveBeenCalledWith(fx.game().game.id, false));
    expect(await screen.findByText(/Reviewing move/)).toBeInTheDocument();
  });

  it("rejects malformed usernames before any request", () => {
    const api = makeApi();
    setState({ api });
    render(<ReviewTab />);
    fireEvent.change(screen.getByLabelText("Chess.com username"), { target: { value: "bad name!" } });
    expect(screen.getByTestId("review-latest")).toBeDisabled();
    expect(api.importOnline).not.toHaveBeenCalled();
  });

  it("waits for the live-game lockout instead of reviewing", async () => {
    const api = makeApi();
    const status = fx.status();
    status.safety.locked = true;
    status.safety.lockout_remaining_s = 90;
    setState({ api, locked: true, status, settings: { ...fx.settings(), chesscom_username: "me_player" } });
    render(<ReviewTab />);
    await act(async () => fireEvent.click(screen.getByTestId("review-latest")));
    expect(await screen.findByTestId("review-waiting")).toHaveTextContent("90 s left");
    expect(api.startReview).not.toHaveBeenCalled();
  });

  it("opens a reviewed game on the summary and jumps between key moments", async () => {
    const api = makeApi({ game: vi.fn().mockResolvedValue(fx.game()), games: vi.fn().mockResolvedValue({ games: [{ ...fx.game().game, reviews: 1 }] }) });
    setState({ api });
    render(<ReviewTab />);
    const row = await screen.findByTestId(`game-${fx.game().game.id}`);
    await act(async () => fireEvent.click(row));
    expect(await screen.findByTestId("review-intro")).toBeInTheDocument();
    expect(api.explainReview).toHaveBeenCalledWith(fx.game().game.id, true);
    fireEvent.click(screen.getByTestId("next-key"));
    const first = fx.game().review!.moves.find((m) => ["blunder", "mistake", "inaccuracy", "brilliant", "strong"].includes(m.category) || m.missed_tactic)!;
    expect(screen.getByTestId("coach-headline")).toHaveTextContent(first.comment!.headline);
    expect(screen.getByTestId("grade-table")).toBeInTheDocument();
  });
});
