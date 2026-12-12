// Network health (measured) and LoRa capacity planner (calculated).
// Dataviz: one series (delivery % vs number of nodes), one y-axis, no legend
// (the title names it), dashed reference lines, crosshair tooltip.

import { Calculator, Download, MapPin, RadioTower, RotateCcw } from "lucide-react";
import { useEffect, useState } from "react";
import { CartesianGrid, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api, type NetworkHealth, type NetworkPlan, type NodeLinkStats, type RangeOverview, type RangePoints } from "../api";
import { useAuth } from "../auth";
import { ago, dateTime } from "../format";
import { Notice, StatusIcon, type Tone } from "../components/ui";

const SFS = [7, 8, 9, 10, 11];
const BWS = [125, 250, 500];
const INTERVALS = [
  { value: 60, label: "1 min" },
  { value: 300, label: "5 min" },
  { value: 600, label: "10 min" },
  { value: 1800, label: "30 min" },
];

function deliveryTone(value: number | null): Tone {
  if (value === null) return "info";
  if (value >= 98) return "good";
  if (value >= 90) return "warning";
  return "critical";
}

function Delivery({ value, missed }: { value: number | null; missed?: number }) {
  if (value === null) return <span className="muted">—</span>;
  return (
    <span className="row tabular" style={{ gap: 5, flexWrap: "nowrap" }}>
      <StatusIcon tone={deliveryTone(value)} size={14} />
      {value.toFixed(value === 100 ? 0 : 1)}%
      {missed !== undefined && missed > 0 && <span className="tiny muted">({missed} lost)</span>}
    </span>
  );
}

function via(row: NodeLinkStats) {
  if (row.via === "simulator") return "Simulator";
  if (row.via.startsWith("serial:")) return `USB ${row.via.slice(7)}`;
  return row.via || "—";
}

