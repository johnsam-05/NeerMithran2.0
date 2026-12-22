// Soil-moisture and tank history for one zone.
// Dataviz rules followed: one y-axis (0-100 %), thin 2px lines, categorical
// hues in fixed order (blue, orange, aqua), legend for 2+ series plus a dashed
// reference for the thresholds, crosshair tooltip, recessive grid.

import { useEffect, useMemo, useState } from "react";
import { CartesianGrid, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api, type Node, type Reading, type Zone } from "../api";
import { clock, dateTime } from "../format";
import { useStore } from "../store";
import { Segmented } from "./ui";

const RANGES = [
  { value: "1", label: "1 h" },
  { value: "6", label: "6 h" },
  { value: "24", label: "24 h" },
  { value: "168", label: "7 d" },
] as const;
type Range = (typeof RANGES)[number]["value"];

const SERIES = ["var(--series-1)", "var(--series-2)", "var(--series-3)"];
const BUCKET_S = { "1": 30, "6": 120, "24": 600, "168": 3600 } as const;

type Metric = "soil_pct" | "tank_pct";

interface Series {
  node: Node;
  color: string;
}

function useHistory(nodeIds: string[], hours: number) {
  const { onReading } = useStore();
  const [data, setData] = useState<Record<string, Reading[]>>({});
  const key = nodeIds.join(",");

  useEffect(() => {
    let cancelled = false;
    Promise.all(nodeIds.map((id) => api.readings(id, hours).then((r) => [id, r] as const))).then((pairs) => {
      if (!cancelled) setData(Object.fromEntries(pairs));
    });
    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key, hours]);

  useEffect(
    () =>
      onReading((reading) => {
        if (!nodeIds.includes(reading.node_id)) return;
        setData((prev) => {
          const cutoff = Date.now() / 1000 - hours * 3600;
          const list = [...(prev[reading.node_id] ?? []), reading].filter((r) => r.ts >= cutoff);
          return { ...prev, [reading.node_id]: list };
        });
      }),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [key, hours, onReading],
  );
  return data;
}

function ChartTooltip({ active, payload, label, series }: {
  active?: boolean;
  payload?: { dataKey: string; value: number }[];
  label?: number;
  series: Series[];
}) {
  if (!active || !payload?.length || label === undefined) return null;
  return (
    <div className="chart-tooltip">
      <div className="muted tiny" style={{ marginBottom: 4 }}>
        {dateTime(label)}
      </div>
      {payload.map((p) => {
        const s = series.find((x) => x.node.id === p.dataKey);
        return (
          <div key={p.dataKey} className="row tabular">
            <i style={{ width: 10, height: 3, background: s?.color, display: "inline-block", borderRadius: 2 }} />
            <span>{s?.node.name}</span>
            <strong style={{ marginLeft: "auto", paddingLeft: 12 }}>{p.value.toFixed(1)}%</strong>
          </div>
        );
      })}
    </div>
  );
}

