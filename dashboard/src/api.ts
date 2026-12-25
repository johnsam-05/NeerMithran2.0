// Types and HTTP helpers for the gateway API.

export type Level = "info" | "warning" | "critical";
export type WeatherSource = "live" | "cached" | "predicted" | "static";

export interface Reading {
  id: number;
  node_id: string;
  ts: number;
  soil_raw: number | null;
  soil_pct: number | null;
  temperature: number | null;
  humidity: number | null;
  distance_cm: number | null;
  tank_pct: number | null;
  pump: number | null;
  pump2: number | null;
  battery_v: number | null;
  battery_pct: number | null;
  faults: number;
}

export interface Node {
  id: string;
  name: string;
  zone_id: string | null;
  zone_name: string | null;
  registered: boolean;
  simulated: boolean;
  online: boolean;
  capabilities: string[];
  /** Asleep between its reports: settings reach it only after the next one. */
  sleeps: boolean;
  firmware: string | null;
  report_interval_s: number | null;
  node_dry_cm: number | null;
  soil_dry_raw: number;
  soil_wet_raw: number;
  tank_height_cm: number | null;
  tank_offset_cm: number;
  tank_min_pct: number;
  first_seen: number;
  last_seen: number | null;
  latest: Reading | null;
}

export interface Adjustment {
  label: string;
  delta: number;
  detail: string;
}

export interface Threshold {
  base: number;
  value: number;
  stop_at: number;
  source: WeatherSource;
  adjustments: Adjustment[];
}

export interface ZoneDecision {
  want_on: boolean | null;
  reason: string;
  level: Level;
  soil_pct: number | null;
  soil_sources: number;
  tank_pct: number | null;
  pump_node: string | null;
  pump_ch: number;
  threshold: Threshold;
  summary: string;
  updated_at: number;
  error: string | null;
}

export interface Zone {
  id: string;
  name: string;
  crop: string;
  crop_label: string;
  base: number;
  base_override: number | null;
  mode: "auto" | "manual";
  pump_on: boolean;
  manual_until: number;
  cooldown_until: number;
  /** The zone only measures: it has no pump. */
  monitor_only: boolean;
  /** Pump chosen in Settings; null = the pump node placed in this zone. */
  pump_node_id: string | null;
  pump_ch: number;
  /** The pump that waters this zone, also while its node is offline. */
  pump_unit: string | null;
  pump_unit_ch: number | null;
  decision: Partial<ZoneDecision>;
  nodes: string[];
}

export interface Day {
  date: string;
  condition: string;
  temp_max: number | null;
  temp_min: number | null;
  rain_mm: number | null;
  rain_prob: number | null;
  et0: number | null;
  wind_max: number | null;
  humidity_mean: number | null;
}

export interface Location {
  name: string;
  latitude: number;
  longitude: number;
}

export interface Weather {
  demo?: boolean;
  source: WeatherSource;
  online: boolean;
  last_error: string | null;
  fetched_at: number | null;
  age_s: number | null;
  location: Location;
  current: { temperature: number; humidity: number; wind: number; condition: string } | null;
  today: Day | null;
  tomorrow: Day | null;
  prediction: (Day & { method: string }) | null;
  days: Day[];
}

export interface StrategyResult {
  water_mm: number;
  water_litres: number;
  pump_hours: number;
  irrigations: number;
  stress_hours: number;
  drained_mm: number;
}

export interface Saving {
  water_mm: number;
  water_litres: number;
  water_pct: number;
  pump_hours: number;
  stress_hours: number;
}

export type Strategy = "timer" | "fixed" | "dynamic";

export interface WaterReport {
  zone: { id: string; name: string; crop: string };
  period: { start: string; end: string; days: number };
  base: number;
  model: { mm_per_pct: number; pump_mm_per_hour: number; stress_below_pct: number; area_m2: number };
  strategies: Record<Strategy, StrategyResult>;
  saved_vs_fixed: Saving;
  saved_vs_timer: Saving;
  monthly: { month: string; rain_mm: number; timer_mm: number; fixed_mm: number; dynamic_mm: number }[];
}

