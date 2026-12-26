// Water savings (replay of past seasons) and the offline forecast model.
// Dataviz: grouped bars in the fixed categorical order (blue, orange, aqua),
// one y-axis (mm), legend for the three series, per-bar tooltip.

import { BrainCircuit, CloudRain, Droplets, RefreshCw, Timer } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api, type InsightsStatus, type Strategy, type WaterReport } from "../api";
import { ago, litres, monthLabel, num, SOURCE_LABEL } from "../format";
import { useStore } from "../store";
import { Notice, Segmented } from "../components/ui";

const STRATEGIES: { key: Strategy; label: string; short: string; color: string; about: string }[] = [
  { key: "timer", label: "Daily timer", short: "Timer", color: "var(--series-1)", about: "Same amount every morning, set to the month's average need" },
  { key: "fixed", label: "Fixed-threshold sensor", short: "Fixed threshold", color: "var(--series-2)", about: "Waters below a fixed soil moisture, ignores the weather" },
  { key: "dynamic", label: "NeerMithran", short: "NeerMithran", color: "var(--series-3)", about: "Soil moisture threshold adjusted every day from the forecast" },
];

const PERIODS = [
  { value: "6", label: "6 months" },
  { value: "12", label: "1 year" },
  { value: "36", label: "3 years" },
] as const;
type Period = (typeof PERIODS)[number]["value"];

function MonthTooltip({ active, payload }: {
  active?: boolean;
  payload?: { payload: WaterReport["monthly"][number] }[];
}) {
  if (!active || !payload?.length) return null;
  const row = payload[0].payload;
  return (
    <div className="chart-tooltip">
      <div className="muted tiny" style={{ marginBottom: 4 }}>
        {monthLabel(row.month)} · rain {row.rain_mm.toFixed(0)} mm
      </div>
      {STRATEGIES.map((s) => (
        <div key={s.key} className="row tabular">
          <i style={{ width: 10, height: 10, background: s.color, display: "inline-block", borderRadius: 2 }} />
          <span>{s.short}</span>
          <strong style={{ marginLeft: "auto", paddingLeft: 12 }}>{row[`${s.key}_mm`].toFixed(0)} mm</strong>
        </div>
      ))}
    </div>
  );
}

