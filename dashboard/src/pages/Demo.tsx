// Demo mode: drive the real hardware with a controlled environment (admins).

import {
  CloudOff,
  CloudRain,
  CloudSun,
  FlaskConical,
  Gauge,
  Play,
  ShieldCheck,
  Square,
  Sun,
  Thermometer,
  Unplug,
  Waves,
} from "lucide-react";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { api, type BlackoutStage, type DemoChange, type DemoState, type Zone } from "../api";
import { Notice, Segmented } from "../components/ui";
import { useStore } from "../store";

const SCENARIO_ICON: Record<string, ReactNode> = {
  normal: <CloudSun size={22} />,
  summer: <Sun size={22} />,
  rain_tomorrow: <CloudRain size={22} />,
  raining: <Waves size={22} />,
};

const BLACKOUT: { value: BlackoutStage; label: string; help: string }[] = [
  { value: "off", label: "Online", help: "Live forecast from the internet." },
  { value: "cached", label: "Saved forecast", help: "Internet lost: the last downloaded forecast is still used." },
  {
    value: "predicted",
    label: "Offline prediction",
    help: "Saved forecast too old: the ML model predicts tomorrow from the farm's own temperature and humidity.",
  },
  { value: "static", label: "No forecast", help: "Nothing left: the pump uses the crop's fixed level. Watering never stops." },
];

function useSend() {
  const [error, setError] = useState<string | null>(null);
  const send = async (changes: DemoChange) => {
    setError(null);
    try {
      await api.setDemo(changes);
    } catch (err) {
      setError((err as Error).message);
    }
  };
  return { error, send };
}

/** A slider that only tells the gateway when you let go (or pause), not on every pixel. */
function Slider({
  label,
  value,
  min,
  max,
  step = 1,
  unit,
  disabled,
  onCommit,
}: {
  label: string;
  value: number;
  min: number;
  max: number;
  step?: number;
  unit: string;
  disabled?: boolean;
  onCommit: (v: number) => void;
}) {
  const [local, setLocal] = useState(value);
  const dragging = useRef(false);
  const timer = useRef<number | undefined>(undefined);
  useEffect(() => {
    if (!dragging.current) setLocal(value);
  }, [value]);
  const change = (v: number) => {
    dragging.current = true;
    setLocal(v);
    window.clearTimeout(timer.current);
    timer.current = window.setTimeout(() => {
      dragging.current = false;
      onCommit(v);
    }, 250);
  };
  return (
    <label className="demo-slider">
      <span className="row">
        {label}
        <span className="spacer" />
        <strong>
          {local.toFixed(step < 1 ? 1 : 0)}
          {unit}
        </strong>
      </span>
      <input
        type="range"
        min={min}
        max={max}
        step={step}
        value={local}
        disabled={disabled}
        onChange={(e) => change(Number(e.target.value))}
      />
    </label>
  );
}

function ZoneLive({ zone, soil, demo, send }: { zone: Zone; soil: number; demo: DemoState; send: (c: DemoChange) => void }) {
  const d = zone.decision;
  const th = d.threshold;
  return (
    <div className="demo-zone">
      <div className="row">
        <strong>{zone.name}</strong>
        <span className="spacer" />
        <span className={`demo-pump ${zone.pump_on ? "on" : ""}`}>{zone.pump_on ? "Pump ON" : "Pump off"}</span>
      </div>
      <div className="demo-soil">
        <div className="demo-soil-value">
          {soil.toFixed(0)}
          <small>%</small>
        </div>
        <div className="demo-soil-bar" aria-hidden>
          <div className="fill" style={{ width: `${soil}%` }} />
          {th && <div className="mark start" style={{ left: `${th.value}%` }} title={`starts below ${th.value}%`} />}
          {th && <div className="mark stop" style={{ left: `${th.stop_at}%` }} title={`stops at ${th.stop_at}%`} />}
        </div>
      </div>
      <p className="small muted" style={{ margin: 0 }}>
        Virtual soil.{" "}
        {th ? (
          <>
            Pump starts below <strong>{th.value.toFixed(0)}%</strong> and stops at <strong>{th.stop_at.toFixed(0)}%</strong>
            {th.adjustments.length > 0 && <> (crop {th.base.toFixed(0)}%: {th.adjustments.map((a) => `${a.label} ${a.delta > 0 ? "+" : ""}${a.delta.toFixed(0)}`).join(", ")})</>}.
          </>
        ) : (
          "Waiting for the first decision…"
        )}
      </p>
      {d.reason && <p className="small" style={{ margin: 0 }}>Now: {d.reason}</p>}
      <Slider
        label="Set soil moisture"
        value={soil}
        min={5}
        max={95}
        unit="%"
        disabled={!demo.active}
        onCommit={(v) => send({ soil: { [zone.id]: v } })}
      />
    </div>
  );
}

