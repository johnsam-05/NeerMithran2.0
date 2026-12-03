import type { GatewayEvent } from "../api";
import { dateTime } from "../format";
import { StatusIcon } from "./ui";

export function EventList({ events, empty = "Nothing has happened yet." }: { events: GatewayEvent[]; empty?: string }) {
  if (events.length === 0) return <div className="empty small">{empty}</div>;
  return (
    <ul className="events">
      {events.map((e) => (
        <li key={e.id}>
          <StatusIcon tone={e.level} />
          <span>{e.message}</span>
          <time dateTime={new Date(e.ts * 1000).toISOString()}>{dateTime(e.ts)}</time>
        </li>
      ))}
    </ul>
  );
}
