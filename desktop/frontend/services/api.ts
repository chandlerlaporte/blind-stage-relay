/** HTTP client for the local backend. The API token is per launch; no secrets are sent. */
import type {
  Analysis, CaptureResult, ExplanationResult, GameDetail, GameRow, OnlineImportResult, OnlineSite, Opening, Region, Review, ReviewExplanation,
  ReviewJob, SafetyStatus, Settings, Stats, Status, ValidateResult, VisionProfile, WatchState,
} from "./types";

export class ApiError extends Error {
  constructor(public status: number, public code: string, message: string, public detail: Record<string, unknown> = {}) {
    super(message);
  }
  get blocked(): boolean {
    return this.status === 403 && this.code === "blocked";
  }
}

export type Source = "manual" | "pgn" | "offline" | "screen" | "image" | "demo";

export interface AnalyzeRequest {
  fen: string;
  source: Source;
  preset?: "quick" | "balanced" | "deep";
  depth?: number;
  time_ms?: number;
  multipv?: number;
  history_uci?: string[];
  include_threats?: boolean;
  request_id?: string;
}

export class Api {
  constructor(public baseUrl: string, private token: string) {}

  get wsUrl(): string {
    return `${this.baseUrl.replace(/^http/, "ws")}/api/ws?token=${encodeURIComponent(this.token)}`;
  }

  async request<T>(method: string, path: string, body?: unknown, timeoutMs = 120_000): Promise<T> {
    let res: Response;
    try {
      res = await fetch(`${this.baseUrl}/api${path}`, {
        method,
        headers: { "X-ChessVision-Token": this.token, ...(body !== undefined ? { "Content-Type": "application/json" } : {}) },
        body: body !== undefined ? JSON.stringify(body) : undefined,
        signal: AbortSignal.timeout(timeoutMs),
      });
    } catch (err) {
      throw new ApiError(0, "network", "The analysis backend is not reachable.", { cause: String(err) });
    }
    const text = await res.text();
    let data: unknown = null;
    try {
      data = text ? JSON.parse(text) : null;
    } catch {
      data = null;
    }
    if (!res.ok) {
      const d = ((data as { detail?: unknown })?.detail ?? {}) as Record<string, unknown>;
      const msg = typeof d.message === "string" ? d.message : typeof d === "string" ? d : `Request failed (${res.status}).`;
      throw new ApiError(res.status, String(d.error ?? res.status), String(msg), d);
    }
    return data as T;
  }

  status = () => this.request<Status>("GET", "/status");
  safety = () => this.request<SafetyStatus>("GET", "/safety");
  safetyEvents = (limit = 50) => this.request<{ events: { created_at: string; decision: string; reason_code: string; source: string; detail: string | null }[] }>("GET", `/safety/events?limit=${limit}`);
  getSettings = () => this.request<Settings>("GET", "/settings");
  patchSettings = (patch: Partial<Settings>) => this.request<Settings>("PATCH", "/settings", patch);
  restartEngine = () => this.request<Status["engine"]>("POST", "/engine/restart");
  testClaude = () => this.request<{ ok: boolean; code?: string; message?: string; model?: string }>("POST", "/ai/test");
  backup = () => this.request<{ backup: string | null }>("POST", "/system/backup");

  validate = (fen: string) => this.request<ValidateResult>("POST", "/position/validate", { fen });
  move = (fen: string, move: string) => this.request<{ fen: string; san: string; uci: string }>("POST", "/position/move", { fen, move });
  analyze = (req: AnalyzeRequest) => this.request<Analysis>("POST", "/analysis", req);
  explain = (req: AnalyzeRequest & { history_san?: string[]; force_offline?: boolean }) =>
    this.request<{ analysis: Analysis; explanation: ExplanationResult }>("POST", "/analysis/explain", req, 240_000);
  identifyOpening = (fen: string, history_uci?: string[]) => this.request<{ opening: Opening | null }>("POST", "/openings/identify", { fen, history_uci });

  recognizeImage = (image: string) => this.request<CaptureResult>("POST", "/vision/recognize-image", { image });
  capture = (region: Region) => this.request<CaptureResult>("POST", "/vision/capture", { region });
  calibrate = (body: { name: string; orientation?: "auto" | "white" | "black"; region?: Region; image?: string }) =>
    this.request<{ profile_id: number; name: string; self_check: boolean; flipped: boolean; templates: number }>("POST", "/vision/calibrate", body);
  profiles = () => this.request<{ profiles: VisionProfile[]; active_profile_id: number | null }>("GET", "/vision/profiles");
  activateProfile = (id: number) => this.request("POST", `/vision/profiles/${id}/activate`);
  deactivateProfile = () => this.request("POST", "/vision/profiles/deactivate");
  deleteProfile = (id: number) => this.request("DELETE", `/vision/profiles/${id}`);
  startWatch = (region: Region) => this.request<WatchState>("POST", "/vision/watch/start", { region });
  stopWatch = () => this.request<WatchState>("POST", "/vision/watch/stop");
  watchState = () => this.request<WatchState>("GET", "/vision/watch");
  sampleBoard = (theme = "green") => this.request<{ image: string; fen: string }>("GET", `/vision/sample-board?theme=${theme}`);

  importPgn = (pgn: string, source: "pgn" | "file" | "paste" | "sample" = "pgn") =>
    this.request<{ games: { id: number; duplicate: boolean; white: string | null; black: string | null; result: string; plies: number; warnings: string[] }[]; imported: number; duplicates: number }>(
      "POST", "/games/import", { pgn, source },
    );
  games = () => this.request<{ games: GameRow[] }>("GET", "/games");
  game = (id: number) => this.request<GameDetail>("GET", `/games/${id}`);
  deleteGame = (id: number) => this.request("DELETE", `/games/${id}`);
  startReview = (id: number, force = false) => this.request<ReviewJob>("POST", `/games/${id}/review`, { force });
  reviewJob = (jobId: string) => this.request<ReviewJob>("GET", `/reviews/jobs/${jobId}`);
  cancelReview = (jobId: string) => this.request("POST", `/reviews/jobs/${jobId}/cancel`);
  review = (id: number) => this.request<{ review_id: number; review: Review }>("GET", `/games/${id}/review`);
  explainReview = (id: number, force_offline = false) => this.request<ExplanationResult<ReviewExplanation>>("POST", `/games/${id}/review/explain`, { force_offline }, 240_000);
  stats = () => this.request<Stats>("GET", "/stats");
  importOnline = (site: OnlineSite, username: string, max_games = 10) =>
    this.request<OnlineImportResult>("POST", "/games/import/online", { site, username, max_games }, 60_000);
  samplePgns = () => this.request<{ samples: { name: string; pgn: string }[] }>("GET", "/samples/pgn");
}
