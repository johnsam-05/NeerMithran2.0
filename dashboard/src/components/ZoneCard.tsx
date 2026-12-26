import { CloudRain, Droplets, Gauge, Hand, Power, Radio, Sprout, Waves } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import { api, type Node, type Zone } from "../api";
import { ago, pct, signed, SOURCE_LABEL } from "../format";
import { useStore } from "../store";
import { Battery, Notice, Segmented, StatusIcon } from "./ui";

function SoilGauge({ soil, start, stop }: { soil: number | null; start: number; stop: number }) {
  return (
    <div
      className="gauge"
      role="img"
      aria-label={`Soil moisture ${pct(soil)}; irrigation starts below ${pct(start)} and stops at ${pct(stop)}`}
    >
      <div className="band" style={{ left: `${start}%`, width: `${Math.max(0, stop - start)}%` }} />
      <div className="fill" style={{ width: `${soil ?? 0}%` }} />
    </div>
  );
}

/** For a zone without watering: how each of its nodes is doing. */
function SensorStats({ members }: { members: Node[] }) {
  return (
    <div className="zone-stats" style={{ marginTop: 12 }}>
      {members.map((n) => (
        <div className="stat" key={n.id}>
          <div className="label">
            <Radio size={13} /> {n.name}
          </div>
          <div className="value">{n.online ? "Connected" : "No signal"}</div>
          <div className="row tiny muted" style={{ gap: 8 }}>
            {n.latest?.battery_pct != null && <Battery pct={n.latest.battery_pct} />}
            <span>heard {ago(n.last_seen)}</span>
          </div>
        </div>
      ))}
    </div>
  );
}

