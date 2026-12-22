import { ChevronRight, Cpu } from "lucide-react";
import { useSearchParams } from "react-router-dom";
import { NodeEditor } from "../components/NodeEditor";
import { Battery, OnlineDot } from "../components/ui";
import { ago, num, pct } from "../format";
import { useStore } from "../store";
import type { Node } from "../api";

function readingSummary(n: Node) {
  const r = n.latest;
  if (!r) return <span className="muted">no data yet</span>;
  const parts: string[] = [];
  if (r.soil_pct !== null) parts.push(`soil ${pct(r.soil_pct)}`);
  if (r.temperature !== null) parts.push(`${num(r.temperature, " °C")}`);
  if (r.humidity !== null) parts.push(`RH ${pct(r.humidity)}`);
  if (r.tank_pct !== null) parts.push(`tank ${pct(r.tank_pct)}`);
  else if (r.distance_cm !== null) parts.push(`distance ${num(r.distance_cm, " cm")}`);
  if (r.pump2 !== null) parts.push(`pump 1 ${r.pump ? "ON" : "off"}`, `pump 2 ${r.pump2 ? "ON" : "off"}`);
  else if (r.pump !== null) parts.push(`pump ${r.pump ? "ON" : "off"}`);
  return <span className="tabular">{parts.join(" · ")}</span>;
}

export function Nodes() {
  const { nodes } = useStore();
  const [params, setParams] = useSearchParams();
  const editing = params.get("edit");
  const list = Object.values(nodes).sort(
    (a, b) => Number(a.registered) - Number(b.registered) || Number(a.simulated) - Number(b.simulated) || a.id.localeCompare(b.id),
  );
  const current = editing ? nodes[editing] : undefined;

  return (
    <div className="stack">
      <section className="card">
        <div className="card-head">
          <div className="title">
            <Cpu size={18} />
            <h2>Field nodes</h2>
          </div>
          <span className="small muted">
            Nodes appear here automatically when the gateway hears them. Click one to register or configure it.
          </span>
        </div>
        {list.length === 0 ? (
          <div className="empty">
            No nodes yet. Power on a node and connect its link (USB or LoRa receiver) in Settings.
          </div>
        ) : (
          <div className="table-wrap">
            <table className="table">
              <thead>
                <tr>
                  <th>Node</th>
                  <th>Status</th>
                  <th>Zone</th>
                  <th>Sensors</th>
                  <th>Latest</th>
                  <th>Battery</th>
                  <th>Last heard</th>
                  <th />
                </tr>
              </thead>
              <tbody>
                {list.map((n) => (
                  <tr key={n.id} className="clickable" onClick={() => setParams({ edit: n.id })}>
                    <td>
                      <strong>{n.name}</strong>
                      <div className="row tiny muted" style={{ marginTop: 2 }}>
                        <code>{n.id}</code>
                        {n.simulated && <span className="tag sim">Sim</span>}
                        {!n.registered && <span className="tag">New</span>}
                      </div>
                    </td>
                    <td>
                      <OnlineDot online={n.online} />
                    </td>
                    <td>{n.registered ? (n.zone_name ?? "—") : <span className="muted">unassigned</span>}</td>
                    <td className="small">{n.capabilities.join(", ") || "—"}</td>
                    <td className="small">{readingSummary(n)}</td>
                    <td className="small">
                      {n.latest?.battery_pct != null ? <Battery pct={n.latest.battery_pct} /> : <span className="muted">—</span>}
                    </td>
                    <td className="small muted">{ago(n.last_seen)}</td>
                    <td>
                      <ChevronRight size={16} className="muted" />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
      {current && <NodeEditor key={current.id} node={current} onClose={() => setParams({})} />}
    </div>
  );
}
