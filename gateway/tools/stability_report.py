"""Link stability report for one node over a long test (e.g. a day at 1.8 km).

Reads the gateway's database (read-only, safe while the gateway runs) and
reports, for a time window:

- delivery per hour: reports received vs expected from the report interval;
- outages: stretches with no report for longer than ``--outage`` intervals;
- commands: confirmed vs failed, from the gateway's event log;
- offline/online events.

Received and expected counts come from report timestamps (the database does
not keep sequence numbers), so a node restart or a changed report interval
during the window makes "expected" approximate.

    .venv/Scripts/python.exe tools/stability_report.py --node N01 --since "2026-12-07 08:00" --until "2026-12-07 16:00"
    .venv/Scripts/python.exe tools/stability_report.py --node N01 --hours 8 --out ../docs/range-1800m.md
"""

from __future__ import annotations

import argparse
import sqlite3
import statistics
import sys
import time
from datetime import datetime
from pathlib import Path

DEFAULT_DB = Path(__file__).resolve().parents[2] / "data" / "neermithran.db"


def parse_time(text: str) -> float:
    for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%d %H:%M:%S", "%H:%M"):
        try:
            parsed = datetime.strptime(text, fmt)
        except ValueError:
            continue
        if fmt == "%H:%M":
            today = datetime.now()
            parsed = parsed.replace(year=today.year, month=today.month, day=today.day)
        return parsed.timestamp()
    raise SystemExit(f"cannot read time {text!r}: use 'YYYY-MM-DD HH:MM' or 'HH:MM'")


def clock(ts: float) -> str:
    return time.strftime("%H:%M:%S", time.localtime(ts))


def duration(seconds: float) -> str:
    seconds = round(seconds)
    if seconds < 120:
        return f"{seconds} s"
    if seconds < 7200:
        return f"{seconds / 60:.1f} min"
    return f"{seconds / 3600:.2f} h"


def report(db: Path, node: str, since: float, until: float, outage_intervals: float) -> str:
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    row = con.execute("SELECT report_interval_s, name FROM nodes WHERE id = ?", (node,)).fetchone()
    if row is None:
        raise SystemExit(f"node {node} is not in {db}")
    times = [r[0] for r in con.execute(
        "SELECT ts FROM readings WHERE node_id = ? AND ts >= ? AND ts < ? ORDER BY ts", (node, since, until))]
    gaps = [b - a for a, b in zip(times, times[1:])]
    # The configured interval, or what the node actually did if unknown.
    interval = row[0] or (statistics.median(gaps) if gaps else 5)
    events = con.execute(
        "SELECT ts, level, message FROM events WHERE (node_id = ? OR message LIKE ?) AND ts >= ? AND ts < ? ORDER BY ts",
        (node, f"%{row[1]}%", since, until)).fetchall()
    con.close()

    span = until - since
    expected = span / interval
    out = [f"# Link stability — {node} ({row[1]})", ""]
    out.append(f"Window: {datetime.fromtimestamp(since):%Y-%m-%d %H:%M} – {datetime.fromtimestamp(until):%H:%M} "
               f"({duration(span)}), report interval {interval:g} s.")
    out.append("")
    out.append("| Measure | Result |")
    out.append("|---|---|")
    out.append(f"| Reports received | {len(times)} of ~{expected:.0f} expected = **{100 * len(times) / expected:.1f} %** |"
               if expected else "| Reports received | 0 |")
    if gaps:
        out.append(f"| Gap between reports | median {statistics.median(gaps):.1f} s, longest {duration(max(gaps))} |")

    # Outages: no report for longer than N intervals (also at the window's edges).
    limit = outage_intervals * interval
    marks = [since] + times + [until]
    outages = [(a, b) for a, b in zip(marks, marks[1:]) if b - a > limit]
    down = sum(b - a for a, b in outages)
    out.append(f"| Outages (> {duration(limit)} silent) | {len(outages)}, {duration(down)} in total |")
    out.append(f"| Link up | {100 * (span - down) / span:.1f} % of the time |")

    confirmed = sum(1 for _, _, m in events if "pump ON" in m or "pump OFF" in m)
    failed = sum(1 for _, _, m in events if "did not acknowledge" in m or "command failed" in m)
    if confirmed or failed:
        out.append(f"| Pump events | {confirmed} pump ON/OFF carried out, {failed} commands failed |")
    out.append("")

    out += ["## Per hour", "", "| Hour | Received | Expected | Delivery | Longest gap |", "|---|---|---|---|---|"]
    start = since
    while start < until:
        end = min(start + 3600, until)
        hour = [t for t in times if start <= t < end]
        exp = (end - start) / interval
        edge = [start] + hour + [end]
        longest = max(b - a for a, b in zip(edge, edge[1:]))
        out.append(f"| {clock(start)[:5]}–{clock(end)[:5]} | {len(hour)} | {exp:.0f} | "
                   f"{100 * len(hour) / exp:.1f} % | {duration(longest)} |")
        start = end
    out.append("")

    if outages:
        out += ["## Outages", "", "| From | To | Length |", "|---|---|---|"]
        out += [f"| {clock(a)} | {clock(b)} | {duration(b - a)} |" for a, b in outages[:50]]
        if len(outages) > 50:
            out.append(f"| … | … | {len(outages) - 50} more |")
        out.append("")

    notable = [(ts, lvl, m) for ts, lvl, m in events if lvl != "info" or "online" in m]
    if notable:
        out += ["## Events", ""]
        out += [f"- {clock(ts)} [{lvl}] {m}" for ts, lvl, m in notable[:80]]
        out.append("")
    return "\n".join(out)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--node", default="N01")
    parser.add_argument("--since", help="'YYYY-MM-DD HH:MM' or 'HH:MM' (today)")
    parser.add_argument("--until", help="default: now")
    parser.add_argument("--hours", type=float, help="instead of --since: this many hours back from --until")
    parser.add_argument("--outage", type=float, default=3, help="silent for more than this many report intervals = outage")
    parser.add_argument("--db", type=Path, default=DEFAULT_DB)
    parser.add_argument("--out", type=Path, help="also write the report to this Markdown file")
    args = parser.parse_args()

    until = parse_time(args.until) if args.until else time.time()
    if args.since:
        since = parse_time(args.since)
    elif args.hours:
        since = until - args.hours * 3600
    else:
        sys.exit("give --since or --hours")
    if since >= until:
        sys.exit("--since must be before --until")
    text = report(args.db, args.node, since, until, args.outage)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    print(text)
    if args.out:
        args.out.write_text(text + "\n", encoding="utf-8")
        print(f"\nwritten to {args.out}")


if __name__ == "__main__":
    main()