export function Demo() {
  const { demo, zones } = useStore();
  const { error, send } = useSend();
  if (!demo) return null;
  const on = demo.active;

  return (
    <div className="stack" style={{ gap: 16 }}>
      <section className="card stack">
        <div className="title row">
          <FlaskConical size={18} />
          <h2>Demo mode</h2>
          <span className="spacer" />
          {on ? (
            <button className="btn danger" onClick={() => send({ active: false })}>
              <Square size={14} /> End demo
            </button>
          ) : (
            <button className="btn primary" onClick={() => send({ active: true })}>
              <Play size={14} /> Start demo
            </button>
          )}
        </div>
        <p className="small muted" style={{ margin: 0 }}>
          Control the environment and watch the <strong>real</strong> node, relay and pump react: weather, internet,
          tank and failures are made up, the decisions and the pump are real. Real soil can't change on cue, so fields
          with real nodes use a <strong>virtual soil</strong> that dries with the heat, gets wetter in rain and rises
          while the real pump runs. Every screen and Telegram alert is marked DEMO.
        </p>
        <Notice tone="info">
          <ShieldCheck size={14} style={{ verticalAlign: -2 }} /> Still protected: the node's own dry-tank cut-off
          (measured by its ultrasonic sensor) and the maximum run time. Keep the pump in water.
        </Notice>
        {error && <Notice tone="critical">{error}</Notice>}
      </section>

      <section className="card stack">
        <h3>1. Pick a scenario</h3>
        <div className="demo-scenarios">
          {demo.scenarios.map((s) => (
            <button
              key={s.id}
              className={`demo-scenario ${on && demo.scenario === s.id ? "on" : ""}`}
              onClick={() => send({ active: true, scenario: s.id })}
            >
              <span className="row">
                {SCENARIO_ICON[s.id]} <strong>{s.label}</strong>
              </span>
              <span className="small muted">{s.summary}</span>
            </button>
          ))}
        </div>
      </section>

      <div className="grid demo-grid">
        <section className="card stack">
          <h3>2. Watch the field</h3>
          {!on && <p className="small muted">Start the demo to see the virtual soil.</p>}
          {on && demo.zones.length === 0 && (
            <Notice tone="warning">No field has a real node yet. Register the node on the Nodes page first.</Notice>
          )}
          {demo.zones.map((z) =>
            zones[z.id] ? <ZoneLive key={z.id} zone={zones[z.id]} soil={z.soil} demo={demo} send={send} /> : null,
          )}
          <div className="row">
            <Gauge size={16} /> <span className="small">Time speed</span>
            <Segmented
              label="Time speed"
              value={String(demo.speed)}
              options={demo.speeds.map((s) => ({ value: String(s), label: `×${s}` }))}
              onChange={(v) => send({ speed: Number(v) })}
            />
          </div>
        </section>

        <section className="card stack">
          <h3 className="row">
            <Thermometer size={16} /> 3. Fine-tune the weather
          </h3>
          <Slider label="Temperature (max)" value={demo.temp_max} min={20} max={46} unit=" °C" disabled={!on} onCommit={(v) => send({ temp_max: v })} />
          <Slider label="Air humidity" value={demo.humidity} min={10} max={100} unit="%" disabled={!on} onCommit={(v) => send({ humidity: v })} />
          <Slider label="Rain tomorrow" value={demo.rain_tomorrow} min={0} max={60} unit=" mm" disabled={!on} onCommit={(v) => send({ rain_tomorrow: v })} />
          <Slider label="Chance of that rain" value={demo.rain_prob} min={0} max={100} step={5} unit="%" disabled={!on} onCommit={(v) => send({ rain_prob: v })} />
          <Slider label="Raining right now" value={demo.rain_now} min={0} max={20} unit=" mm/h" disabled={!on} onCommit={(v) => send({ rain_now: v })} />
          <p className="small muted" style={{ margin: 0 }}>
            Evaporation tomorrow: <strong>{demo.et0.toFixed(1)} mm</strong> (normal is about 4 mm).
          </p>
          {(demo.blackout === "predicted" || demo.blackout === "static") && (
            <Notice tone="warning">
              The internet is off in this demo, so these values aren't used:{" "}
              {demo.blackout === "predicted" ? "the offline ML model predicts tomorrow instead." : "the pump uses the crop's fixed level."}
            </Notice>
          )}
        </section>
      </div>

      <div className="grid demo-grid">
        <section className="card stack">
          <h3 className="row">
            <CloudOff size={16} /> 4. Internet blackout
          </h3>
          <Segmented
            label="Internet"
            value={demo.blackout}
            options={BLACKOUT.map((b) => ({ value: b.value, label: b.label }))}
            onChange={(v) => send({ active: true, blackout: v })}
          />
          <p className="small muted" style={{ margin: 0 }}>
            {BLACKOUT.find((b) => b.value === demo.blackout)?.help} Step through left to right to show the fallback.
          </p>
        </section>

        <section className="card stack">
          <h3 className="row">
            <Unplug size={16} /> 5. Faults
          </h3>
          <div className="row">
            <span className="small" style={{ minWidth: 90 }}>Water tank</span>
            {demo.tank_pct === null ? (
              <span className="small muted">real reading</span>
            ) : (
              <strong className="small">{demo.tank_pct.toFixed(0)}% (made up)</strong>
            )}
            <span className="spacer" />
            <button className="btn small" disabled={!on} onClick={() => send({ tank_pct: 0 })}>
              Empty the tank
            </button>
            <button className="btn small" disabled={!on || demo.tank_pct === null} onClick={() => send({ tank_real: true })}>
              Real level
            </button>
          </div>
          <div className="row">
            <span className="small" style={{ minWidth: 90 }}>Field unit</span>
            <span className={`small ${demo.node_down ? "" : "muted"}`}>{demo.node_down ? "failed (ignored)" : "working"}</span>
            <span className="spacer" />
            <button className={`btn small ${demo.node_down ? "" : "danger"}`} disabled={!on} onClick={() => send({ node_down: !demo.node_down })}>
              {demo.node_down ? "Bring it back" : "Make it fail"}
            </button>
          </div>
          <p className="small muted" style={{ margin: 0 }}>
            An empty tank blocks the pump; a failed unit goes offline and its pump stops by itself within 60 s. Both
            send an alert to linked Telegram chats.
          </p>
        </section>
      </div>
    </div>
  );
}
