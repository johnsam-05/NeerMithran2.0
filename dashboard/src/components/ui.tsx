import { AlertTriangle, BatteryFull, BatteryMedium, BatteryWarning, CheckCircle2, Info, OctagonAlert } from "lucide-react";
import type { ReactNode } from "react";
import type { Level } from "../api";

export type Tone = Level | "good";

const ICONS = { info: Info, good: CheckCircle2, warning: AlertTriangle, critical: OctagonAlert };

/** Status is never shown by colour alone: icon + text + colour. */
export function StatusIcon({ tone, size = 16 }: { tone: Tone; size?: number }) {
  const Icon = ICONS[tone];
  return <Icon size={size} className={`status-text ${tone}`} aria-label={tone} />;
}

export function Notice({ tone, children }: { tone: Level; children: ReactNode }) {
  return (
    <div className={`notice ${tone}`} role={tone === "critical" ? "alert" : "status"}>
      <StatusIcon tone={tone} />
      <div>{children}</div>
    </div>
  );
}

export function Chip({ tone, pulse, children }: { tone?: "good" | "warning" | "critical"; pulse?: boolean; children: ReactNode }) {
  return (
    <span className="chip">
      <span className={`dot ${tone ?? ""} ${pulse ? "pulse" : ""}`} />
      {children}
    </span>
  );
}

export function OnlineDot({ online }: { online: boolean }) {
  return (
    <span className="row" style={{ gap: 6, flexWrap: "nowrap" }}>
      <span className={`dot ${online ? "good" : "critical"}`} />
      <span className="small">{online ? "Online" : "Offline"}</span>
    </span>
  );
}

export function Segmented<T extends string>({
  value,
  options,
  onChange,
  label,
}: {
  value: T;
  options: { value: T; label: string }[];
  onChange: (value: T) => void;
  label: string;
}) {
  return (
    <div className="segmented" role="radiogroup" aria-label={label}>
      {options.map((o) => (
        <button
          key={o.value}
          type="button"
          role="radio"
          aria-checked={value === o.value}
          className={value === o.value ? "on" : ""}
          onClick={() => onChange(o.value)}
        >
          {o.label}
        </button>
      ))}
    </div>
  );
}

/** Charge left as icon + number; the colour only repeats what the number says. */
export function Battery({ pct }: { pct: number }) {
  const [Icon, tone] = pct < 20 ? [BatteryWarning, "critical"] : pct < 50 ? [BatteryMedium, "warning"] : [BatteryFull, "good"];
  return (
    <span className={`status-text ${tone} tabular`} style={{ display: "inline-flex", alignItems: "center", gap: 5 }} aria-label={`Battery about ${pct.toFixed(0)} percent`}>
      <Icon size={16} aria-hidden /> {pct.toFixed(0)}%
    </span>
  );
}