function WaterSavings() {
  const { zones } = useStore();
  const realZones = Object.values(zones).filter((z) => !z.id.startsWith("SIM") && !z.monitor_only);
  const zoneList = realZones.length ? realZones : Object.values(zones);
  const [zoneId, setZoneId] = useState(zoneList[0]?.id ?? "Z1");
  const [period, setPeriod] = useState<Period>("12");
  const [acres, setAcres] = useState(1);
  const [report, setReport] = useState<WaterReport | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    setError(null);
    api
      .waterReport(zoneId, Number(period), acres > 0 ? acres : 1)
      .then((r) => !cancelled && setReport(r))
      .catch((e: Error) => !cancelled && (setReport(null), setError(e.message)));
    return () => {
      cancelled = true;
    };
  }, [zoneId, period, acres]);

  const vsTimer = report?.saved_vs_timer;
  const vsFixed = report?.saved_vs_fixed;

  return (
    <section className="card" aria-label="Water savings">
      <div className="card-head">
        <div className="title">
          <Droplets size={18} color="var(--water)" />
          <h2>Water saved</h2>
        </div>
        <div className="row">
          <label className="inline-field">
            Zone
            <select value={zoneId} onChange={(e) => setZoneId(e.target.value)}>
              {zoneList.map((z) => (
                <option key={z.id} value={z.id}>
                  {z.name}
                </option>
              ))}
            </select>
          </label>
          <label className="inline-field">
            Area
            <input
              type="number"
              min={0.1}
              step={0.5}
              value={acres}
              onChange={(e) => setAcres(Number(e.target.value))}
              style={{ width: 64 }}
            />
            acres
          </label>
          <Segmented label="Period" value={period} options={[...PERIODS]} onChange={setPeriod} />
        </div>
      </div>

      {error && <Notice tone="warning">{error}</Notice>}
      {!report && !error && <div className="empty small">Replaying past seasons…</div>}

      {report && vsTimer && vsFixed && (
        <>
          <p className="small muted" style={{ marginTop: -6 }}>
            Past weather at this farm from {report.period.start} to {report.period.end}, replayed hour by hour for
            a {report.zone.crop} crop with three ways of watering.
          </p>

          <div className="savings-hero">
            <div>
              <div className="hero-value tabular">{vsTimer.water_pct.toFixed(0)}%</div>
              <div>
                less water than a daily timer: <strong>{litres(vsTimer.water_litres)}</strong> saved,{" "}
                {vsTimer.pump_hours.toFixed(0)} fewer pump hours
              </div>
            </div>
            <div className="savings-side">
              <div className="tabular" style={{ fontSize: "1.5rem", fontWeight: 650 }}>
                {vsFixed.water_pct.toFixed(1)}%
              </div>
              <div className="small">
                less than a fixed-threshold sensor ({litres(vsFixed.water_litres)}), from holding off before rain
              </div>
            </div>
          </div>

          <div className="strategy-grid">
            {STRATEGIES.map((s) => {
              const r = report.strategies[s.key];
              return (
                <div key={s.key} className={`stat strategy ${s.key === "dynamic" ? "highlight" : ""}`}>
                  <div className="label">
                    <i className="swatch" style={{ background: s.color }} /> {s.label}
                  </div>
                  <div className="value tabular">{litres(r.water_litres)}</div>
                  <div className="tiny muted">{s.about}</div>
                  <dl className="mini-dl tabular">
                    <dt>Pump</dt>
                    <dd>{r.pump_hours.toFixed(0)} h</dd>
                    <dt>Crop too dry</dt>
                    <dd>{r.stress_hours} h</dd>
                    <dt>Lost to drainage</dt>
                    <dd>{r.drained_mm.toFixed(0)} mm</dd>
                  </dl>
                </div>
              );
            })}
          </div>

          <div className="row" style={{ marginBottom: 8 }}>
            <h3>Water used per month</h3>
            <span className="spacer" />
            <div className="legend">
              {STRATEGIES.map((s) => (
                <span key={s.key}>
                  <i style={{ background: s.color, height: 10 }} />
                  {s.short}
                </span>
              ))}
            </div>
          </div>
          <ResponsiveContainer width="100%" height={240}>
            <BarChart data={report.monthly} margin={{ top: 6, right: 8, bottom: 0, left: -12 }} barGap={2} barCategoryGap="22%">
              <CartesianGrid stroke="var(--grid)" vertical={false} />
              <XAxis
                dataKey="month"
                tickFormatter={monthLabel}
                stroke="var(--axis)"
                tick={{ fill: "var(--text-2)", fontSize: 11 }}
                tickLine={false}
                minTickGap={8}
              />
              <YAxis
                tickFormatter={(v) => `${v}`}
                unit=" mm"
                stroke="var(--axis)"
                tick={{ fill: "var(--text-2)", fontSize: 11 }}
                tickLine={false}
                axisLine={false}
                width={64}
              />
              <Tooltip content={<MonthTooltip />} cursor={{ fill: "var(--surface-2)" }} />
              {STRATEGIES.map((s) => (
                <Bar key={s.key} dataKey={`${s.key}_mm`} name={s.short} fill={s.color} radius={[4, 4, 0, 0]} isAnimationActive={false} />
              ))}
            </BarChart>
          </ResponsiveContainer>

          <details className="explain">
            <summary>How this is calculated</summary>
            <ul className="small" style={{ margin: "8px 0 0", paddingLeft: 18, lineHeight: 1.6 }}>
              <li>
                Real daily weather for this farm (Open-Meteo archive), replayed hour by hour: the crop draws water out
                of the soil, rain refills it, extra water drains away.
              </li>
              <li>
                Soil holds about {(report.model.mm_per_pct * 100).toFixed(0)} mm of usable water; the pump adds{" "}
                {report.model.pump_mm_per_hour} mm per hour; below {report.model.stress_below_pct}% the crop is
                counted as too dry.
              </li>
              <li>
                Both sensor strategies start at the crop's base of {report.base}% and stop 8% higher. NeerMithran moves
                the threshold every day with the forecast.
              </li>
              <li>
                The past weather stands in for the forecast, with rain at an 80% chance. Real forecasts miss more
                often, so treat the extra saving over a fixed sensor as a best case.
              </li>
            </ul>
          </details>
        </>
      )}
    </section>
  );
}