function MetricChart({ title, metric, series, hours, history, refs }: {
  title: string;
  metric: Metric;
  series: Series[];
  hours: Range;
  history: Record<string, Reading[]>;
  refs?: { y: number; label: string }[];
}) {
  // Merge readings from several nodes onto shared time buckets, averaging
  // every reading that falls in a bucket.
  const rows = useMemo(() => {
    const bucket = BUCKET_S[hours];
    const sums = new Map<number, Record<string, { sum: number; n: number }>>();
    for (const s of series) {
      for (const r of history[s.node.id] ?? []) {
        const value = r[metric];
        if (value === null) continue;
        const t = Math.round(r.ts / bucket) * bucket;
        const cell = sums.get(t) ?? {};
        const acc = cell[s.node.id] ?? { sum: 0, n: 0 };
        acc.sum += value;
        acc.n += 1;
        cell[s.node.id] = acc;
        sums.set(t, cell);
      }
    }
    return [...sums.entries()]
      .sort(([a], [b]) => a - b)
      .map(([ts, cell]) => {
        const row: Record<string, number> = { ts };
        for (const [id, acc] of Object.entries(cell)) row[id] = Math.round((acc.sum / acc.n) * 10) / 10;
        return row;
      });
  }, [series, history, metric, hours]);

  return (
    <div>
      <div className="row" style={{ marginBottom: 8 }}>
        <h3>{title}</h3>
        <span className="spacer" />
        <div className="legend">
          {series.length > 1 &&
            series.map((s) => (
              <span key={s.node.id}>
                <i style={{ background: s.color }} />
                {s.node.name}
              </span>
            ))}
          {refs && refs.length > 0 && (
            <span>
              <i className="dashed" /> {refs.map((r) => r.label).join(" · ")}
            </span>
          )}
        </div>
      </div>
      {rows.length === 0 ? (
        <div className="empty small">No readings in this period yet.</div>
      ) : (
        <ResponsiveContainer width="100%" height={200}>
          <LineChart data={rows} margin={{ top: 6, right: 12, bottom: 0, left: -18 }}>
            <CartesianGrid stroke="var(--grid)" vertical={false} />
            <XAxis
              dataKey="ts"
              type="number"
              domain={["dataMin", "dataMax"]}
              tickFormatter={(t) => (hours === "168" ? new Date(t * 1000).toLocaleDateString([], { weekday: "short" }) : clock(t))}
              stroke="var(--axis)"
              tick={{ fill: "var(--text-2)", fontSize: 11 }}
              tickLine={false}
              minTickGap={40}
            />
            <YAxis
              domain={[0, 100]}
              ticks={[0, 25, 50, 75, 100]}
              tickFormatter={(v) => `${v}%`}
              stroke="var(--axis)"
              tick={{ fill: "var(--text-2)", fontSize: 11 }}
              tickLine={false}
              axisLine={false}
            />
            {refs?.map((r) => (
              <ReferenceLine
                key={r.label}
                y={r.y}
                stroke="var(--text-2)"
                strokeDasharray="4 3"
              />
            ))}
            <Tooltip
              content={<ChartTooltip series={series} />}
              cursor={{ stroke: "var(--axis)", strokeWidth: 1 }}
            />
            {series.map((s) => (
              <Line
                key={s.node.id}
                type="monotone"
                dataKey={s.node.id}
                stroke={s.color}
                strokeWidth={2}
                dot={false}
                activeDot={{ r: 4, stroke: "var(--surface)", strokeWidth: 2 }}
                connectNulls
                isAnimationActive={false}
              />
            ))}
          </LineChart>
        </ResponsiveContainer>
      )}
    </div>
  );
}

export function ZoneHistory({ zone }: { zone: Zone }) {
  const { nodes } = useStore();
  const [range, setRange] = useState<Range>("1");
  const members = zone.nodes.map((id) => nodes[id]).filter(Boolean);
  const soilNodes = members.filter((n) => n.capabilities.includes("SOIL")).slice(0, 3);
  const pumpUnit = zone.pump_unit && !zone.nodes.includes(zone.pump_unit) ? nodes[zone.pump_unit] : undefined;
  const tankNodes = [...members, ...(pumpUnit ? [pumpUnit] : [])].filter((n) => n.capabilities.includes("TANK")).slice(0, 3);
  const ids = [...new Set([...soilNodes, ...tankNodes].map((n) => n.id))];
  const history = useHistory(ids, Number(range));
  const threshold = zone.decision.threshold;

  if (ids.length === 0) return null;

  return (
    <section className="card" aria-label={`${zone.name} history`}>
      <div className="card-head">
        <h2>{zone.name} · history</h2>
        <Segmented label="Time range" value={range} options={[...RANGES]} onChange={setRange} />
      </div>
      <div className="stack">
        {soilNodes.length > 0 && (
          <MetricChart
            title="Soil moisture"
            metric="soil_pct"
            hours={range}
            history={history}
            series={soilNodes.map((node, i) => ({ node, color: SERIES[i] }))}
            refs={threshold && !zone.monitor_only ? [
              { y: threshold.value, label: `start ${threshold.value.toFixed(0)}%` },
              { y: threshold.stop_at, label: `stop ${threshold.stop_at.toFixed(0)}%` },
            ] : []}
          />
        )}
        {tankNodes.length > 0 && (
          <MetricChart
            title="Water tank level"
            metric="tank_pct"
            hours={range}
            history={history}
            series={tankNodes.map((node, i) => ({ node, color: SERIES[i] }))}
          />
        )}
      </div>
    </section>
  );
}
