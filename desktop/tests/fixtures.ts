import analysis from "../frontend/test-fixtures/analysis.json";
import explanation from "../frontend/test-fixtures/explanation.json";
import game from "../frontend/test-fixtures/game.json";
import reviewExplanation from "../frontend/test-fixtures/review_explanation.json";
import settings from "../frontend/test-fixtures/settings.json";
import stats from "../frontend/test-fixtures/stats.json";
import status from "../frontend/test-fixtures/status.json";
import type { Analysis, ExplanationResult, GameDetail, ReviewExplanation, Settings, Stats, Status } from "../frontend/services/types";

const clone = <T,>(x: unknown): T => structuredClone(x) as T;
export const fx = {
  analysis: () => clone<Analysis>(analysis),
  explanation: () => clone<ExplanationResult>(explanation),
  game: () => clone<GameDetail>(game),
  reviewExplanation: () => clone<ExplanationResult<ReviewExplanation>>(reviewExplanation),
  settings: () => clone<Settings>(settings),
  stats: () => clone<Stats>(stats),
  status: () => clone<Status>(status),
};
