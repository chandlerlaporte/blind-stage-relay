/** Types for backend payloads (see backend/chessvision/api). */

export interface SafetyDecision {
  allowed: boolean;
  reason_code: string;
  message: string;
  source: string;
  context: ContextVerdict | Record<string, unknown> | null;
  lockout_remaining_s: number;
}

export interface ContextVerdict {
  kind: "analysis" | "offline" | "active_game" | "unknown";
  reason_code: string;
  message: string;
  site: string | null;
  title: string | null;
  matched: string | null;
  allowed: boolean;
}

export interface Candidate {
  rank: number;
  uci: string;
  san: string;
  score_cp: number | null;
  mate: number | null;
  eval_text: string;
  white_cp: number | null;
  white_mate: number | null;
  white_eval_text: string;
  win_probability: number;
  pv_uci: string[];
  pv_san: string[];
  depth: number;
  seldepth?: number;
}

export interface EngineResult {
  fen: string;
  side_to_move: "white" | "black";
  engine: string;
  preset: string;
  depth: number;
  seldepth?: number;
  nodes?: number;
  nps?: number;
  time_ms: number;
  candidates: Candidate[];
  best_move: Candidate | null;
  evaluation: { white_cp: number | null; white_mate: number | null; text: string; pov_text: string; white_win_probability: number };
}

export interface Motif { type: string; san: string; [k: string]: unknown }

export interface CandidateLine {
  san: string;
  plies: { ply: number; side: string; san: string; motifs: Motif[] }[];
  material_swing_for_side_to_move: number;
  final_fen: string;
}

export interface Threat {
  by: "white" | "black";
  move_san: string;
  move_uci: string;
  line_san: string[];
  eval_if_ignored: string;
  swing_cp: number;
  significant: boolean;
  mate_threat: boolean;
  motifs: Motif[];
  explanation: string;
}

export interface SideScores<T> { white: T; black: T }

export interface Breakdown {
  material: { counts: SideScores<Record<string, number>>; points: SideScores<number>; balance: number; bishop_pair: SideScores<boolean>; phase: string; notes: string[] };
  king_safety: SideScores<{ score: number; king_square: string; pawn_shield: number; open_files: string[]; semi_open_files: string[]; zone_attackers: number; castled: boolean; can_castle: boolean; in_check: boolean; notes: string[] }>;
  piece_activity: SideScores<{ mobility: number; undeveloped_minor_pieces: number; rooks_on_open_or_half_open_files: string[]; rooks_on_seventh: string[]; knight_outposts: string[]; score: number }> & { notes: string[] };
  pawn_structure: SideScores<{ pawns: number; doubled_files: string[]; isolated: string[]; backward: string[]; passed: string[]; islands: number; score: number }> & { notes: string[] };
  center_control: SideScores<{ core_attacks: number; extended_attacks: number; occupied_center: string[]; pawn_center: string[]; score: number }> & { notes: string[] };
  space: SideScores<number>;
  phase: string;
}

export interface Opening {
  eco: string;
  name: string;
  family: string;
  variation: string | null;
  line: string;
  in_book: boolean;
  left_book_at_ply: number | null;
  continuations: { san: string; uci: string; named_lines: number; leads_to: string; eco: string }[];
  strategic_ideas: string[];
  tactical_themes: string[];
  notes_source: string | null;
  source: string;
}

export interface Analysis {
  status: "ok";
  fen: string;
  epd: string;
  source: string;
  safety: SafetyDecision;
  engine: EngineResult;
  cached: boolean;
  config: { preset: string; depth: number; time_ms: number; multipv: number };
  game_state: { is_check: boolean; is_checkmate: boolean; is_stalemate: boolean; is_game_over: boolean; result: string | null; termination: string | null; legal_move_count: number };
  breakdown: Breakdown;
  tactics: {
    hanging: SideScores<{ square: string; piece: string; reason: string }[]>;
    pins: { attacker: string; front: string; behind: string; kind: string }[];
    skewers: { attacker: string; front: string; behind: string; kind: string }[];
    checks_available: string[];
    captures_available: string[];
    in_check: boolean;
    candidate_lines: CandidateLine[];
    threat: Threat | null;
  };
  opening: Opening | null;
  analysis_hash: string;
}