export interface ModelMetrics {
  test_days: number;
  et0_mae: number;
  et0_mae_seasonal: number;
  rain_accuracy: number;
  rain_accuracy_seasonal: number;
}

export interface InsightsStatus {
  history: { first: string | null; last: string | null; days: number };
  downloading: boolean;
  training: boolean;
  last_error: string | null;
  model: null | {
    trained_at: number;
    samples: number;
    history_start: string;
    history_end: string;
    metrics: ModelMetrics;
  };
}

export interface Transport {
  name: string;
  kind: "serial" | "simulator";
  connected: boolean;
  port?: string;
  last_error?: string | null;
  nodes?: string[];
}

export interface LinkSettings {
  serial_port: string;
  simulator: boolean;
}

export interface Status {
  version: string;
  uptime_s: number;
  transports: Transport[];
  link: LinkSettings;
  frames_in: number;
  frames_bad: number;
  internet: boolean;
  location: Location;
}

export interface GatewayEvent {
  id: number;
  ts: number;
  level: Level;
  kind: string;
  node_id: string | null;
  zone_id: string | null;
  message: string;
}

export type Crops = Record<string, { label: string; base: number }>;

export type BlackoutStage = "off" | "cached" | "predicted" | "static";

export interface DemoState {
  active: boolean;
  scenario: string;
  label: string;
  temp_max: number;
  temp_min: number;
  humidity: number;
  rain_today: number;
  rain_tomorrow: number;
  rain_prob: number;
  rain_now: number;
  condition: string;
  blackout: BlackoutStage;
  tank_pct: number | null;
  node_down: boolean;
  speed: number;
  soil: Record<string, number>;
  started_at: number | null;
  et0: number;
  zones: { id: string; name: string; soil: number }[];
  scenarios: { id: string; label: string; summary: string }[];
  speeds: number[];
}

export type DemoChange = Partial<{
  active: boolean;
  scenario: string;
  temp_max: number;
  humidity: number;
  rain_tomorrow: number;
  rain_prob: number;
  rain_now: number;
  blackout: BlackoutStage;
  tank_pct: number;
  tank_real: boolean;
  node_down: boolean;
  speed: number;
  soil: Record<string, number>;
}>;

export interface NodeLinkStats {
  node_id: string;
  name: string;
  simulated: boolean;
  online: boolean;
  via: string;
  report_interval_s: number | null;
  first_heard: number;
  last_heard: number;
  received: number;
  missed: number;
  duplicates: number;
  restarts: number;
  delivery_pct: number | null;
  hour_received: number;
  hour_missed: number;
  hour_delivery_pct: number | null;
  avg_frame_bytes: number | null;
  commands: number;
  confirmed: number;
  rejected: number;
  failed: number;
  retries: number;
  confirm_ms_median: number | null;
  confirm_ms_max: number | null;
  rssi_dbm: number | null;
  rssi_avg_dbm: number | null;
}

export interface NetworkHealth {
  since: number | null;
  nodes: NodeLinkStats[];
  frames_in: number;
  frames_bad: number;
  avg_frame_bytes: number | null;
}

export interface PlanInputs {
  sf: number;
  bw_khz: number;
  cr: number;
  payload_bytes: number;
  interval_s: number;
  nodes: number;
}

export interface NetworkPlan {
  inputs: PlanInputs;
  bit_rate_bps: number;
  airtime_ms: number;
  node_busy_pct: number;
  channel_load_pct: number;
  delivery_pct: number;
  max_nodes: Record<"99" | "95" | "90", number>;
  curve: { nodes: number; delivery_pct: number }[];
}

export interface Overview {
  status: Status;
  weather: Weather;
  zones: Zone[];
  nodes: Node[];
  events: GatewayEvent[];
  crops: Crops;
  demo: DemoState;
}

