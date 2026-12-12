/** Position Breakdown: material, king safety, activity, pawns, center, tactics and the opening (from the database). */
import { BookOpen, Crown, Grid3x3, Shield, Swords, Zap } from "lucide-react";
import { ReactNode } from "react";

import { Badge, Empty, Panel } from "../../components/ui";
import { useApp } from "../../hooks/useApp";
import type { Analysis } from "../../services/types";

function Row({ label, white, black }: { label: string; white: ReactNode; black: ReactNode }) {
  return (
    <tr className="border-t border-line first:border-t-0">
      <td className="py-1 pr-2 text-ink-2">{label}</td>
      <td className="tabular py-1 text-right text-ink">{white}</td>
      <td className="tabular py-1 pl-3 text-right text-ink">{black}</td>
    </tr>
  );
}

function Table({ children }: { children: ReactNode }) {
  return (
    <table className="w-full text-[12px]">
      <thead>
        <tr className="text-[10.5px] uppercase tracking-wider text-ink-3">
          <th className="pb-1 text-left font-medium" />
          <th className="pb-1 text-right font-medium">White</th>
          <th className="pb-1 pl-3 text-right font-medium">Black</th>
        </tr>
      </thead>
      <tbody>{children}</tbody>
    </table>
  );
}

const list = (xs: string[]) => (xs.length ? xs.join(", ") : "-");

function Notes({ notes }: { notes: string[] }) {
  if (!notes.length) return null;
  return (
    <ul className="mt-1.5 space-y-0.5 text-[11.5px] leading-snug text-ink-2">
      {notes.map((n, i) => (
        <li key={i}>• {n}</li>
      ))}
    </ul>
  );
}

