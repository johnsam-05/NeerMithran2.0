import { Download, Radio, Trash2, X } from "lucide-react";
import { useEffect, useState, type FormEvent } from "react";
import { api, type Node } from "../api";
import { ago, dateTime, num, pct } from "../format";
import { useStore } from "../store";
import { Battery, Notice, OnlineDot } from "./ui";

// Same limit as SLEEP_FROM_S in the firmware (config.h) and the gateway.
const SLEEP_FROM_S = 60;

function numberOrNull(value: string): number | null {
  return value.trim() === "" ? null : Number(value);
}

export function NodeEditor({ node, onClose }: { node: Node; onClose: () => void }) {
  const { zones } = useStore();
  const [name, setName] = useState(node.name);
  const [zoneId, setZoneId] = useState(node.zone_id ?? Object.keys(zones)[0] ?? "");
  const [interval, setReportInterval] = useState(String(node.report_interval_s ?? 5));
  const [tankHeight, setTankHeight] = useState(node.tank_height_cm?.toString() ?? "");
  const [tankOffset, setTankOffset] = useState(node.tank_offset_cm.toString());
  const [tankMin, setTankMin] = useState(node.tank_min_pct.toString());
  const [message, setMessage] = useState<{ tone: "info" | "critical"; text: string } | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  const has = (cap: string) => node.capabilities.includes(cap);
  const latest = node.latest;

  const act = async (fn: () => Promise<unknown>, success: string) => {
    setBusy(true);
    setMessage(null);
    try {
      await fn();
      setMessage({ tone: "info", text: success });
    } catch (err) {
      setMessage({ tone: "critical", text: (err as Error).message });
    } finally {
      setBusy(false);
    }
  };

  const save = (e: FormEvent) => {
    e.preventDefault();
    const changes: Record<string, unknown> = { name: name.trim(), zone_id: zoneId || null };
    if (!node.registered) changes.registered = true;
    if (Number(interval) !== node.report_interval_s) changes.report_interval_s = Number(interval);
    if (has("TANK")) {
      changes.tank_height_cm = numberOrNull(tankHeight);
      changes.tank_offset_cm = Number(tankOffset || 0);
      changes.tank_min_pct = Number(tankMin || 0);
      if (changes.tank_height_cm === null) delete changes.tank_height_cm;
    }
    const later = node.sleeps && "report_interval_s" in changes
      ? " The node is asleep: it takes the new report time just after its next report."
      : "";
    act(() => api.updateNode(node.id, changes as Partial<Node>), (node.registered ? "Saved." : "Node registered.") + later);
  };

  const remove = () => {
    if (!confirm(`Remove ${node.name} (${node.id}) and all its readings? If it is still powered it will reappear as a new node.`)) return;
    act(() => api.deleteNode(node.id), "Removed.").then(onClose);
  };

  return (
    <div className="overlay" onClick={onClose}>
      <aside className="drawer" role="dialog" aria-modal="true" aria-label={`Node ${node.id}`} onClick={(e) => e.stopPropagation()}>
        <div className="row">
          <div>
            <h1>{node.name}</h1>
            <div className="row small muted" style={{ marginTop: 4 }}>
              <code>{node.id}</code>
              <OnlineDot online={node.online} />
              {node.simulated && <span className="tag sim">Simulated</span>}
              {!node.registered && <span className="tag">Not registered</span>}
            </div>
          </div>
          <span className="spacer" />
          <button className="btn icon" onClick={onClose} aria-label="Close">
            <X size={18} />
          </button>
        </div>

        {!node.registered && (
          <Notice tone="info">
            This node was detected automatically. Give it a name and a zone, then press <strong>Register</strong> so the
            gateway starts using it for irrigation decisions.
          </Notice>
        )}
        {message && <Notice tone={message.tone}>{message.text}</Notice>}

        <form className="card stack" onSubmit={save}>
          <h2>Details</h2>
          <div className="form-grid">
            <label className="field">
              Name
              <input value={name} onChange={(e) => setName(e.target.value)} required maxLength={40} />
            </label>
            <label className="field">
              Zone
              <select value={zoneId} onChange={(e) => setZoneId(e.target.value)}>
                {Object.values(zones).map((z) => (
                  <option key={z.id} value={z.id}>
                    {z.name}
                  </option>
                ))}
              </select>
            </label>
            <label className="field">
              Report every (seconds)
              <input type="number" min={2} max={3600} value={interval} onChange={(e) => setReportInterval(e.target.value)} />
              {has("SLP") && (
                <span className="hint">
                  {Number(interval) >= SLEEP_FROM_S
                    ? "Sleep mode: saves battery between reports"
                    : `Fast mode: always awake. ${SLEEP_FROM_S} or more = sleep mode`}
                </span>
              )}
            </label>
          </div>

          {has("TANK") && (
            <>
              <h3 style={{ marginTop: 6 }}>Water tank</h3>
              <div className="form-grid">
                <label className="field">
                  Tank height (cm)
                  <input type="number" step="0.1" min={1} value={tankHeight} onChange={(e) => setTankHeight(e.target.value)} placeholder="e.g. 30" />
                  <span className="hint">Sensor face to tank bottom</span>
                </label>
                <label className="field">
                  Sensor offset (cm)
                  <input type="number" step="0.1" min={0} value={tankOffset} onChange={(e) => setTankOffset(e.target.value)} />
                  <span className="hint">Sensor face to "full" water line</span>
                </label>
                <label className="field">
                  Minimum level (%)
                  <input type="number" min={0} max={90} value={tankMin} onChange={(e) => setTankMin(e.target.value)} />
                  <span className="hint">Pump is blocked below this</span>
                </label>
              </div>
              <p className="small muted" style={{ margin: 0 }}>
                Now: distance {num(latest?.distance_cm, " cm")} → level {pct(latest?.tank_pct)}
                {node.node_dry_cm ? ` · node cuts the pump beyond ${node.node_dry_cm} cm` : ""}
              </p>
            </>
          )}

          <div className="row">
            <button className="btn primary" type="submit" disabled={busy}>
              {node.registered ? "Save" : "Register"}
            </button>
          </div>
        </form>

        {has("SOIL") && (
          <section className="card stack">
            <h2>Soil sensor calibration</h2>
            <p className="small muted" style={{ margin: 0 }}>
              Hold the probe in dry air and press <strong>Set dry</strong>. Then put it in a glass of water and press{" "}
              <strong>Set wet</strong>. Uses the latest raw reading.
            </p>
            <div className="zone-stats" style={{ gridTemplateColumns: "repeat(3, 1fr)", marginBottom: 0 }}>
              <div className="stat">
                <div className="label">Raw now</div>
                <div className="value tabular">{latest?.soil_raw ?? "—"}</div>
              </div>
              <div className="stat">
                <div className="label">Dry point</div>
                <div className="value tabular">{node.soil_dry_raw}</div>
              </div>
              <div className="stat">
                <div className="label">Wet point</div>
                <div className="value tabular">{node.soil_wet_raw}</div>
              </div>
            </div>
            <div className="row">
              <button className="btn" disabled={busy || latest?.soil_raw == null} onClick={() => act(() => api.calibrate(node.id, "dry"), "Dry point saved.")}>
                Set dry
              </button>
              <button className="btn" disabled={busy || latest?.soil_raw == null} onClick={() => act(() => api.calibrate(node.id, "wet"), "Wet point saved.")}>
                Set wet
              </button>
              <span className="small muted">Soil now: {pct(latest?.soil_pct, 1)}</span>
            </div>
          </section>
        )}

        <section className="card">
          <h2 style={{ marginBottom: 10 }}>Device</h2>
          <table className="table">
            <tbody>
              <tr>
                <td className="muted">Sensors</td>
                <td>{node.capabilities.join(", ") || "—"}</td>
              </tr>
              {has("BAT") && (
                <tr>
                  <td className="muted">Battery</td>
                  <td>
                    {latest?.battery_pct != null ? (
                      <span className="row" style={{ gap: 8 }}>
                        <Battery pct={latest.battery_pct} /> <span className="muted small">{num(latest.battery_v, " V")} · estimate; reads high while charging</span>
                      </span>
                    ) : "no reading"}
                  </td>
                </tr>
              )}
              <tr>
                <td className="muted">Firmware</td>
                <td>{node.firmware ?? "—"}</td>
              </tr>
              <tr>
                <td className="muted">Last heard</td>
                <td>{ago(node.last_seen)}</td>
              </tr>
              <tr>
                <td className="muted">First seen</td>
                <td>{dateTime(node.first_seen)}</td>
              </tr>
            </tbody>
          </table>
          <div className="row" style={{ marginTop: 12 }}>
            <button className="btn" disabled={busy || !node.online} onClick={() => act(() => api.ping(node.id), node.sleeps ? "The node is asleep: it will be asked just after its next report." : "Ping sent — the node will answer with its details.")}>
              <Radio size={14} /> Ping
            </button>
            <a className="btn" href={`/api/nodes/${encodeURIComponent(node.id)}/readings.csv?hours=168`} download>
              <Download size={14} /> Last 7 days (CSV)
            </a>
            <span className="spacer" />
            <button className="btn danger" disabled={busy} onClick={remove}>
              <Trash2 size={14} /> Remove node
            </button>
          </div>
        </section>
      </aside>
    </div>
  );
}
