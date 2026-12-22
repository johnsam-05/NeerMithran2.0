import { BellRing } from "lucide-react";
import { Link } from "react-router-dom";
import { EventList } from "../components/EventList";
import { ZoneHistory } from "../components/HistoryChart";
import { WeatherPanel } from "../components/WeatherPanel";
import { ZoneCard } from "../components/ZoneCard";
import { Notice } from "../components/ui";
import { useStore } from "../store";

export function Overview() {
  const { zones, nodes, events } = useStore();
  const zoneList = Object.values(zones).sort((a, b) => Number(a.id.startsWith("SIM")) - Number(b.id.startsWith("SIM")) || a.id.localeCompare(b.id));
  const pending = Object.values(nodes).filter((n) => !n.registered);

  return (
    <div className="stack">
      {pending.map((n) => (
        <Notice key={n.id} tone="info">
          <div className="row">
            <BellRing size={15} />
            <span>
              New node <strong>{n.id}</strong> detected ({n.capabilities.join(", ") || "no sensors reported yet"}).
            </span>
            <Link className="btn small primary" to={`/nodes?edit=${encodeURIComponent(n.id)}`}>
              Register
            </Link>
          </div>
        </Notice>
      ))}

      <div className="grid grid-main">
        <div className="stack">
          <div className="grid grid-zones">
            {zoneList.map((z) => (
              <ZoneCard key={z.id} zone={z} />
            ))}
          </div>
          {zoneList.map((z) => (
            <ZoneHistory key={z.id} zone={z} />
          ))}
        </div>
        <div className="stack">
          <WeatherPanel />
          <section className="card">
            <div className="card-head">
              <h2>Recent activity</h2>
              <Link to="/activity" className="small muted">
                See all
              </Link>
            </div>
            <EventList events={events.slice(0, 8)} />
          </section>
        </div>
      </div>
    </div>
  );
}