function LinkQuality({ data, onReset }: { data: NetworkHealth | null; onReset: () => void }) {
  const { isAdmin } = useAuth();
  return (
    <section className="card stack">
      <div className="card-head" style={{ marginBottom: 0 }}>
        <div className="title">
          <RadioTower size={18} />
          <h2>Link quality</h2>
        </div>
        <div className="row">
          {data?.since && <span className="small muted">Measured since {dateTime(data.since)}</span>}
          {isAdmin && (
            <button className="btn small" onClick={onReset} title="Start counting again from now">
              <RotateCcw size={13} /> Reset
            </button>
          )}
        </div>
      </div>
      <p className="small muted" style={{ margin: 0 }}>
        Every message a node sends carries a number that counts up by one, so a gap means messages were lost on the way.
        Signal is the strength of the node's radio packets at the receiver (closer to 0 is stronger). Confirm time is
        how long a pump or settings command takes until the node answers. Over the USB cable almost
        everything arrives; over LoRa this table shows how well the radio works in the field.
      </p>
      {!data ? (
        <div className="empty small">Loading…</div>
      ) : data.nodes.length === 0 ? (
        <div className="empty small">Nothing heard yet. Connect a node or turn on the simulator in Settings.</div>
      ) : (
        <div className="table-wrap">
          <table className="table">
            <thead>
              <tr>
                <th>Node</th>
                <th>Link</th>
                <th style={{ textAlign: "right" }}>Messages</th>
                <th>Delivered</th>
                <th>Last hour</th>
                <th style={{ textAlign: "right" }} title="Signal strength of the last packets, as the LoRa receiver measured it">
                  Signal
                </th>
                <th style={{ textAlign: "right" }}>Commands</th>
                <th style={{ textAlign: "right" }}>Confirm time</th>
                <th>Last heard</th>
              </tr>
            </thead>
            <tbody>
              {data.nodes.map((n) => (
                <tr key={n.node_id}>
                  <td>
                    <strong>{n.name}</strong>
                    <div className="row tiny muted" style={{ marginTop: 2 }}>
                      <code>{n.node_id}</code>
                      {n.simulated && <span className="tag sim">Sim</span>}
                      {n.restarts > 0 && <span title="The node's counter started again from 0">restarted {n.restarts}×</span>}
                    </div>
                  </td>
                  <td className="small">{via(n)}</td>
                  <td className="small tabular" style={{ textAlign: "right" }}>
                    {n.received.toLocaleString("en-IN")}
                    {n.avg_frame_bytes !== null && <div className="tiny muted">~{n.avg_frame_bytes.toFixed(0)} bytes each</div>}
                  </td>
                  <td className="small">
                    <Delivery value={n.delivery_pct} missed={n.missed} />
                  </td>
                  <td className="small">
                    <Delivery value={n.hour_delivery_pct} />
                  </td>
                  <td className="small tabular" style={{ textAlign: "right" }}>
                    {n.rssi_avg_dbm === null ? (
                      <span className="muted">—</span>
                    ) : (
                      <>
                        {Math.round(n.rssi_avg_dbm)} dBm
                        <div className="tiny muted">{signalLabel(n.rssi_avg_dbm)}</div>
                      </>
                    )}
                  </td>
                  <td className="small tabular" style={{ textAlign: "right" }}>
                    {n.commands === 0 ? (
                      <span className="muted">none yet</span>
                    ) : (
                      <>
                        {n.confirmed + n.rejected}/{n.commands} answered
                        {(n.failed > 0 || n.retries > 0) && (
                          <div className="tiny muted">
                            {n.failed > 0 && `${n.failed} no answer`}
                            {n.failed > 0 && n.retries > 0 && " · "}
                            {n.retries > 0 && `${n.retries} resent`}
                          </div>
                        )}
                      </>
                    )}
                  </td>
                  <td className="small tabular" style={{ textAlign: "right" }}>
                    {n.confirm_ms_median === null ? (
                      <span className="muted">—</span>
                    ) : (
                      <>
                        {Math.round(n.confirm_ms_median)} ms
                        <div className="tiny muted">slowest {Math.round(n.confirm_ms_max ?? 0)} ms</div>
                      </>
                    )}
                  </td>
                  <td className="small muted">{ago(n.last_heard)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {data && data.frames_bad > 0 && (
        <p className="tiny muted" style={{ margin: 0 }}>
          {data.frames_bad} damaged message(s) were thrown away (checksum did not match).
        </p>
      )}
    </section>
  );
}

// Rough words for a LoRa RSSI at 2.4 kbps; the E220 still decodes near -120 dBm.
function signalLabel(dbm: number): string {
  if (dbm >= -80) return "very strong";
  if (dbm >= -100) return "good";
  if (dbm >= -115) return "fair";
  return "weak, near the edge";
}

function PlanTooltip({ active, payload }: { active?: boolean; payload?: { payload: { nodes: number; delivery_pct: number } }[] }) {
  if (!active || !payload?.length) return null;
  const p = payload[0].payload;
  return (
    <div className="chart-tooltip tabular">
      <strong>{p.nodes} nodes</strong>: {p.delivery_pct.toFixed(1)}% of messages get through
    </div>
  );
}

function NumberField({
  label,
  value,
  min,
  max,
  onChange,
  hint,
}: {
  label: string;
  value: number;
  min: number;
  max: number;
  onChange: (v: number) => void;
  hint?: string;
}) {
  return (
    <label className="field">
      {label}
      <input
        type="number"
        min={min}
        max={max}
        value={value}
        onChange={(e) => {
          const v = Number(e.target.value);
          if (Number.isFinite(v)) onChange(Math.min(max, Math.max(min, Math.round(v))));
        }}
      />
      {hint && <span className="hint">{hint}</span>}
    </label>
  );
}

function CapacityPlanner({ measuredBytes }: { measuredBytes: number | null }) {
  const [sf, setSf] = useState(9);
  const [bw, setBw] = useState(125);
  const [interval, setReportEvery] = useState(300);
  const [payload, setPayload] = useState(60);
  const [nodes, setNodes] = useState(50);
  const [plan, setPlan] = useState<NetworkPlan | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [touchedPayload, setTouchedPayload] = useState(false);

  useEffect(() => {
    if (measuredBytes && !touchedPayload) setPayload(Math.round(measuredBytes));
  }, [measuredBytes, touchedPayload]);

  useEffect(() => {
    let cancelled = false;
    const timer = window.setTimeout(() => {
      api
        .networkPlan({ sf, bw, payload, interval, nodes })
        .then((p) => !cancelled && (setPlan(p), setError(null)))
        .catch((e: Error) => !cancelled && setError(e.message));
    }, 150);
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [sf, bw, payload, interval, nodes]);

  const yMin = plan ? Math.max(0, Math.floor(Math.min(...plan.curve.map((c) => c.delivery_pct)) / 10) * 10) : 0;

  return (
    <section className="card stack">
      <div className="title row">
        <Calculator size={18} />
        <h2>How many nodes can one gateway serve?</h2>
        <span className="tag">Calculated</span>
      </div>
      <p className="small muted" style={{ margin: 0 }}>
        All nodes share one radio channel. Each message keeps the channel busy for a short time; if two nodes talk at
        the same moment, both messages are lost. More nodes, longer messages or more frequent reports mean more
        collisions.
      </p>

      <div className="form-grid">
        <label className="field">
          Spreading factor
          <select value={sf} onChange={(e) => setSf(Number(e.target.value))}>
            {SFS.map((v) => (
              <option key={v} value={v}>
                SF{v}
                {v === 9 ? " (E220 at 2.4 kbps, assumed)" : v === 7 ? " (fastest, shortest range)" : v === 11 ? " (slowest, longest range)" : ""}
              </option>
            ))}
          </select>
        </label>
        <label className="field">
          Bandwidth
          <select value={bw} onChange={(e) => setBw(Number(e.target.value))}>
            {BWS.map((v) => (
              <option key={v} value={v}>
                {v} kHz
              </option>
            ))}
          </select>
        </label>
        <label className="field">
          Each node reports every
          <select value={interval} onChange={(e) => setReportEvery(Number(e.target.value))}>
            {INTERVALS.map((i) => (
              <option key={i.value} value={i.value}>
                {i.label}
              </option>
            ))}
          </select>
        </label>
        <NumberField
          label="Message size (bytes)"
          value={payload}
          min={5}
          max={255}
          onChange={(v) => {
            setTouchedPayload(true);
            setPayload(v);
          }}
          hint={measuredBytes ? `Your nodes send about ${Math.round(measuredBytes)} bytes` : undefined}
        />
        <NumberField label="Nodes on the farm" value={nodes} min={1} max={5000} onChange={setNodes} />
      </div>

      {error && <Notice tone="critical">{error}</Notice>}
      {plan && (
        <>
          <div className="strategy-grid" style={{ marginBottom: 4 }}>
            <div className="stat">
              <div className="label">Time on air per message</div>
              <div className="value tabular">{plan.airtime_ms.toFixed(0)} ms</div>
              <div className="tiny muted">at {(plan.bit_rate_bps / 1000).toFixed(2)} kbps</div>
            </div>
            <div className="stat">
              <div className="label">With {plan.inputs.nodes} nodes</div>
              <div className="value tabular">
                <StatusIcon tone={deliveryTone(plan.delivery_pct)} />
                {plan.delivery_pct.toFixed(1)}% get through
              </div>
              <div className="tiny muted">channel busy {plan.channel_load_pct.toFixed(1)}% of the time</div>
            </div>
            <div className="stat">
              <div className="label">Most nodes for 99% delivery</div>
              <div className="value tabular">{plan.max_nodes["99"].toLocaleString("en-IN")}</div>
              <div className="tiny muted">
                {plan.max_nodes["95"].toLocaleString("en-IN")} nodes for 95%
              </div>
            </div>
          </div>

          <h3>Messages delivered vs number of nodes</h3>
          <ResponsiveContainer width="100%" height={220}>
            <LineChart data={plan.curve} margin={{ top: 8, right: 12, bottom: 0, left: -8 }}>
              <CartesianGrid stroke="var(--grid)" vertical={false} />
              <XAxis
                dataKey="nodes"
                type="number"
                domain={[1, "dataMax"]}
                stroke="var(--axis)"
                tick={{ fill: "var(--text-2)", fontSize: 11 }}
                tickLine={false}
                allowDecimals={false}
              />
              <YAxis
                domain={[yMin, 100]}
                unit="%"
                stroke="var(--axis)"
                tick={{ fill: "var(--text-2)", fontSize: 11 }}
                tickLine={false}
                axisLine={false}
                width={52}
              />
              <Tooltip content={<PlanTooltip />} cursor={{ stroke: "var(--axis)" }} />
              <ReferenceLine y={99} stroke="var(--text-3)" strokeDasharray="4 4" label={{ value: "99%", position: "insideTopRight", fill: "var(--text-2)", fontSize: 11 }} />
              <ReferenceLine x={plan.inputs.nodes} stroke="var(--text-3)" strokeDasharray="4 4" label={{ value: `${plan.inputs.nodes} nodes`, position: "insideTopLeft", fill: "var(--text-2)", fontSize: 11 }} />
              <Line type="monotone" dataKey="delivery_pct" stroke="var(--series-1)" strokeWidth={2} dot={false} isAnimationActive={false} />
            </LineChart>
          </ResponsiveContainer>
          <p className="tiny muted" style={{ margin: "-4px 0 0" }}>Horizontal axis: number of nodes. Vertical axis: messages that get through.</p>

          <details className="explain">
            <summary>How this is calculated</summary>
            <ul className="small" style={{ margin: "8px 0 0", paddingLeft: 18, lineHeight: 1.6 }}>
              <li>Time on air: Semtech's standard LoRa formula (8-symbol preamble, explicit header, CRC, coding rate 4/5).</li>
              <li>
                Collisions: worst case (pure ALOHA). A message is lost if any other node starts sending while it is on air.
                In practice the stronger of two signals often survives, so real delivery is usually better.
              </li>
              <li>
                The E220 modules are set to 2.4 kbps. Ebyte does not publish the exact LoRa setting behind that, so SF9 at
                125 kHz (1.76 kbps) is used as a slightly cautious stand-in. The measured table above is the real check
                once the LoRa link is running.
              </li>
              <li>Pump commands also use the channel, but they are a few per day, so they are left out.</li>
            </ul>
          </details>
        </>
      )}
    </section>
  );
}

// ---- range tests with the phone app -------------------------------------------------
function farthest(points: RangePoints | undefined) {
  const d = points?.packets.map((p) => p.distance_m).filter((v): v is number => v !== null) ?? [];
  return d.length ? Math.max(...d) : null;
}

function weakest(points: RangePoints | undefined) {
  const d = points?.packets.map((p) => p.dbm).filter((v): v is number => v !== null) ?? [];
  return d.length ? Math.min(...d) : null;
}

function RangeTests() {
  const [data, setData] = useState<RangeOverview | null>(null);
  const [details, setDetails] = useState<Record<number, RangePoints>>({});

  useEffect(() => {
    const load = () => api.rangeTests().then(setData).catch(() => undefined);
    load();
    const timer = window.setInterval(load, 10000);
    return () => window.clearInterval(timer);
  }, []);

  useEffect(() => {
    data?.sessions.slice(0, 10).forEach((s) => {
      if (details[s.id] && s.stopped) return;
      api.rangeTest(s.id).then((p) => setDetails((d) => ({ ...d, [s.id]: p }))).catch(() => undefined);
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [data]);

  return (
    <section className="card stack">
      <div className="card-head" style={{ marginBottom: 0 }}>
        <div className="title">
          <MapPin size={18} />
          <h2>Range tests</h2>
        </div>
        {data?.live.active && <span className="small">Running now: {data.live.link}</span>}
      </div>
      <p className="small muted" style={{ margin: 0 }}>
        Walk away from the receiver with the node and the NeerMithran Range phone app (send /rangetest to the bot).
        Every packet heard is matched to where the phone was, so each test shows how far the link really reaches.
      </p>
      {!data ? (
        <div className="empty small">Loading…</div>
      ) : data.sessions.length === 0 ? (
        <div className="empty small">No range tests yet.</div>
      ) : (
        <div className="table-wrap">
          <table className="table">
            <thead>
              <tr>
                <th>Test</th>
                <th>Started</th>
                <th>Node</th>
                <th>Packets</th>
                <th>Farthest heard</th>
                <th>Weakest signal</th>
                <th></th>
              </tr>
            </thead>
            <tbody>
              {data.sessions.map((s) => {
                const far = farthest(details[s.id]);
                const weak = weakest(details[s.id]);
                return (
                  <tr key={s.id}>
                    <td className="tabular">#{s.id}{!s.stopped && " (running)"}</td>
                    <td>{dateTime(s.started)}</td>
                    <td>{s.node_id}</td>
                    <td className="tabular">{s.packets}</td>
                    <td className="tabular">{far === null ? "—" : `${far.toFixed(0)} m`}</td>
                    <td className="tabular">{weak === null ? "—" : `${weak} dBm`}</td>
                    <td>
                      <a className="btn small" href={`/api/range/${s.id}/points.csv`} download>
                        <Download size={13} /> CSV
                      </a>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

export function Network() {
  const [data, setData] = useState<NetworkHealth | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = () =>
    api
      .network()
      .then((d) => (setData(d), setError(null)))
      .catch((e: Error) => setError(e.message));

  useEffect(() => {
    load();
    const timer = window.setInterval(load, 5000);
    return () => window.clearInterval(timer);
  }, []);

  const reset = async () => {
    if (!confirm("Start counting messages again from now?")) return;
    try {
      await api.resetNetwork();
      await load();
    } catch (e) {
      setError((e as Error).message);
    }
  };

  return (
    <div className="stack">
      {error && <Notice tone="critical">{error}</Notice>}
      <LinkQuality data={data} onReset={reset} />
      <RangeTests />
      <CapacityPlanner measuredBytes={data?.avg_frame_bytes ?? null} />
    </div>
  );
}
