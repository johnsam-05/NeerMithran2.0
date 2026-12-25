"""Link quality per node, measured from the traffic the gateway already sees.

- **Delivery rate**: every frame a node sends carries its own sequence
  number, counting up by one. A jump from 41 to 44 means 42 and 43 never
  arrived (unless they turn up late, which is then corrected). A large
  backwards jump means the node restarted (its counter starts again at 0),
  which is counted separately, not as loss. Soon after a start the counter is
  still small, so a new HELLO 0 or a smaller uptime shows a restart as well.
- **Command confirm time**: from sending a pump/settings command until the
  node's acknowledgement arrives, retries included.

Over the USB cable nearly everything arrives; over LoRa these are the numbers
that show how well the radio link works in the field.
"""

from __future__ import annotations

import statistics
from collections import deque
from dataclasses import dataclass, field

WINDOW_S = 3600            # "last hour" figures
RESTART_GAP = 1000         # a jump this large is a restart, not lost frames
LATE_WINDOW = 16           # a step back this small is a late frame, not a restart
SEQ_MOD = 0x10000
KEEP_CONFIRMS = 50
KEEP_RSSI = 12             # signal strength: average of the last ~minute at 5 s reports


@dataclass
class NodeLink:
    node_id: str
    via: str = ""
    first_heard: float = 0.0
    last_heard: float = 0.0
    last_seq: int | None = None
    received: int = 0
    missed: int = 0
    duplicates: int = 0
    restarts: int = 0
    bytes_total: int = 0
    recent: deque = field(default_factory=deque)  # (ts, frames missed just before this one)
    commands: int = 0
    confirmed: int = 0
    rejected: int = 0
    failed: int = 0
    retries: int = 0
    confirm_ms: deque = field(default_factory=lambda: deque(maxlen=KEEP_CONFIRMS))
    rssi: deque = field(default_factory=lambda: deque(maxlen=KEEP_RSSI))  # (ts, dBm)


def _pct(received: int, missed: int) -> float | None:
    total = received + missed
    return round(received / total * 100, 2) if total else None


class LinkStats:
    def __init__(self) -> None:
        self.nodes: dict[str, NodeLink] = {}
        self.since: float | None = None

    def _node(self, node_id: str) -> NodeLink:
        return self.nodes.setdefault(node_id, NodeLink(node_id))

    def on_frame(self, node_id: str, seq: int, length: int, via: str, now: float, restarted: bool = False) -> None:
        """``restarted``: the frame itself shows that the node has just started."""
        if self.since is None:
            self.since = now
        link = self._node(node_id)
        if not link.received:
            link.first_heard = now
        link.via = via
        link.last_heard = now
        gap_missed = 0
        if restarted and link.last_seq is not None:
            link.restarts += 1
        elif link.last_seq is not None:
            gap = (seq - link.last_seq) % SEQ_MOD
            if gap == 0:
                link.duplicates += 1
                return
            if gap >= SEQ_MOD - LATE_WINDOW:
                # A frame that arrives late, after a newer one: it was counted
                # as missed when the newer one came, so take that back.
                link.received += 1
                link.bytes_total += length
                if link.missed:
                    link.missed -= 1
                    self._unmiss_recent(link)
                link.recent.append((now, 0))
                return
            if gap > RESTART_GAP:
                link.restarts += 1
            else:
                gap_missed = gap - 1
        link.last_seq = seq
        link.received += 1
        link.missed += gap_missed
        link.bytes_total += length
        link.recent.append((now, gap_missed))
        self._trim(link, now)

    def on_command(self, node_id: str, attempts: int, outcome: str, elapsed_s: float) -> None:
        """``outcome``: confirmed | rejected | failed."""
        link = self._node(node_id)
        link.commands += 1
        link.retries += max(0, attempts - 1)
        if outcome == "failed":
            link.failed += 1
            return
        # A rejection is still a delivered command: the node answered.
        link.confirm_ms.append(elapsed_s * 1000)
        if outcome == "rejected":
            link.rejected += 1
        else:
            link.confirmed += 1

    @staticmethod
    def _unmiss_recent(link: NodeLink) -> None:
        for i in range(len(link.recent) - 1, -1, -1):
            ts, missed = link.recent[i]
            if missed:
                link.recent[i] = (ts, missed - 1)
                return

    @staticmethod
    def _trim(link: NodeLink, now: float) -> None:
        while link.recent and now - link.recent[0][0] > WINDOW_S:
            link.recent.popleft()

    def on_rssi(self, node_id: str, dbm: int, now: float) -> None:
        self._node(node_id).rssi.append((now, dbm))

    def reset(self) -> None:
        self.nodes.clear()
        self.since = None

    def node_view(self, link: NodeLink, now: float) -> dict:
        self._trim(link, now)
        recent_received = len(link.recent)
        recent_missed = sum(m for _, m in link.recent)
        confirms = sorted(link.confirm_ms)
        return {
            "node_id": link.node_id,
            "via": link.via,
            "first_heard": link.first_heard,
            "last_heard": link.last_heard,
            "received": link.received,
            "missed": link.missed,
            "duplicates": link.duplicates,
            "restarts": link.restarts,
            "delivery_pct": _pct(link.received, link.missed),
            "hour_received": recent_received,
            "hour_missed": recent_missed,
            "hour_delivery_pct": _pct(recent_received, recent_missed),
            "avg_frame_bytes": round(link.bytes_total / link.received, 1) if link.received else None,
            "commands": link.commands,
            "confirmed": link.confirmed,
            "rejected": link.rejected,
            "failed": link.failed,
            "retries": link.retries,
            "confirm_ms_median": round(statistics.median(confirms), 1) if confirms else None,
            "confirm_ms_max": round(confirms[-1], 1) if confirms else None,
            "rssi_dbm": link.rssi[-1][1] if link.rssi else None,
            "rssi_avg_dbm": round(statistics.mean(d for _, d in link.rssi), 1) if link.rssi else None,
        }

    def view(self, now: float) -> list[dict]:
        return [self.node_view(link, now) for link in self.nodes.values()]

    def avg_frame_bytes(self) -> float | None:
        total = sum(link.bytes_total for link in self.nodes.values())
        count = sum(link.received for link in self.nodes.values())
        return total / count if count else None
