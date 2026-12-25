// Simple view: large text, plain sentences, two big buttons per field.
// Meant for older family members and workers. English or Tamil.

import { CloudRain, Droplets, LogOut, Power, Settings2, Square, Sun, ThermometerSun, TriangleAlert, Waves } from "lucide-react";
import { useState, type ReactNode } from "react";
import { api, type Lang, type Zone } from "./api";
import { Battery } from "./components/ui";
import { DemoBanner } from "./components/DemoBanner";
import { useAuth } from "./auth";
import { useStore } from "./store";

const TEXT = {
  en: {
    hello: "Hello",
    soil: "Soil moisture",
    tank: "Water tank",
    dry: "Dry",
    ok: "Good",
    wet: "Wet",
    full: "Full",
    half: "Half",
    low: "Low",
    empty: "Empty",
    unknown: "No reading",
    watering: "Watering now",
    wateringUntil: (stop: number) => `Water stops by itself when the soil reaches ${stop}%.`,
    manualRun: (mins: number) => `Started by hand. Stops in about ${mins} min.`,
    fine: "Soil is fine. No water needed.",
    fineDetail: (start: number) => `Water starts by itself when the soil drops below ${start}%.`,
    drySoon: "Soil is dry. Water will start soon.",
    autoOff: "Automatic watering is OFF",
    autoOffDetail: "The pump will not start by itself.",
    autoOn: "Turn automatic watering ON",
    tankLow: "Tank is low. Please fill the tank.",
    tankLowDetail: "The pump is stopped so it does not run dry.",
    tankUnknown: "The tank level is unknown.",
    tankUnknownDetail: "No automatic watering now. Please check the tank sensor.",
    noData: "No news from the field unit.",
    noDataDetail: "Check that the field unit has power. If it still does not work, call the admin.",
    noPump: "Pump unit is not connected.",
    measuring: "Only measuring here. This field has no pump.",
    battery: "Battery",
    start: "Start water",
    minutes: "10 minutes",
    stop: "Stop water",
    tomorrow: "Tomorrow",
    rainLikely: (mm: number) => `Rain likely (about ${mm} mm). Less watering needed.`,
    hot: "Hot and dry day. Plants need more water.",
    normal: "Normal weather.",
    noForecast: "No weather forecast now (no internet). Watering still works.",
    advanced: "Full view",
    logout: "Log out",
    simulated: "Practice field (not real)",
    busy: "Please wait…",
  },
  ta: {
    hello: "வணக்கம்",
    soil: "மண் ஈரம்",
    tank: "தண்ணீர் தொட்டி",
    dry: "காய்ந்துள்ளது",
    ok: "சரி",
    wet: "ஈரமாக உள்ளது",
    full: "நிறைவு",
    half: "பாதி",
    low: "குறைவு",
    empty: "காலி",
    unknown: "தகவல் இல்லை",
    watering: "தண்ணீர் பாய்கிறது",
    wateringUntil: (stop: number) => `மண் ஈரம் ${stop}% ஆனதும் தானாக நிற்கும்.`,
    manualRun: (mins: number) => `கையால் இயக்கப்பட்டது. சுமார் ${mins} நிமிடத்தில் நிற்கும்.`,
    fine: "மண் ஈரம் சரியாக உள்ளது. தண்ணீர் தேவையில்லை.",
    fineDetail: (start: number) => `மண் ஈரம் ${start}% க்கு கீழே போனால் தானாக தண்ணீர் பாயும்.`,
    drySoon: "மண் காய்ந்துள்ளது. விரைவில் தண்ணீர் பாயும்.",
    autoOff: "தானியங்கி நீர்ப்பாசனம் நிறுத்தப்பட்டுள்ளது",
    autoOffDetail: "மோட்டார் தானாக இயங்காது.",
    autoOn: "தானியங்கியை மீண்டும் இயக்கு",
    tankLow: "தொட்டியில் தண்ணீர் குறைவு. தொட்டியை நிரப்புங்கள்.",
    tankLowDetail: "மோட்டார் காய்ந்து ஓடாமல் இருக்க நிறுத்தப்பட்டுள்ளது.",
    tankUnknown: "தொட்டியின் அளவு தெரியவில்லை.",
    tankUnknownDetail: "தானாக தண்ணீர் பாயாது. தொட்டி சென்சாரைப் பாருங்கள்.",
    noData: "வயல் கருவியிலிருந்து தகவல் வரவில்லை.",
    noDataDetail: "வயல் கருவிக்கு மின்சாரம் உள்ளதா என பாருங்கள். சரியாகவில்லை என்றால் நிர்வாகியை அழையுங்கள்.",
    noPump: "மோட்டார் கருவி இணைக்கப்படவில்லை.",
    measuring: "இங்கு அளவீடு மட்டுமே. இந்த வயலுக்கு மோட்டார் இல்லை.",
    battery: "பேட்டரி",
    start: "தண்ணீர் விடு",
    minutes: "10 நிமிடம்",
    stop: "தண்ணீரை நிறுத்து",
    tomorrow: "நாளை",
    rainLikely: (mm: number) => `மழை வர வாய்ப்பு (சுமார் ${mm} மி.மீ). குறைவான தண்ணீர் போதும்.`,
    hot: "வெயில் அதிகம். செடிகளுக்கு அதிக தண்ணீர் தேவை.",
    normal: "வழக்கமான வானிலை.",
    noForecast: "இப்போது வானிலை தகவல் இல்லை (இணையம் இல்லை). நீர்ப்பாசனம் தொடர்ந்து இயங்கும்.",
    advanced: "முழு காட்சி",
    logout: "வெளியேறு",
    simulated: "பயிற்சி வயல் (உண்மை அல்ல)",
    busy: "காத்திருக்கவும்…",
  },
} as const;

