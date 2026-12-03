import { useEffect, useState } from "react";
import { api, type GatewayEvent, type Level } from "../api";
import { EventList } from "../components/EventList";
import { Segmented } from "../components/ui";
import { useStore } from "../store";

type Filter = "all" | Level;

export function Activity() {
  const { events: live } = useStore();
  const [history, setHistory] = useState<GatewayEvent[]>([]);
  const [filter, setFilter] = useState<Filter>("all");

  useEffect(() => {
    api.events(500).then(setHistory).catch(() => setHistory([]));
  }, []);

  // Live events first, then older history without duplicates.
  const seen = new Set(live.map((e) => e.id));
  const all = [...live, ...history.filter((e) => !seen.has(e.id))];
  const shown = filter === "all" ? all : all.filter((e) => e.level === filter);

  return (
    <section className="card">
      <div className="card-head">
        <h2>Activity log</h2>
        <Segmented
          label="Filter by level"
          value={filter}
          onChange={setFilter}
          options={[
            { value: "all", label: "All" },
            { value: "info", label: "Info" },
            { value: "warning", label: "Warnings" },
            { value: "critical", label: "Critical" },
          ]}
        />
      </div>
      <EventList events={shown} empty="No events for this filter." />
    </section>
  );
}
