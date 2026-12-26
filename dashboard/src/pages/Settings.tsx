import { Cable, Layers, MapPin, RefreshCw, Search, Trash2 } from "lucide-react";
import { useEffect, useState, type FormEvent } from "react";
import { api, type Location, type Zone } from "../api";
import { Notice } from "../components/ui";
import { useAuth } from "../auth";
import { useStore } from "../store";
import { AccountSettings, MyAccount } from "./Accounts";
import { MyTelegramCard, TelegramSettings } from "./Telegram";

type Msg = { tone: "info" | "critical"; text: string } | null;

function useAction() {
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<Msg>(null);
  const run = async (fn: () => Promise<unknown>, success: string) => {
    setBusy(true);
    setMsg(null);
    try {
      await fn();
      setMsg({ tone: "info", text: success });
      return true;
    } catch (err) {
      setMsg({ tone: "critical", text: (err as Error).message });
      return false;
    } finally {
      setBusy(false);
    }
  };
  return { busy, msg, run };
}

function LocationSettings() {
  const { status } = useStore();
  const current = status?.location;
  const [query, setQuery] = useState("");
  const [results, setResults] = useState<Location[]>([]);
  const [name, setName] = useState(current?.name ?? "");
  const [lat, setLat] = useState(current?.latitude.toString() ?? "");
  const [lon, setLon] = useState(current?.longitude.toString() ?? "");
  const { busy, msg, run } = useAction();

  useEffect(() => {
    if (!current) return;
    setName(current.name);
    setLat(current.latitude.toString());
    setLon(current.longitude.toString());
  }, [current?.name, current?.latitude, current?.longitude]); // eslint-disable-line react-hooks/exhaustive-deps

  const search = (e: FormEvent) => {
    e.preventDefault();
    run(async () => setResults(await api.geocode(query)), "Pick a result below, then save.");
  };

  const pick = (loc: Location) => {
    setName(loc.name);
    setLat(loc.latitude.toFixed(4));
    setLon(loc.longitude.toFixed(4));
    setResults([]);
  };

  const save = (e: FormEvent) => {
    e.preventDefault();
    run(
      () => api.setLocation({ name: name.trim(), latitude: Number(lat), longitude: Number(lon) }),
      "Location saved. The forecast is being refreshed for the new place.",
    );
  };

  return (
    <section className="card stack">
      <div className="title row">
        <MapPin size={18} />
        <h2>Farm location</h2>
      </div>
      <p className="small muted" style={{ margin: 0 }}>
        The weather forecast for this place sets every zone's daily threshold.
      </p>
      <form className="row" onSubmit={search}>
        <label className="field" style={{ flex: 1, minWidth: 220 }}>
          Search for a place
          <input value={query} onChange={(e) => setQuery(e.target.value)} placeholder="e.g. Tirunelveli" minLength={2} />
        </label>
        <button className="btn" type="submit" disabled={busy || query.trim().length < 2} style={{ alignSelf: "flex-end" }}>
          <Search size={14} /> Search
        </button>
      </form>
      {results.length > 0 && (
        <div className="stack" style={{ gap: 4 }}>
          {results.map((r) => (
            <button key={`${r.latitude},${r.longitude}`} className="btn" style={{ justifyContent: "flex-start" }} onClick={() => pick(r)}>
              {r.name} <span className="muted tiny">({r.latitude.toFixed(3)}, {r.longitude.toFixed(3)})</span>
            </button>
          ))}
        </div>
      )}
      <form className="stack" onSubmit={save}>
        <div className="form-grid">
          <label className="field" style={{ gridColumn: "1 / -1" }}>
            Display name
            <input value={name} onChange={(e) => setName(e.target.value)} required maxLength={120} />
          </label>
          <label className="field">
            Latitude
            <input type="number" step="0.0001" min={-90} max={90} value={lat} onChange={(e) => setLat(e.target.value)} required />
          </label>
          <label className="field">
            Longitude
            <input type="number" step="0.0001" min={-180} max={180} value={lon} onChange={(e) => setLon(e.target.value)} required />
            <span className="hint">No internet? Type the coordinates directly.</span>
          </label>
        </div>
        <div className="row">
          <button className="btn primary" type="submit" disabled={busy}>
            Save location
          </button>
        </div>
      </form>
      {msg && <Notice tone={msg.tone}>{msg.text}</Notice>}
    </section>
  );
}

