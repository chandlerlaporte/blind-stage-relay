/** Statistics: totals, grade distribution, recurring mistakes, openings and the accuracy trend. */
import { BarChart3, RefreshCw } from "lucide-react";
import { useCallback, useEffect, useState } from "react";

import { BarList, StatTile, TableToggle, TrendChart } from "../../components/charts";
import { CATEGORY } from "../../components/review";
import { Empty, IconButton, Panel, Spinner } from "../../components/ui";
import { useApp } from "../../hooks/useApp";
import type { MoveCategory, Stats } from "../../services/types";

const ORDER: MoveCategory[] = ["brilliant", "strong", "best", "good", "book", "inaccuracy", "mistake", "blunder"];

export function StatsView({ stats, onRefresh }: { stats: Stats; onRefresh?: () => void }) {
  const [trendTable, setTrendTable] = useState(false);
  const cats = ORDER.filter((c) => stats.category_counts[c]).map((c) => ({ label: `${CATEGORY[c].symbol} ${CATEGORY[c].label}`, value: stats.category_counts[c] }));
  const trend = stats.trend.map((t) => ({ label: t.label, value: t.accuracy, avg: t.moving_avg, date: t.date }));
  return (
    <div className="space-y-2.5" data-testid="stats">
      <div className="flex items-center justify-between">
        <div className="text-[11px] text-ink-3">
          {stats.player_names.length ? `Your games as ${stats.player_names.join(", ")}` : "Both sides of every game (set your player names in Settings to see only your moves)"}
        </div>
        {onRefresh && (
          <IconButton label="Refresh statistics" onClick={onRefresh}>
            <RefreshCw size={13} />
          </IconButton>
        )}
      </div>
      <div className="grid grid-cols-2 gap-2">
        <StatTile label="Games analyzed" value={String(stats.games_analyzed)} sub={`${stats.games_imported} imported`} />
        <StatTile label="Positions analyzed" value={String(stats.positions_analyzed)} sub={`${stats.sessions.sessions} sessions`} />
        <StatTile label="Average accuracy" value={stats.average_accuracy !== null ? `${stats.average_accuracy.toFixed(1)}%` : "-"} sub={stats.trend_direction} />
        <StatTile label="Avg centipawn loss" value={stats.average_acpl !== null ? stats.average_acpl.toFixed(0) : "-"} sub="average eval lost per move" />
      </div>
      <Panel title="Accuracy trend" right={stats.trend.length > 0 ? <TableToggle table={trendTable} onChange={setTrendTable} /> : undefined}>
        {stats.trend.length === 0 ? (
          <div className="text-[12px] text-ink-2">Review some games to see a trend.</div>
        ) : trendTable ? (
          <table className="w-full text-[11.5px]">
            <thead className="text-ink-2">
              <tr>
                <th className="text-left font-medium">Game</th>
                <th className="text-right font-medium">Accuracy</th>
                <th className="text-right font-medium">Moving avg</th>
                <th className="text-right font-medium">ACPL</th>
              </tr>
            </thead>
            <tbody className="tabular">
              {stats.trend.map((t) => (
                <tr key={t.game_id} className="border-t border-line">
                  <td className="truncate py-0.5">{t.label}</td>
                  <td className="text-right">{t.accuracy?.toFixed(1) ?? "-"}</td>
                  <td className="text-right">{t.moving_avg?.toFixed(1) ?? "-"}</td>
                  <td className="text-right">{t.acpl?.toFixed(0) ?? "-"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        ) : (
          <TrendChart points={trend} />
        )}
      </Panel>
      <Panel title="Move grades">
        {cats.length ? <BarList items={cats} label="Number of moves per grade" /> : <div className="text-[12px] text-ink-2">No reviewed moves yet.</div>}
      </Panel>
      <Panel title="Common tactical mistakes">
        {stats.common_mistakes.length ? (
          <BarList items={stats.common_mistakes.map((m) => ({ label: m.label, value: m.count }))} label="Recurring mistakes" />
        ) : (
          <div className="text-[12px] text-ink-2">No recurring tactical mistakes found yet.</div>
        )}
      </Panel>
      <Panel title="Openings">
        {stats.openings.length ? (
          <table className="w-full text-[11.5px]">
            <thead className="text-ink-2">
              <tr>
                <th className="text-left font-medium">Opening</th>
                <th className="text-right font-medium">Games</th>
                <th className="text-right font-medium">Score</th>
                <th className="text-right font-medium">Accuracy</th>
              </tr>
            </thead>
            <tbody className="tabular">
              {stats.openings.map((o) => (
                <tr key={`${o.eco}-${o.opening}`} className="border-t border-line">
                  <td className="max-w-[180px] truncate py-0.5" title={o.opening}>
                    <span className="text-ink-3">{o.eco}</span> {o.opening}
                  </td>
                  <td className="text-right">{o.games}</td>
                  <td className="text-right">{o.score_pct !== null ? `${o.score_pct.toFixed(0)}%` : "-"}</td>
                  <td className="text-right">{o.avg_accuracy?.toFixed(1) ?? "-"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        ) : (
          <div className="text-[12px] text-ink-2">Openings appear here once games are imported.</div>
        )}
        <div className="mt-1 text-[10.5px] text-ink-3">Score is shown when your player names are set.</div>
      </Panel>
    </div>
  );
}

export function StatsTab() {
  const { api, connected } = useApp();
  const [stats, setStats] = useState<Stats | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const load = useCallback(async () => {
    if (!api) return;
    try {
      setStats(await api.stats());
      setErr(null);
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e));
    }
  }, [api]);
  useEffect(() => {
    if (connected) void load();
  }, [connected, load]);
  if (err) return <Empty icon={<BarChart3 size={22} aria-hidden />} title="Statistics unavailable">{err}</Empty>;
  if (!stats)
    return (
      <div className="flex justify-center py-8">
        <Spinner />
      </div>
    );
  return <StatsView stats={stats} onRefresh={() => void load()} />;
}
