import { CloudOff, CloudSun, RefreshCw } from "lucide-react";
import { useState } from "react";
import { api } from "../api";
import { ago, num, SOURCE_LABEL, weekday } from "../format";
import { useStore } from "../store";
import { Notice } from "./ui";

export function WeatherPanel() {
  const { weather } = useStore();
  const [busy, setBusy] = useState(false);
  if (!weather) return null;
  const t = weather.tomorrow;

  const refresh = async () => {
    setBusy(true);
    try {
      await api.refreshWeather();
    } finally {
      setBusy(false);
    }
  };

  return (
    <section className="card" aria-label="Weather">
      <div className="card-head">
        <div className="title">
          {weather.online ? <CloudSun size={18} color="var(--water)" /> : <CloudOff size={18} color="var(--text-2)" />}
          <h2>Weather</h2>
        </div>
        <button className="btn icon" onClick={refresh} disabled={busy} title="Refresh forecast" aria-label="Refresh forecast">
          <RefreshCw size={15} className={busy ? "spin" : ""} />
        </button>
      </div>

      {weather.source === "live" && (
        <p className="small muted" style={{ marginTop: -6 }}>
          {SOURCE_LABEL.live} · updated {ago(weather.fetched_at)}
        </p>
      )}
      {weather.source === "cached" && (
        <Notice tone="warning">
          <strong>Offline.</strong> Using the forecast saved {ago(weather.fetched_at)}. Irrigation keeps adjusting
          for tomorrow's weather.
        </Notice>
      )}
      {weather.source === "predicted" && (
        <Notice tone="warning">
          <strong>Offline.</strong> No saved forecast covers tomorrow, so the gateway is predicting it locally
          {weather.prediction?.method === "local sensors" ? " from the field sensors" : " from seasonal averages"}.
        </Notice>
      )}
      {weather.source === "static" && (
        <Notice tone="warning">
          <strong>No forecast available.</strong> Each zone uses its crop's base threshold until the internet is
          back.
        </Notice>
      )}

      {weather.current && (
        <div className="row small" style={{ margin: "12px 0 0" }}>
          <span className="muted">Now:</span>
          <strong>{num(weather.current.temperature, " °C")}</strong>
          <span>{weather.current.condition}</span>
          <span className="muted">· humidity {num(weather.current.humidity, "%", 0)}</span>
        </div>
      )}

      {t && (
        <>
          <h3 style={{ marginTop: 14 }}>Tomorrow · {t.condition}</h3>
          <div className="wx-tomorrow">
            <div className="stat">
              <div className="label">Temperature</div>
              <div className="value tabular">
                {num(t.temp_max, "°", 0)} <span className="small muted">/ {num(t.temp_min, "°", 0)}</span>
              </div>
            </div>
            <div className="stat">
              <div className="label">Rain</div>
              <div className="value tabular">
                {num(t.rain_mm, " mm")} <span className="small muted">{num(t.rain_prob, "%", 0)}</span>
              </div>
            </div>
            <div className="stat">
              <div className="label">Evapotranspiration (ET₀)</div>
              <div className="value tabular">{num(t.et0, " mm")}</div>
            </div>
            <div className="stat">
              <div className="label">Wind / humidity</div>
              <div className="value tabular">
                {num(t.wind_max, "", 0)} <span className="small muted">km/h · {num(t.humidity_mean, "%", 0)}</span>
              </div>
            </div>
          </div>
        </>
      )}

      {weather.days.length > 0 && (
        <div className="days" aria-label="Forecast">
          {weather.days.slice(0, 6).map((d) => (
            <div key={d.date} className={`day ${d.date === t?.date ? "tomorrow" : ""}`} title={d.condition}>
              <span className="muted">{weekday(d.date)}</span>
              <strong className="tabular">{num(d.temp_max, "°", 0)}</strong>
              <span className="tabular" style={{ color: "var(--water)" }}>
                {num(d.rain_mm, "mm", 0)}
              </span>
            </div>
          ))}
        </div>
      )}
      <p className="tiny muted" style={{ marginBottom: 0 }}>
        {weather.location.name}
      </p>
    </section>
  );
}