function LinkSettings() {
  const { status } = useStore();
  const [ports, setPorts] = useState<{ device: string; description: string }[]>([]);
  const [port, setPort] = useState(status?.link.serial_port ?? "");
  const [simulator, setSimulator] = useState(status?.link.simulator ?? true);
  const { busy, msg, run } = useAction();

  const loadPorts = () => api.serialPorts().then(setPorts).catch(() => setPorts([]));
  useEffect(() => {
    loadPorts();
  }, []);

  const save = (e: FormEvent) => {
    e.preventDefault();
    if (!simulator && status?.link.simulator && !confirm("Turn off the simulator? Simulated nodes and their data will be removed.")) return;
    run(() => api.setLink({ serial_port: port, simulator }), "Link settings applied.");
  };

  return (
    <section className="card stack">
      <div className="title row">
        <Cable size={18} />
        <h2>Node link</h2>
      </div>
      <p className="small muted" style={{ margin: 0 }}>
        Choose the USB port of the demo node or of the LoRa receiver. Close the Arduino serial monitor first — only one
        program can use a port.
      </p>
      <form className="stack" onSubmit={save}>
        <div className="row">
          <label className="field" style={{ flex: 1, minWidth: 220 }}>
            Serial port
            <select value={port} onChange={(e) => setPort(e.target.value)}>
              <option value="">Not connected</option>
              {port && !ports.some((p) => p.device === port) && <option value={port}>{port} (not found)</option>}
              {ports.map((p) => (
                <option key={p.device} value={p.device}>
                  {p.device} — {p.description}
                </option>
              ))}
            </select>
          </label>
          <button type="button" className="btn" onClick={loadPorts} style={{ alignSelf: "flex-end" }} aria-label="Rescan ports">
            <RefreshCw size={14} /> Rescan
          </button>
        </div>
        <label className="row small" style={{ cursor: "pointer" }}>
          <input type="checkbox" checked={simulator} onChange={(e) => setSimulator(e.target.checked)} />
          Run the simulated field (four virtual nodes in three zones, clearly marked "Simulated")
        </label>
        <div className="row">
          <button className="btn primary" type="submit" disabled={busy}>
            Apply
          </button>
        </div>
      </form>
      {msg && <Notice tone={msg.tone}>{msg.text}</Notice>}
      {status && status.transports.length > 0 && (
        <div className="table-wrap">
          <table className="table">
            <tbody>
              {status.transports.map((t) => (
                <tr key={t.name}>
                  <td>
                    <span className={`dot ${t.connected ? "good" : "critical"}`} style={{ display: "inline-block", marginRight: 8 }} />
                    {t.kind === "serial" ? `USB ${t.port}` : "Simulator"}
                  </td>
                  <td className="small muted">
                    {t.connected ? "connected" : t.last_error ?? "waiting for device…"}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

function ZoneRow({ zone }: { zone: Zone }) {
  const { crops, nodes, zones } = useStore();
  const [name, setName] = useState(zone.name);
  const [crop, setCrop] = useState(zone.crop);
  const [base, setBase] = useState(zone.base_override?.toString() ?? "");
  // "none" = measuring only, "" = the pump node placed in the zone, otherwise "<node> <pump number>"
  const [pump, setPump] = useState(zone.monitor_only ? "none" : zone.pump_node_id ? `${zone.pump_node_id} ${zone.pump_ch}` : "");
  const pumps = Object.values(nodes)
    .filter((n) => n.registered && n.capabilities.includes("PUMP"))
    .flatMap((n) => (n.capabilities.includes("PUMP2") ? [1, 2] : [1]).map((ch) => {
      const usedBy = Object.values(zones).find((z) => z.id !== zone.id && z.pump_unit === n.id && z.pump_unit_ch === ch);
      return {
        value: `${n.id} ${ch}`,
        label: `${n.name}${n.capabilities.includes("PUMP2") ? `, pump ${ch}` : ""}${usedBy ? ` (waters ${usedBy.name})` : ""}`,
        used: Boolean(usedBy),
      };
    }));
  if (zone.pump_node_id && !pumps.some((p) => p.value === `${zone.pump_node_id} ${zone.pump_ch}`)) {
    pumps.push({ value: `${zone.pump_node_id} ${zone.pump_ch}`, label: `${zone.pump_node_id}, pump ${zone.pump_ch} (not available)`, used: false });
  }
  const { busy, msg, run } = useAction();

  const save = (e: FormEvent) => {
    e.preventDefault();
    const changes: Record<string, unknown> = { name: name.trim(), crop };
    if (base.trim() === "") changes.clear_base_override = true;
    else changes.base_override = Number(base);
    const [pumpNode, pumpCh] = pump && pump !== "none" ? pump.split(" ") : [null, "1"];
    Object.assign(changes, { monitor_only: pump === "none", pump_node_id: pumpNode, pump_ch: Number(pumpCh) });
    run(() => api.updateZone(zone.id, changes), "Saved.");
  };

  return (
    <form className="stack" onSubmit={save} style={{ borderTop: "1px solid var(--border)", paddingTop: 14 }}>
      <div className="form-grid">
        <label className="field">
          Name <span className="hint">Zone ID {zone.id}</span>
          <input value={name} onChange={(e) => setName(e.target.value)} required maxLength={40} />
        </label>
        <label className="field">
          Crop
          <select value={crop} onChange={(e) => setCrop(e.target.value)}>
            {Object.entries(crops).map(([key, c]) => (
              <option key={key} value={key}>
                {c.label} (base {c.base}%)
              </option>
            ))}
          </select>
        </label>
        <label className="field">
          Watered by
          <select value={pump} onChange={(e) => setPump(e.target.value)}>
            <option value="">The pump node in this zone</option>
            {pumps.map((p) => (
              <option key={p.value} value={p.value} disabled={p.used}>
                {p.label}
              </option>
            ))}
            <option value="none">No watering, only measure</option>
          </select>
        </label>
        <label className="field">
          Custom base threshold (%)
          <input type="number" min={5} max={90} value={base} onChange={(e) => setBase(e.target.value)} placeholder={`crop default ${crops[crop]?.base ?? ""}`} />
        </label>
      </div>
      <div className="row">
        <button className="btn primary small" type="submit" disabled={busy}>
          Save
        </button>
        <button
          type="button"
          className="btn small danger"
          disabled={busy || zone.nodes.length > 0}
          title={zone.nodes.length > 0 ? "Move this zone's nodes first" : "Delete zone"}
          onClick={() => confirm(`Delete ${zone.name}?`) && run(() => api.deleteZone(zone.id), "Deleted.")}
        >
          <Trash2 size={13} /> Delete
        </button>
        <span className="small muted">{zone.nodes.length} node(s)</span>
      </div>
      {msg && <Notice tone={msg.tone}>{msg.text}</Notice>}
    </form>
  );
}

function ZoneSettings() {
  const { zones, crops } = useStore();
  const [id, setId] = useState("");
  const [name, setName] = useState("");
  const [crop, setCrop] = useState("general");
  const { busy, msg, run } = useAction();

  const create = async (e: FormEvent) => {
    e.preventDefault();
    if (await run(() => api.createZone({ id: id.trim(), name: name.trim(), crop }), "Zone created.")) {
      setId("");
      setName("");
    }
  };

  return (
    <section className="card stack">
      <div className="title row">
        <Layers size={18} />
        <h2>Zones and crops</h2>
      </div>
      <p className="small muted" style={{ margin: 0 }}>
        A zone is an area watered by one pump, or one that is only measured. Its crop sets the base threshold; tomorrow's weather then adjusts it.
      </p>
      {Object.values(zones).map((z) => (
        <ZoneRow key={z.id} zone={z} />
      ))}
      <form className="stack" onSubmit={create} style={{ borderTop: "1px solid var(--border)", paddingTop: 14 }}>
        <h3>Add a zone</h3>
        <div className="form-grid">
          <label className="field">
            Zone ID
            <input value={id} onChange={(e) => setId(e.target.value)} required maxLength={8} pattern="[A-Za-z0-9-]+" placeholder="Z2" />
          </label>
          <label className="field">
            Name
            <input value={name} onChange={(e) => setName(e.target.value)} required maxLength={40} placeholder="North field" />
          </label>
          <label className="field">
            Crop
            <select value={crop} onChange={(e) => setCrop(e.target.value)}>
              {Object.entries(crops).map(([key, c]) => (
                <option key={key} value={key}>
                  {c.label}
                </option>
              ))}
            </select>
          </label>
        </div>
        <div className="row">
          <button className="btn" type="submit" disabled={busy}>
            Add zone
          </button>
        </div>
        {msg && <Notice tone={msg.tone}>{msg.text}</Notice>}
      </form>
    </section>
  );
}

export function Settings() {
  const { isAdmin } = useAuth();
  if (!isAdmin) {
    return (
      <div className="grid" style={{ gridTemplateColumns: "repeat(auto-fit, minmax(min(380px, 100%), 1fr))", alignItems: "start" }}>
        <div className="stack">
          <MyAccount />
          <MyTelegramCard />
        </div>
        <Notice tone="info">Farm settings, nodes and accounts can only be changed by an admin.</Notice>
      </div>
    );
  }
  return (
    <div className="grid" style={{ gridTemplateColumns: "repeat(auto-fit, minmax(min(380px, 100%), 1fr))", alignItems: "start" }}>
      <div className="stack">
        <LocationSettings />
        <LinkSettings />
        <TelegramSettings />
        <MyAccount />
      </div>
      <div className="stack">
        <ZoneSettings />
        <AccountSettings />
        <MyTelegramCard />
      </div>
    </div>
  );
}