export function ZoneCard({ zone }: { zone: Zone }) {
  const { nodes } = useStore();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const d = zone.decision;
  const threshold = d.threshold;
  const members = zone.nodes.map((id) => nodes[id]).filter(Boolean);
  const simulated = members.some((n) => n.simulated);
  const pumpNode = d.pump_node ? nodes[d.pump_node] : undefined;

  const run = async (fn: () => Promise<unknown>) => {
    setBusy(true);
    setError(null);
    try {
      await fn();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const manualLeft = zone.manual_until ? Math.max(0, Math.round((zone.manual_until - Date.now() / 1000) / 60)) : 0;

  return (
    <section className="card" aria-label={zone.name}>
      <div className="card-head zone-head">
        <div className="title">
          <Sprout size={18} color="var(--brand)" />
          <h2>{zone.name}</h2>
          <span className="tag brand">{zone.crop_label}</span>
          {simulated && <span className="tag sim">Simulated</span>}
        </div>
        {zone.monitor_only ? (
          <span className="tag">Measuring only</span>
        ) : (
          <Segmented
            label="Control mode"
            value={zone.mode}
            options={[
              { value: "auto", label: "Auto" },
              { value: "manual", label: "Manual" },
            ]}
            onChange={(mode) => run(() => api.updateZone(zone.id, { mode }))}
          />
        )}
      </div>

      {members.length === 0 ? (
        <p className="muted small">No nodes in this zone yet. Register a node on the Nodes page and assign it here.</p>
      ) : (
        <>
          <div className="zone-hero">
            <div>
              <div className="hero-label">
                Soil moisture{d.soil_sources && d.soil_sources > 1 ? ` (average of ${d.soil_sources} sensors)` : ""}
              </div>
              <div className="hero-value tabular">{pct(d.soil_pct ?? null)}</div>
            </div>
            {threshold && !zone.monitor_only && (
              <div style={{ textAlign: "right" }}>
                <div className="hero-label">Today's threshold</div>
                <div className="tabular" style={{ fontSize: "1.5rem", fontWeight: 650 }}>
                  {threshold.value.toFixed(0)}%
                </div>
              </div>
            )}
          </div>

          {threshold && !zone.monitor_only && (
            <>
              <SoilGauge soil={d.soil_pct ?? null} start={threshold.value} stop={threshold.stop_at} />
              <div className="gauge-caption tiny muted">
                <span className="band-key" aria-hidden /> Pump starts below {threshold.value.toFixed(0)}% and stops at{" "}
                {threshold.stop_at.toFixed(0)}%
              </div>
            </>
          )}

          {zone.monitor_only ? (
            <SensorStats members={members} />
          ) : (
          <div className="zone-stats">
            <div className="stat">
              <div className="label">
                <Power size={13} /> Pump
              </div>
              <div className={`value ${zone.pump_on ? "pump-on" : ""}`}>
                {zone.pump_on ? <Gauge size={18} className="spin" /> : null}
                {zone.pump_on ? "Running" : "Off"}
              </div>
              <div className="tiny muted">{pumpNode ? `via ${pumpNode.name}${pumpNode.capabilities.includes("PUMP2") ? `, pump ${d.pump_ch ?? 1}` : ""}` : "no pump node"}</div>
            </div>
            <div className="stat">
              <div className="label">
                <Waves size={13} /> Water tank
              </div>
              <div className="value tabular">{pct(d.tank_pct ?? null)}</div>
              <div className="mini-bar" aria-hidden>
                <div style={{ width: `${d.tank_pct ?? 0}%` }} />
              </div>
            </div>
          </div>
          )}
          {!zone.monitor_only && members.some((n) => n.latest?.battery_pct != null) && (
            <div className="row small" style={{ marginBottom: 10 }}>
              {members.filter((n) => n.latest?.battery_pct != null).map((n) => (
                <span key={n.id} className="row" style={{ gap: 6 }}>
                  <Battery pct={n.latest!.battery_pct!} /> <span className="muted">{n.name}</span>
                </span>
              ))}
            </div>
          )}

          {d.reason && (
            <div className="row small" style={{ flexWrap: "nowrap", alignItems: "flex-start" }}>
              <StatusIcon tone={d.level ?? "info"} />
              <span>{d.reason}</span>
            </div>
          )}
          {pumpNode && pumpNode.capabilities.includes("TANK") && !pumpNode.tank_height_cm && (
            <div style={{ marginTop: 10 }}>
              <Notice tone="warning">
                Tank height is not set, so tank level and dry-run protection are off.{" "}
                <Link to={`/nodes?edit=${encodeURIComponent(pumpNode.id)}`}>Set it on the node page</Link>.
              </Notice>
            </div>
          )}
          {d.error && (
            <div style={{ marginTop: 10 }}>
              <Notice tone="critical">{d.error}</Notice>
            </div>
          )}

          {threshold && !zone.monitor_only && (
            <details className="explain">
              <summary>
                <CloudRain size={15} /> Why {threshold.value.toFixed(0)}% today?
                <span className="spacer" />
                <span className="tag">{SOURCE_LABEL[threshold.source]}</span>
              </summary>
              <table>
                <tbody>
                  <tr>
                    <td>{zone.crop_label} base threshold{zone.base_override !== null ? " (custom)" : ""}</td>
                    <td>{threshold.base.toFixed(0)}%</td>
                  </tr>
                  {threshold.adjustments.map((a) => (
                    <tr key={a.label}>
                      <td>
                        {a.label}: {a.detail}
                      </td>
                      <td>{signed(a.delta)}%</td>
                    </tr>
                  ))}
                  {threshold.adjustments.length === 0 && (
                    <tr>
                      <td colSpan={2} className="muted">
                        {threshold.source === "static"
                          ? "No forecast available, so the base threshold is used unchanged."
                          : "Tomorrow's weather is close to normal: no adjustment."}
                      </td>
                    </tr>
                  )}
                  <tr className="total">
                    <td>Start irrigating below</td>
                    <td>{threshold.value.toFixed(0)}%</td>
                  </tr>
                  <tr className="total">
                    <td>Stop irrigating at</td>
                    <td>{threshold.stop_at.toFixed(0)}%</td>
                  </tr>
                </tbody>
              </table>
            </details>
          )}

          {!zone.monitor_only && <div className="controls row">
            <Hand size={15} className="muted" />
            <span className="small muted">Manual</span>
            {[2, 5, 10].map((m) => (
              <button key={m} className="btn small water" disabled={busy || !pumpNode} onClick={() => run(() => api.pump(zone.id, true, m))}>
                <Droplets size={13} /> {m} min
              </button>
            ))}
            <button className="btn small" disabled={busy || !pumpNode} onClick={() => run(() => api.pump(zone.id, false))}>
              Stop
            </button>
            {zone.mode === "manual" && manualLeft > 0 && <span className="tiny muted">{manualLeft} min left</span>}
          </div>}
        </>
      )}
      {error && (
        <div style={{ marginTop: 10 }}>
          <Notice tone="critical">{error}</Notice>
        </div>
      )}
    </section>
  );
}