export interface PositionExplanation {
  summary: string;
  best_move: { san: string; why_best: string };
  strategic_purpose: string;
  tactical_ideas: { motif: string; description: string }[];
  opponent_response: { san: string | null; explanation: string };
  alternatives: { san: string; assessment: string; compared_to_best: string }[];
  candidate_details: { san: string; strategic_purpose: string; tactical_consequences: string; advantages: string[]; disadvantages: string[] }[];
  long_term_plan: string;
  weaknesses: { side: "white" | "black"; description: string }[];
  confidence: "high" | "medium" | "low";
  uncertainty_notes: string[];
}

export interface ExplanationResult<T = PositionExplanation> {
  status: "ok" | "unverified" | "fallback";
  generator: "claude" | "offline";
  cached?: boolean;
  model?: string | null;
  fallback_reason?: string;
  fallback_message?: string | null;
  explanation: T;
  validation: { valid: boolean; errors: string[]; warnings: string[]; unverified_moves?: string[] };
}

export interface ReviewExplanation {
  overview: string;
  strongest_moments: { ply: number; san: string; explanation: string }[];
  key_mistakes: { ply: number; san: string; better: string | null; explanation: string }[];
  missed_opportunities: { ply: number; missed: string; explanation: string }[];
  opening_observations: string;
  middlegame_observations: string;
  endgame_observations: string;
  learning_topics: string[];
  uncertainty_notes: string[];
}

export interface SquareInfo { piece: string | null; confidence: number }

export interface Recognition {
  status: "ok" | "invalid" | "no_board";
  message?: string;
  fen: string;
  board_fen: string;
  side_to_move: "white" | "black";
  turn_source: string;
  orientation: "white" | "black";
  orientation_confidence: number;
  orientation_source: string;
  confidence: number;
  board_confidence: number;
  piece_confidence: number;
  location: { x: number; y: number; size: number; confidence: number };
  low_confidence_squares: string[];
  squares: Record<string, SquareInfo>;
  repairs: string[];
  warnings: string[];
  validation: { valid: boolean; fen: string | null; errors: { code: string; message: string }[]; warnings: { code: string; message: string }[] };
  castling_assumed: string;
  templates: string;
  timing_ms: number;
  needs_confirmation?: boolean;
  last_move?: { uci: string; san: string };
}

export interface CaptureResult {
  recognition: Recognition;
  context?: ContextVerdict;
  decision?: SafetyDecision | null;
  source: "screen" | "image";
}

export interface Region { left: number; top: number; width: number; height: number }

export interface WatchState {
  running: boolean;
  region: Region | null;
  frames: number;
  recognitions: number;
  last_status: string | null;
  last_fen: string | null;
  last_confidence: number | null;
  last_context: ContextVerdict | null;
  last_decision: SafetyDecision | null;
  last_error: string | null;
  moves_seen: number;
}

export interface Preset { depth: number; time_ms: number }

export interface Settings {
  preset: "quick" | "balanced" | "deep";
  presets: Record<"quick" | "balanced" | "deep", Preset>;
  multipv: number;
  engine_threads: number;
  engine_hash_mb: number;
  stockfish_path: string | null;
  detect_threats: boolean;
  review_depth: number;
  review_time_ms: number;
  claude_enabled: boolean;
  claude_model: string;
  claude_effort: "low" | "medium" | "high" | "xhigh" | "max";
  claude_auto_explain: boolean;
  capture_interval_ms: number;
  capture_stable_frames: number;
  auto_analyze: boolean;
  analysis_debounce_ms: number;
  orientation_mode: "auto" | "white" | "black";
  active_vision_profile_id: number | null;
  confidence_threshold: number;
  safety_extra_blocked_keywords: string[];
  player_names: string[];
  chesscom_username: string;
  lichess_username: string;
  auto_import_minutes: number;
  auto_review_new_games: boolean;
  setup_complete: boolean;
}

export interface Status {
  app: string;
  version: string;
  engine: { running: boolean; name: string | null; path: string | null; error: string | null; restarts: number };
  ai: { available: boolean; reason: string | null; message?: string; model?: string };
  safety: SafetyStatus;
  watch: WatchState;
  vision: { generic_templates: number; active_profile_id: number | null };
  database: { path: string; games: number; positions: number; engine_evaluations: number; explanations: number; openings: number; last_backup_age_h: number | null };
  setup_complete: boolean;
}

export interface SafetyStatus {
  locked: boolean;
  lockout_remaining_s: number;
  last_live_game: (ContextVerdict & { origin: string }) | null;
  guardian: { available: boolean; running: boolean; last_scan: number | null; windows_scanned: number; live_game_windows: number } | null;
  policy: string;
}

