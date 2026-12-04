// Shown on every screen while demo mode drives the hardware, so nobody mistakes it for real data.

import { FlaskConical } from "lucide-react";
import { api, type Lang } from "../api";
import { useAuth } from "../auth";
import { useStore } from "../store";

const BLACKOUT_LABEL: Record<string, string> = {
  cached: "internet off (saved forecast)",
  predicted: "internet off (offline prediction)",
  static: "internet off (no forecast)",
};

export function DemoBanner({ lang = "en" }: { lang?: Lang }) {
  const { demo } = useStore();
  const { isAdmin } = useAuth();
  if (!demo?.active) return null;

  const parts = [demo.label];
  if (demo.speed > 1) parts.push(`×${demo.speed} speed`);
  if (demo.blackout !== "off") parts.push(BLACKOUT_LABEL[demo.blackout]);
  if (demo.tank_pct !== null) parts.push(`tank set to ${demo.tank_pct.toFixed(0)}%`);
  if (demo.node_down) parts.push("field unit failed");

  return (
    <div className="demo-banner" role="status">
      <FlaskConical size={18} aria-hidden />
      <div>
        <strong>{lang === "ta" ? "செயல்விளக்க முறை" : "DEMO MODE"}</strong>
        <span>
          {lang === "ta"
            ? " – இது பயிற்சி நிலை. வானிலையும் மண் ஈரமும் உண்மை அல்ல; மோட்டார் உண்மையானது."
            : ` – ${parts.join(" · ")}. Weather and soil are simulated; the pump is real.`}
        </span>
      </div>
      {isAdmin && (
        <button className="btn small" onClick={() => api.setDemo({ active: false })}>
          End demo
        </button>
      )}
    </div>
  );
}
