"""tools/stability_report.py on a small made-up day."""

import importlib.util
from pathlib import Path

from neermithran.db import Database

spec = importlib.util.spec_from_file_location(
    "stability_report", Path(__file__).resolve().parents[1] / "tools" / "stability_report.py")
stability_report = importlib.util.module_from_spec(spec)
spec.loader.exec_module(stability_report)


def test_report_counts_delivery_and_outages(tmp_path):
    db = Database(tmp_path / "nm.db")
    db.create_node("N01")
    db.update_node("N01", report_interval_s=5)
    t0 = 1_800_000_000.0
    # Two hours at 5 s; 10 minutes of silence in the second hour, and every
    # 10th report lost in the first hour.
    for i in range(1440):
        ts = t0 + i * 5
        if i < 720 and i % 10 == 9:
            continue
        if 720 + 60 <= i < 720 + 180:
            continue
        db.add_reading({"node_id": "N01", "ts": ts, "soil_raw": 500})
    db.close()

    text = stability_report.report(tmp_path / "nm.db", "N01", t0, t0 + 7200, 3)
    assert "| Reports received | 1248 of ~1440 expected = **86.7 %** |" in text
    assert "| 648 | 720 | 90.0 % |" in text          # first hour
    assert "| 600 | 720 | 83.3 % |" in text          # second hour
    assert "| Outages (> 15 s silent) | 1, 10.1 min in total |" in text