export interface GameRow {
  id: number;
  white: string | null;
  black: string | null;
  result: string | null;
  event: string | null;
  date: string | null;
  eco: string | null;
  opening_name: string | null;
  ply_count: number;
  imported_at: string;
  reviews: number;
}

export type MoveCategory = "brilliant" | "strong" | "best" | "excellent" | "good" | "book" | "inaccuracy" | "mistake" | "blunder";

export interface MoveComment {
  headline: string;
  details: string[];
  kind: "positive" | "negative" | "book";
}

export interface ReviewMove {
  ply: number;
  move_number: number;
  san: string;
  uci: string;
  color: "white" | "black";
  fen_before: string;
  fen_after: string;
  category: MoveCategory;
  missed_tactic: boolean;
  motif: string | null;
  win_loss: number;
  accuracy: number;
  cpl: number;
  best_san: string | null;
  best_uci: string | null;
  best_line_san: string[];
  best_eval_text: string | null;
  eval_before_text: string;
  eval_after_text: string;
  white_cp_after: number;
  white_win_after: number;
  phase: string;
  /** Coach comment built from engine lines and board facts (reviews from v2 on). */
  comment?: MoveComment;
  reply_san?: string | null;
  reply_uci?: string | null;
  stakes?: number;
}

export interface ReviewSide { accuracy: number | null; mean_move_accuracy?: number | null; acpl: number | null; avg_win_loss: number | null; counts: Record<string, number> }

export interface Review {
  version?: number;
  game_id: number;
  config: { depth: number; time_ms: number; multipv: number };
  engine: string;
  summary: SideScores<ReviewSide>;
  moves: ReviewMove[];
  graph: { ply: number; white_cp: number; white_win: number }[];
  critical_moments: { ply: number; san: string; color: string; swing: number; category: string }[];
  phases: Record<string, { plies: [number, number]; white_avg_loss: number; black_avg_loss: number }>;
  opening: { eco: string; name: string; family: string; variation: string | null; left_book_at_ply: number | null } | null;
  book_until_ply: number;
  result: string | null;
  start_fen: string;
  final_eval_text: string;
}

export interface GameDetail {
  game: GameRow & { pgn: string; site: string | null; white_elo: number | null; black_elo: number | null };
  start_fen: string;
  moves: { ply: number; san: string; uci: string; color: "white" | "black"; fen_before: string; fen_after: string }[];
  review: Review | null;
  review_id: number | null;
}

export interface ReviewJob { id: string; game_id: number; status: "queued" | "running" | "complete" | "failed" | "blocked" | "cancelled"; done: number; total: number; message: string; review_id: number | null }

export interface Stats {
  perspective: string;
  player_names: string[];
  games_imported: number;
  games_analyzed: number;
  positions_analyzed: number;
  engine_evaluations_cached: number;
  claude_explanations_cached: number;
  average_accuracy: number | null;
  average_acpl: number | null;
  category_counts: Record<string, number>;
  common_mistakes: { motif: string; label: string; count: number }[];
  openings: { opening: string; eco: string | null; games: number; score_pct: number | null; avg_accuracy: number | null }[];
  trend: { game_id: number; date: string | null; accuracy: number | null; acpl: number | null; label: string; moving_avg: number | null }[];
  trend_slope: number | null;
  trend_direction: string;
  sessions: { sessions: number; positions: number };
}

export interface ValidateResult {
  valid: boolean;
  fen: string | null;
  errors: { code: string; message: string }[];
  warnings: { code: string; message: string }[];
  repaired: boolean;
  legal_moves?: { uci: string; san: string }[];
  game_state?: Analysis["game_state"];
  opening?: Opening | null;
}

export interface VisionProfile { id: number; name: string; created_at: string; meta: Record<string, unknown> }

export interface BackendInfo { state: "starting" | "ready" | "restarting" | "failed" | "stopped"; baseUrl: string | null; token: string; message?: string; restarts: number }

export interface OverlayPrefs {
  opacity: number;
  alwaysOnTop: boolean;
  compact: boolean;
  contentProtection: boolean;
  toggleShortcut: string;
  lastRegion: (Region & { displayId?: number }) | null;
}

export interface CredentialStatus { hasKey: boolean; source: "secure_storage" | "environment" | null; encryptionAvailable: boolean }

export type OnlineSite = "chesscom" | "lichess";

export interface OnlineImportResult {
  site: OnlineSite;
  username: string;
  fetched: number;
  imported: number;
  duplicates: number;
  newest_id: number | null;
  games: { id: number; duplicate: boolean; white: string | null; black: string | null; result: string; date: string | null; plies: number }[];
}