type T = (typeof TEXT)[Lang];
type Tone = "good" | "water" | "warning" | "critical";

function Big({ tone, icon, title, detail, children }: { tone: Tone; icon: ReactNode; title: string; detail?: string; children?: ReactNode }) {
  return (
    <div className={`simple-status tone-${tone}`} role="status">
      <div className="simple-status-icon" aria-hidden>
        {icon}
      </div>
      <div>
        <div className="simple-status-title">{title}</div>
        {detail && <div className="simple-status-detail">{detail}</div>}
        {children}
      </div>
    </div>
  );
}

function ZonePanel({ zone, t }: { zone: Zone; t: T }) {
  const { nodes } = useStore();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const d = zone.decision;
  const threshold = d.threshold;
  const members = zone.nodes.map((id) => nodes[id]).filter(Boolean);
  const simulated = members.some((n) => n.simulated);
  const pumpNode = d.pump_node ? nodes[d.pump_node] : undefined;
  const soil = d.soil_pct ?? null;
  const tank = d.tank_pct ?? null;
  const tankLow = tank !== null && pumpNode !== undefined && tank <= pumpNode.tank_min_pct;
  const now = Date.now() / 1000;

  const act = async (fn: () => Promise<unknown>) => {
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

  const soilWord =
    soil === null || !threshold ? t.unknown : soil < threshold.value ? t.dry : soil < threshold.stop_at + 20 ? t.ok : t.wet;
  const tankWord = tank === null ? t.unknown : tank >= 80 ? t.full : tank >= 40 ? t.half : tank > 10 ? t.low : t.empty;

  let status: ReactNode;
  if (zone.pump_on) {
    const manualLeft = zone.mode === "manual" && zone.manual_until > now ? Math.max(1, Math.round((zone.manual_until - now) / 60)) : 0;
    status = (
      <Big tone="water" icon={<Droplets size={40} />} title={t.watering}
        detail={manualLeft ? t.manualRun(manualLeft) : threshold ? t.wateringUntil(Math.round(threshold.stop_at)) : undefined} />
    );
  } else if (tankLow) {
    status = <Big tone="critical" icon={<TriangleAlert size={40} />} title={t.tankLow} detail={t.tankLowDetail} />;
  } else if (soil === null) {
    status = <Big tone="warning" icon={<TriangleAlert size={40} />} title={t.noData} detail={t.noDataDetail} />;
  } else if (zone.monitor_only) {
    status = <Big tone="good" icon={<Droplets size={40} />} title={t.measuring} />;
  } else if (!pumpNode) {
    status = <Big tone="warning" icon={<TriangleAlert size={40} />} title={t.noPump} detail={t.noDataDetail} />;
  } else if (zone.mode === "manual") {
    status = (
      <Big tone="warning" icon={<Power size={40} />} title={t.autoOff} detail={t.autoOffDetail}>
        <button className="simple-btn auto" disabled={busy} onClick={() => act(() => api.updateZone(zone.id, { mode: "auto" }))}>
          {t.autoOn}
        </button>
      </Big>
    );
  } else if (tank === null && pumpNode.capabilities.includes("TANK") && pumpNode.tank_height_cm) {
    status = <Big tone="warning" icon={<TriangleAlert size={40} />} title={t.tankUnknown} detail={t.tankUnknownDetail} />;
  } else if (threshold && soil < threshold.value) {
    status = <Big tone="warning" icon={<Sun size={40} />} title={t.drySoon} />;
  } else {
    status = (
      <Big tone="good" icon={<Droplets size={40} />} title={t.fine} detail={threshold ? t.fineDetail(Math.round(threshold.value)) : undefined} />
    );
  }

  return (
    <section className="simple-zone" aria-label={zone.name}>
      <h2>
        {zone.name}
        {simulated && <span className="simple-sim">{t.simulated}</span>}
      </h2>
      {status}

      <div className="simple-gauges">
        <div className="simple-gauge">
          <div className="simple-label">
            <Droplets size={22} aria-hidden /> {t.soil}
          </div>
          <div className="simple-number">{soil === null ? "—" : `${Math.round(soil)}%`}</div>
          <div className="simple-word">{soilWord}</div>
          <div className="simple-bar" aria-hidden>
            <div style={{ width: `${soil ?? 0}%`, background: "var(--water)" }} />
          </div>
        </div>
        {(tank !== null || pumpNode?.capabilities.includes("TANK")) && (
          <div className="simple-gauge">
            <div className="simple-label">
              <Waves size={22} aria-hidden /> {t.tank}
            </div>
            <div className="simple-number">{tank === null ? "—" : `${Math.round(tank)}%`}</div>
            <div className="simple-word">{tankWord}</div>
            <div className="simple-bar" aria-hidden>
              <div style={{ width: `${tank ?? 0}%`, background: tankLow ? "var(--critical)" : "var(--series-3)" }} />
            </div>
          </div>
        )}
      </div>

      {members.filter((n) => n.latest?.battery_pct != null).map((n) => (
        <p key={n.id} className="row" style={{ gap: 10, fontSize: "1.1rem", margin: "4px 0" }}>
          <Battery pct={n.latest!.battery_pct!} /> {t.battery}: {n.name}
        </p>
      ))}

      {!zone.monitor_only && <div className="simple-actions">
        {zone.pump_on ? (
          <button className="simple-btn stop" disabled={busy} onClick={() => act(() => api.pump(zone.id, false))}>
            <Square size={26} aria-hidden /> {busy ? t.busy : t.stop}
          </button>
        ) : (
          <button className="simple-btn start" disabled={busy || tankLow || !pumpNode} onClick={() => act(() => api.pump(zone.id, true, 10))}>
            <Droplets size={26} aria-hidden /> {busy ? t.busy : t.start}
            <span className="simple-btn-sub">{t.minutes}</span>
          </button>
        )}
      </div>}
      {error && <p className="simple-error">{error}</p>}
    </section>
  );
}

function Tomorrow({ t }: { t: T }) {
  const { weather } = useStore();
  const day = weather?.tomorrow;
  if (!weather || !day || weather.source === "static") {
    return <Big tone="warning" icon={<CloudRain size={36} />} title={t.tomorrow} detail={t.noForecast} />;
  }
  const rain = day.rain_mm ?? 0;
  const prob = day.rain_prob ?? 0;
  let sentence: string = t.normal;
  let icon = <Sun size={36} />;
  if (rain >= 2 && prob >= 50) {
    sentence = t.rainLikely(Math.round(rain));
    icon = <CloudRain size={36} />;
  } else if ((day.et0 ?? 0) >= 5) {
    sentence = t.hot;
    icon = <ThermometerSun size={36} />;
  }
  const temp = day.temp_max !== null ? ` · ${Math.round(day.temp_max)}°C` : "";
  return <Big tone="good" icon={icon} title={`${t.tomorrow}${temp}`} detail={sentence} />;
}

export function SimpleView({ onAdvanced }: { onAdvanced: () => void }) {
  const { user, logout, updateUser } = useAuth();
  const { zones, nodes, status } = useStore();
  const lang: Lang = user.prefs.lang ?? "en";
  const t = TEXT[lang];

  const setLang = async (next: Lang) => {
    if (next === lang) return;
    updateUser({ ...user, prefs: { ...user.prefs, lang: next } });
    try {
      updateUser(await api.setPrefs({ lang: next }));
    } catch {
      /* keep the local choice */
    }
  };

  // Zones that have nodes; real fields first, the practice (simulated) field last.
  const list = Object.values(zones)
    .filter((z) => z.nodes.length > 0)
    .sort((a, b) => Number(a.nodes.some((id) => nodes[id]?.simulated)) - Number(b.nodes.some((id) => nodes[id]?.simulated)));

  return (
    <div className="simple" lang={lang}>
      <header className="simple-header">
        <div className="brand">
          <img src="/favicon.svg" alt="" />
          <div>
            <strong>NeerMithran</strong>
            <span>{status?.location.name}</span>
          </div>
        </div>
        <div className="simple-header-actions">
          <div className="simple-lang" role="group" aria-label="Language">
            <button className={lang === "ta" ? "on" : ""} onClick={() => setLang("ta")} lang="ta">
              தமிழ்
            </button>
            <button className={lang === "en" ? "on" : ""} onClick={() => setLang("en")} lang="en">
              English
            </button>
          </div>
          <button className="btn" onClick={onAdvanced}>
            <Settings2 size={16} /> {t.advanced}
          </button>
          <button className="btn icon" onClick={logout} aria-label={t.logout} title={t.logout}>
            <LogOut size={16} />
          </button>
        </div>
      </header>

      <main className="simple-main">
        <DemoBanner lang={lang} />
        <p className="simple-hello">
          {t.hello}, {user.display_name}
        </p>
        {list.map((z) => (
          <ZonePanel key={z.id} zone={z} t={t} />
        ))}
        <Tomorrow t={t} />
      </main>
    </div>
  );
}