function ForecastModelCard({ status, onUpdate, busy }: {
  status: InsightsStatus | null;
  onUpdate: () => void;
  busy: boolean;
}) {
  const { weather } = useStore();
  const model = status?.model;
  const m = model?.metrics;
  const better = m ? Math.round((100 * (m.et0_mae_seasonal - m.et0_mae)) / m.et0_mae_seasonal) : 0;
  const prediction = weather?.prediction;

  return (
    <section className="card" aria-label="Offline forecast model">
      <div className="card-head nowrap">
        <div className="title">
          <BrainCircuit size={18} color="var(--brand)" />
          <h2>Offline forecast model</h2>
        </div>
        <button className="btn small" onClick={onUpdate} disabled={busy || status?.training || status?.downloading}>
          <RefreshCw size={14} className={busy ? "spin" : ""} /> Update &amp; retrain
        </button>
      </div>

      <p className="small muted" style={{ marginTop: -6 }}>
        When there is no internet and the saved forecast runs out, the gateway predicts tomorrow's evaporation and
        chance of rain itself, from the field's temperature and humidity sensors and the season.
      </p>

      {status?.last_error && !model && <Notice tone="warning">{status.last_error}</Notice>}
      {!model && !status?.last_error && (
        <div className="empty small">
          {status?.training || status?.downloading ? "Downloading weather history and training…" : "Not trained yet. It trains automatically the first time the gateway is online."}
        </div>
      )}

      {model && m && (
        <>
          <table className="compare-table tabular">
            <thead>
              <tr>
                <th />
                <th>This model</th>
                <th>Seasonal average</th>
              </tr>
            </thead>
            <tbody>
              <tr>
                <td>Evaporation (ET₀) error</td>
                <td>
                  <strong>{m.et0_mae} mm</strong>
                </td>
                <td>{m.et0_mae_seasonal} mm</td>
              </tr>
              <tr>
                <td>Rain / no rain correct</td>
                <td>
                  <strong>{m.rain_accuracy.toFixed(0)}%</strong>
                </td>
                <td>{m.rain_accuracy_seasonal.toFixed(0)}%</td>
              </tr>
            </tbody>
          </table>
          <p className="tiny muted">
            Tested on the last {m.test_days} days, which the model did not see while training: {better}% smaller
            evaporation error than seasonal averages. Trained on {model.samples.toLocaleString("en-IN")} days (
            {model.history_start} to {model.history_end}), {ago(model.trained_at)}.
          </p>
        </>
      )}

      <div className="row small" style={{ marginTop: 10 }}>
        <CloudRain size={15} color="var(--text-2)" />
        <span>
          Weather in use now: <strong>{weather ? SOURCE_LABEL[weather.source] : "—"}</strong>
        </span>
      </div>
      {prediction && (
        <div className="row small" style={{ marginTop: 6 }}>
          <Timer size={15} color="var(--text-2)" />
          <span>
            Prediction for tomorrow ({prediction.method}): ET₀ {num(prediction.et0, " mm")}, rain chance{" "}
            {num(prediction.rain_prob, "%", 0)}
          </span>
        </div>
      )}
    </section>
  );
}

export function Insights() {
  const [status, setStatus] = useState<InsightsStatus | null>(null);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<string | null>(null);

  useEffect(() => {
    api.insightsStatus().then(setStatus).catch(() => setStatus(null));
  }, []);

  const update = async () => {
    setBusy(true);
    setMessage(null);
    try {
      setStatus(await api.updateInsights());
    } catch (e) {
      setMessage((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const history = status?.history;
  const historyNote = useMemo(
    () => (history && history.days ? `${history.days.toLocaleString("en-IN")} days of weather history stored (${history.first} to ${history.last})` : null),
    [history],
  );

  return (
    <div className="grid grid-main">
      <WaterSavings />
      <div className="stack">
        <ForecastModelCard status={status} onUpdate={update} busy={busy} />
        {message && <Notice tone="warning">{message}</Notice>}
        {historyNote && <p className="tiny muted">{historyNote}. Kept on the gateway, so all of this works offline.</p>}
      </div>
    </div>
  );
}