export type Role = "admin" | "user";
export type Mode = "simple" | "advanced";
export type Lang = "en" | "ta";

export interface User {
  username: string;
  display_name: string;
  role: Role;
  prefs: { mode: Mode; lang: Lang };
  created_at: number;
}

export interface AuthStatus {
  setup_needed: boolean;
  user: User | null;
}

export interface TelegramChat {
  chat_id: number;
  username: string;
  name: string | null;
  alerts: boolean;
  linked_at: number;
}

export interface TelegramSettings {
  enabled: boolean;
  has_token: boolean;
  token_hint: string | null;
  running: boolean;
  connected: boolean;
  bot_username: string | null;
  last_error: string | null;
  ai: {
    enabled: boolean;
    has_key: boolean;
    key_hint: string | null;
    uses_env_key: boolean;
    sdk_installed: boolean;
    model: string;
  };
  chats: TelegramChat[];
}

export interface MyTelegram {
  enabled: boolean;
  connected: boolean;
  bot_username: string | null;
  chats: TelegramChat[];
}

export class ApiError extends Error {
  constructor(message: string, readonly status = 0) {
    super(message);
  }
}

/** Fired when the gateway says the session is gone, so the app can show the login screen. */
export const UNAUTHORIZED_EVENT = "nm:unauthorized";