export function BreakdownView({ analysis }: { analysis: Analysis }) {
  const b = analysis.breakdown;
  const t = analysis.tactics;
  const o = analysis.opening;
  const ks = b.king_safety;
  const hanging = [...t.hanging.white.map((h) => ({ ...h, side: "White" })), ...t.hanging.black.map((h) => ({ ...h, side: "Black" }))];
  return (
    <div className="space-y-2.5" data-testid="breakdown">
      <Panel title={<span className="flex items-center gap-1.5"><Crown size={13} aria-hidden /> Material</span>} right={<Badge>{b.phase}</Badge>}>
        <Table>
          <Row label="Points" white={b.material.points.white} black={b.material.points.black} />
          <Row label="Bishop pair" white={b.material.bishop_pair.white ? "yes" : "no"} black={b.material.bishop_pair.black ? "yes" : "no"} />
          <Row label="Space" white={b.space.white} black={b.space.black} />
        </Table>
        <Notes notes={b.material.notes} />
      </Panel>
      <Panel title={<span className="flex items-center gap-1.5"><Shield size={13} aria-hidden /> King safety</span>}>
        <Table>
          <Row label="King" white={ks.white.king_square} black={ks.black.king_square} />
          <Row label="Castled" white={ks.white.castled ? "yes" : ks.white.can_castle ? "not yet" : "no"} black={ks.black.castled ? "yes" : ks.black.can_castle ? "not yet" : "no"} />
          <Row label="Pawn shield" white={ks.white.pawn_shield} black={ks.black.pawn_shield} />
          <Row label="Open files near king" white={list([...ks.white.open_files, ...ks.white.semi_open_files])} black={list([...ks.black.open_files, ...ks.black.semi_open_files])} />
          <Row label="Attackers in king zone" white={ks.white.zone_attackers} black={ks.black.zone_attackers} />
        </Table>
        <Notes notes={[...ks.white.notes, ...ks.black.notes]} />
      </Panel>
      <Panel title={<span className="flex items-center gap-1.5"><Zap size={13} aria-hidden /> Piece activity</span>}>
        <Table>
          <Row label="Mobility (legal moves)" white={b.piece_activity.white.mobility} black={b.piece_activity.black.mobility} />
          <Row label="Undeveloped minors" white={b.piece_activity.white.undeveloped_minor_pieces} black={b.piece_activity.black.undeveloped_minor_pieces} />
          <Row label="Rooks on open files" white={list(b.piece_activity.white.rooks_on_open_or_half_open_files)} black={list(b.piece_activity.black.rooks_on_open_or_half_open_files)} />
          <Row label="Knight outposts" white={list(b.piece_activity.white.knight_outposts)} black={list(b.piece_activity.black.knight_outposts)} />
        </Table>
        <Notes notes={b.piece_activity.notes} />
      </Panel>
      <Panel title={<span className="flex items-center gap-1.5"><Grid3x3 size={13} aria-hidden /> Pawn structure and center</span>}>
        <Table>
          <Row label="Pawns / islands" white={`${b.pawn_structure.white.pawns} / ${b.pawn_structure.white.islands}`} black={`${b.pawn_structure.black.pawns} / ${b.pawn_structure.black.islands}`} />
          <Row label="Passed" white={list(b.pawn_structure.white.passed)} black={list(b.pawn_structure.black.passed)} />
          <Row label="Isolated" white={list(b.pawn_structure.white.isolated)} black={list(b.pawn_structure.black.isolated)} />
          <Row label="Doubled files" white={list(b.pawn_structure.white.doubled_files)} black={list(b.pawn_structure.black.doubled_files)} />
          <Row label="Backward" white={list(b.pawn_structure.white.backward)} black={list(b.pawn_structure.black.backward)} />
          <Row label="Center attacks (d4 e4 d5 e5)" white={b.center_control.white.core_attacks} black={b.center_control.black.core_attacks} />
          <Row label="Center pawns" white={list(b.center_control.white.pawn_center)} black={list(b.center_control.black.pawn_center)} />
        </Table>
        <Notes notes={[...b.pawn_structure.notes, ...b.center_control.notes]} />
      </Panel>
      <Panel title={<span className="flex items-center gap-1.5"><Swords size={13} aria-hidden /> Tactical features</span>}>
        <div className="space-y-1 text-[12px]">
          <div>
            <span className="text-ink-2">Hanging pieces: </span>
            {hanging.length ? hanging.map((h) => `${h.side} ${h.piece} on ${h.square} (${h.reason})`).join("; ") : "none"}
          </div>
          <div>
            <span className="text-ink-2">Pins: </span>
            {t.pins.length ? t.pins.map((p) => `${p.attacker} pins ${p.front} to ${p.behind}`).join("; ") : "none"}
          </div>
          {t.skewers.length > 0 && (
            <div>
              <span className="text-ink-2">Skewers: </span>
              {t.skewers.map((p) => `${p.attacker} skewers ${p.front} and ${p.behind}`).join("; ")}
            </div>
          )}
          <div>
            <span className="text-ink-2">Checks available: </span>
            {t.checks_available.length ? t.checks_available.join(", ") : "none"}
          </div>
          {t.threat && (
            <div>
              <span className="text-ink-2">Opponent's idea: </span>
              {t.threat.explanation}
            </div>
          )}
        </div>
      </Panel>
      <Panel title={<span className="flex items-center gap-1.5"><BookOpen size={13} aria-hidden /> Opening</span>}>
        {o ? (
          <div className="space-y-1.5 text-[12px]">
            <div>
              <span className="font-semibold">{o.eco}</span> {o.name}
              {!o.in_book && o.left_book_at_ply !== null && <span className="text-ink-3"> · left the book at ply {o.left_book_at_ply}</span>}
            </div>
            <div className="text-[11px] text-ink-3">{o.line}</div>
            {o.continuations.length > 0 && (
              <div>
                <span className="text-ink-2">Book continuations: </span>
                {o.continuations.slice(0, 5).map((c) => c.san).join(", ")}
              </div>
            )}
            {o.strategic_ideas.length > 0 && <Notes notes={o.strategic_ideas} />}
            {o.tactical_themes.length > 0 && (
              <div className="flex flex-wrap gap-1">
                {o.tactical_themes.map((th) => (
                  <Badge key={th} tone="gold">
                    {th}
                  </Badge>
                ))}
              </div>
            )}
            <div className="text-[10.5px] text-ink-3">Source: {o.source}{o.notes_source ? `; notes: ${o.notes_source}` : ""}</div>
          </div>
        ) : (
          <div className="text-[12px] text-ink-2">This position is not in the opening database, so no opening name is shown.</div>
        )}
      </Panel>
    </div>
  );
}

export function BreakdownTab() {
  const { analysis, locked, blocked } = useApp();
  if (!analysis || locked || blocked)
    return <Empty title="No analysis to break down">Analyze a position on the Live tab first.</Empty>;
  return <BreakdownView analysis={analysis} />;
}
