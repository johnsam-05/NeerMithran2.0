import { Activity as ActivityIcon, Cpu, Droplets, Eye, FlaskConical, LayoutDashboard, LogOut, MapPin, RadioTower, Settings as SettingsIcon } from "lucide-react";
import { api, type Mode } from "./api";
import { useAuth } from "./auth";
import { SimpleView } from "./SimpleView";
import { NavLink, Route, Routes, useLocation } from "react-router-dom";
import { Chip, Notice } from "./components/ui";
import { DemoBanner } from "./components/DemoBanner";
import { SOURCE_LABEL } from "./format";
import { Activity } from "./pages/Activity";
import { Demo } from "./pages/Demo";
import { Insights } from "./pages/Insights";
import { Network } from "./pages/Network";
import { Nodes } from "./pages/Nodes";
import { Overview } from "./pages/Overview";
import { Settings } from "./pages/Settings";
import { useStore } from "./store";

const TITLES: Record<string, string> = {
  "/": "Farm overview",
  "/nodes": "Nodes",
  "/settings": "Settings",
  "/activity": "Activity",
  "/insights": "Water & forecast insights",
  "/network": "Network health",
  "/demo": "Demo mode",
};

function StatusChips() {
  const { connected, status, weather, nodes } = useStore();
  const serial = status?.transports.find((t) => t.kind === "serial");
  const list = Object.values(nodes).filter((n) => n.registered);
  const online = list.filter((n) => n.online).length;
  return (
    <div className="chips" aria-label="System status">
      <Chip tone={connected ? "good" : "critical"}>{connected ? "Gateway live" : "Gateway disconnected"}</Chip>
      <Chip tone={serial ? (serial.connected ? "good" : "critical") : undefined}>
        {serial ? `Link ${serial.port} ${serial.connected ? "connected" : "not found"}` : "No USB link"}
      </Chip>
      <Chip tone={list.length && online === list.length ? "good" : online ? "warning" : "critical"}>
        {online}/{list.length} nodes online
      </Chip>
      {weather && (
        <Chip tone={weather.source === "live" ? "good" : "warning"}>
          {status?.internet ? "Internet" : "Offline"} · {SOURCE_LABEL[weather.source]}
        </Chip>
      )}
    </div>
  );
}

function useMode(): [Mode, (mode: Mode) => void] {
  const { user, updateUser } = useAuth();
  const setMode = (mode: Mode) => {
    updateUser({ ...user, prefs: { ...user.prefs, mode } });
    api.setPrefs({ mode }).then(updateUser).catch(() => undefined);
  };
  return [user.prefs.mode ?? "simple", setMode];
}

function UserBox({ onSimple }: { onSimple: () => void }) {
  const { user, logout } = useAuth();
  return (
    <div className="user-box">
      <button className="btn small simple-switch" onClick={onSimple}>
        <Eye size={14} /> Simple view
      </button>
      <div style={{ minWidth: 0 }}>
        <strong>{user.display_name}</strong>
        <span>{user.role === "admin" ? "Admin" : "User"}</span>
      </div>
      <button className="btn icon" onClick={logout} title="Log out" aria-label="Log out">
        <LogOut size={15} />
      </button>
    </div>
  );
}

export function App() {
  const { loaded, error, nodes, status, demo } = useStore();
  const { isAdmin } = useAuth();
  const pending = Object.values(nodes).filter((n) => !n.registered).length;
  const path = useLocation().pathname;
  const [mode, setMode] = useMode();

  if (mode === "simple") {
    if (!loaded) return <div className="loading">{error ? `Can't reach the gateway (${error}).` : "Connecting…"}</div>;
    return <SimpleView onAdvanced={() => setMode("advanced")} />;
  }

  return (
    <div className="app">
      <aside className="sidebar">
        <div className="brand">
          <img src="/favicon.svg" alt="" />
          <div>
            <strong>NeerMithran</strong>
            <span>Smart irrigation</span>
          </div>
        </div>
        <nav className="nav" aria-label="Main">
          <NavLink to="/" end>
            <LayoutDashboard size={17} /> Overview
          </NavLink>
          <NavLink to="/nodes">
            <Cpu size={17} /> Nodes {pending > 0 && <span className="count">{pending}</span>}
          </NavLink>
          <NavLink to="/insights">
            <Droplets size={17} /> Insights
          </NavLink>
          <NavLink to="/network">
            <RadioTower size={17} /> Network
          </NavLink>
          <NavLink to="/activity">
            <ActivityIcon size={17} /> Activity
          </NavLink>
          {isAdmin && (
            <NavLink to="/demo">
              <FlaskConical size={17} /> Demo {demo?.active && <span className="count demo-count">ON</span>}
            </NavLink>
          )}
          <NavLink to="/settings">
            <SettingsIcon size={17} /> Settings
          </NavLink>
        </nav>
        <UserBox onSimple={() => setMode("simple")} />
        <div className="sidebar-foot">Gateway v{status?.version ?? "—"}</div>
      </aside>

      <main className="main">
        <header className="topbar">
          <div>
            <h1>{TITLES[path] ?? "NeerMithran"}</h1>
            {status && (
              <div className="where">
                <MapPin size={13} /> {status.location.name}
              </div>
            )}
          </div>
          <StatusChips />
        </header>
        <DemoBanner />

        {!loaded ? (
          <div className="loading">
            {error ? (
              <Notice tone="critical">
                Can't reach the gateway ({error}). Is <code>python -m neermithran</code> running?
              </Notice>
            ) : (
              "Connecting to the gateway…"
            )}
          </div>
        ) : (
          <Routes>
            <Route path="/" element={<Overview />} />
            <Route path="/nodes" element={<Nodes />} />
            <Route path="/insights" element={<Insights />} />
            <Route path="/network" element={<Network />} />
            <Route path="/activity" element={<Activity />} />
            <Route path="/settings" element={<Settings />} />
            {isAdmin && <Route path="/demo" element={<Demo />} />}
            <Route path="*" element={<Overview />} />
          </Routes>
        )}
      </main>
    </div>
  );
}