async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
  const res = await fetch(path, {
    method,
    headers: body === undefined ? undefined : { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (!res.ok) {
    let message = `${res.status} ${res.statusText}`;
    try {
      const data = await res.json();
      if (typeof data.detail === "string") message = data.detail;
      else if (Array.isArray(data.detail)) message = data.detail.map((d: { msg: string }) => d.msg).join(", ");
    } catch {
      /* not JSON */
    }
    if (res.status === 401 && !path.startsWith("/api/auth/")) window.dispatchEvent(new Event(UNAUTHORIZED_EVENT));
    throw new ApiError(message, res.status);
  }
  if (res.status === 204 || res.status === 202) return undefined as T;
  return res.json() as Promise<T>;
}

export interface RangeSession {
  id: number;
  node_id: string;
  started: number;
  stopped: number | null;
  home_lat: number;
  home_lon: number;
  packets: number;
  fixes: number;
}

export interface RangeOverview {
  live: { active: boolean; session: number | null; link: string; distance_m: number | null; farthest_heard_m: number | null; last_dbm: number | null; packets: number };
  link: string | null;
  sessions: RangeSession[];
}

export interface RangePoints {
  session: RangeSession;
  packets: { ts: number; seq: number | null; dbm: number | null; distance_m: number | null }[];
  track: { ts: number; distance_m: number | null; heard: boolean }[];
}

export const api = {
  overview: () => request<Overview>("GET", "/api/overview"),
  readings: (nodeId: string, hours: number) =>
    request<Reading[]>("GET", `/api/nodes/${encodeURIComponent(nodeId)}/readings?hours=${hours}`),
  updateNode: (nodeId: string, changes: Partial<Node> & { registered?: boolean }) =>
    request<Node>("PATCH", `/api/nodes/${encodeURIComponent(nodeId)}`, changes),
  deleteNode: (nodeId: string) => request<void>("DELETE", `/api/nodes/${encodeURIComponent(nodeId)}`),
  calibrate: (nodeId: string, point: "dry" | "wet") =>
    request<Node>("POST", `/api/nodes/${encodeURIComponent(nodeId)}/calibrate`, { point }),
  ping: (nodeId: string) => request<void>("POST", `/api/nodes/${encodeURIComponent(nodeId)}/ping`),
  createZone: (zone: { id: string; name: string; crop: string }) => request<Zone>("POST", "/api/zones", zone),
  updateZone: (zoneId: string, changes: Record<string, unknown>) =>
    request<Zone>("PATCH", `/api/zones/${encodeURIComponent(zoneId)}`, changes),
  deleteZone: (zoneId: string) => request<void>("DELETE", `/api/zones/${encodeURIComponent(zoneId)}`),
  pump: (zoneId: string, on: boolean, minutes = 5) =>
    request<Zone>("POST", `/api/zones/${encodeURIComponent(zoneId)}/pump`, { on, minutes }),
  refreshWeather: () => request<Weather>("POST", "/api/weather/refresh"),
  geocode: (q: string) => request<Location[]>("GET", `/api/geocode?q=${encodeURIComponent(q)}`),
  setLocation: (loc: Location) => request<Location>("PUT", "/api/settings/location", loc),
  setLink: (link: LinkSettings) => request<LinkSettings>("PUT", "/api/settings/link", link),
  serialPorts: () => request<{ device: string; description: string }[]>("GET", "/api/serial-ports"),
  events: (limit = 200) => request<GatewayEvent[]>("GET", `/api/events?limit=${limit}`),
  authStatus: () => request<AuthStatus>("GET", "/api/auth/status"),
  login: (username: string, password: string) => request<User>("POST", "/api/auth/login", { username, password }),
  setup: (body: { username: string; password: string; display_name: string }) =>
    request<User>("POST", "/api/auth/setup", body),
  logout: () => request<void>("POST", "/api/auth/logout"),
  changePassword: (current: string, next: string) =>
    request<void>("PUT", "/api/auth/password", { current, new: next }),
  setPrefs: (prefs: Partial<User["prefs"]>) => request<User>("PUT", "/api/auth/prefs", prefs),
  users: () => request<User[]>("GET", "/api/users"),
  createUser: (body: { username: string; password: string; display_name: string; role: Role }) =>
    request<User>("POST", "/api/users", body),
  deleteUser: (username: string) => request<void>("DELETE", `/api/users/${encodeURIComponent(username)}`),
  resetPassword: (username: string, password: string) =>
    request<void>("PUT", `/api/users/${encodeURIComponent(username)}/password`, { password }),
  setRole: (username: string, role: Role) =>
    request<User>("PUT", `/api/users/${encodeURIComponent(username)}/role`, { role }),
  telegram: () => request<TelegramSettings>("GET", "/api/telegram"),
  setTelegram: (changes: { token?: string; enabled?: boolean; ai_key?: string; ai_enabled?: boolean }) =>
    request<TelegramSettings>("PUT", "/api/telegram", changes),
  myTelegram: () => request<MyTelegram>("GET", "/api/telegram/me"),
  telegramLinkCode: () =>
    request<{ code: string; expires_in: number; bot_username: string | null }>("POST", "/api/telegram/link-code"),
  unlinkTelegram: (chatId: number) => request<void>("DELETE", `/api/telegram/chats/${chatId}`),
  demo: () => request<DemoState>("GET", "/api/demo"),
  setDemo: (changes: DemoChange) => request<DemoState>("PUT", "/api/demo", changes),
  insightsStatus: () => request<InsightsStatus>("GET", "/api/insights/status"),
  updateInsights: () => request<InsightsStatus>("POST", "/api/insights/update"),
  network: () => request<NetworkHealth>("GET", "/api/network"),
  rangeTests: () => request<RangeOverview>("GET", "/api/range"),
  rangeTest: (id: number) => request<RangePoints>("GET", `/api/range/${id}`),
  resetNetwork: () => request<void>("POST", "/api/network/reset"),
  networkPlan: (p: { sf: number; bw: number; payload: number; interval: number; nodes: number }) =>
    request<NetworkPlan>(
      "GET",
      `/api/network/plan?sf=${p.sf}&bw=${p.bw}&payload=${p.payload}&interval=${p.interval}&nodes=${p.nodes}`,
    ),
  waterReport: (zone: string, months: number, acres: number) =>
    request<WaterReport>("GET", `/api/insights/water?zone=${encodeURIComponent(zone)}&months=${months}&acres=${acres}`),
};
