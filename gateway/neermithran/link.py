"""Transports that carry NMP frames, and reliable command delivery.

A transport only moves text lines. Today the real node is on a USB cable;
when the LoRa modules arrive, the receiver Nano is on a USB cable too, so the
same SerialTransport handles both.
"""

from __future__ import annotations

import asyncio
import logging
import random
import re
import threading
import time
from dataclasses import dataclass
from typing import Awaitable, Callable, Protocol

import serial
from serial.tools import list_ports

from . import protocol
from .netstats import LinkStats
from .protocol import Frame, ProtocolError, SeqCounter

log = logging.getLogger(__name__)

LineHandler = Callable[["Transport", str], None]



RSSI_LINE = re.compile(r"#\s*RSSI\s+(-?\d+)\s*$")

class Transport(Protocol):
    name: str

    def start(self, loop: asyncio.AbstractEventLoop, on_line: LineHandler) -> None: ...
    def stop(self) -> None: ...
    def send(self, line: str) -> None: ...
    def status(self) -> dict: ...


def available_ports() -> list[dict]:
    return [
        {"device": p.device, "description": p.description or "", "hwid": p.hwid or ""}
        for p in list_ports.comports()
    ]


class SerialTransport:
    """Reads lines from a serial port on a background thread.

    Reconnects automatically if the cable is unplugged. ``port`` can also be
    ``socket://host:port``, for the virtual field in tools/virtual_field.py.
    """

    def __init__(self, port: str, baud: int = 9600) -> None:
        self.name = f"serial:{port}"
        self.port = port
        self.baud = baud
        self._serial: serial.Serial | None = None
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._write_lock = threading.Lock()
        self.connected = False
        # Set by LinkManager; called from the reader thread when the port drops.
        self.on_disconnect: Callable[[], None] | None = None
        self.last_error: str | None = None
        self.lines_in = 0
        self.lines_out = 0

    def start(self, loop: asyncio.AbstractEventLoop, on_line: LineHandler) -> None:
        def deliver(line: str) -> None:
            loop.call_soon_threadsafe(on_line, self, line)

        self._thread = threading.Thread(target=self._run, args=(deliver,), daemon=True)
        self._thread.start()

    def _run(self, deliver: Callable[[str], None]) -> None:
        while not self._stop.is_set():
            try:
                with serial.serial_for_url(self.port, self.baud, timeout=0.5) as ser:
                    self._serial = ser
                    self.connected = True
                    self.last_error = None
                    log.info("serial connected on %s", self.port)
                    buffer = b""
                    while not self._stop.is_set():
                        # One byte first: asking for many at once would wait
                        # the full timeout before handing over a short message.
                        chunk = ser.read(1)
                        if not chunk:
                            continue
                        chunk += ser.read(ser.in_waiting)
                        buffer += chunk
                        while b"\n" in buffer:
                            raw, buffer = buffer.split(b"\n", 1)
                            line = raw.decode("ascii", errors="replace").strip()
                            if line:
                                self.lines_in += 1
                                deliver(line)
                        if len(buffer) > 512:
                            buffer = b""
            except (serial.SerialException, OSError) as exc:
                if self.last_error != str(exc):
                    log.warning("serial %s: %s", self.port, exc)
                self.last_error = str(exc)
            finally:
                self._serial = None
                was_connected = self.connected
                self.connected = False
                if was_connected:
                    log.info("serial disconnected from %s", self.port)
                    if self.on_disconnect:
                        self.on_disconnect()
            self._stop.wait(2.0)

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=3)

    def send(self, line: str) -> None:
        ser = self._serial
        if ser is None:
            raise ConnectionError(f"{self.port} is not connected")
        try:
            with self._write_lock:
                ser.write(line.encode("ascii"))
                ser.flush()
        except (serial.SerialException, OSError) as exc:
            # e.g. a USB-serial driver that stops accepting data: report it
            # like a missing port, so the command fails cleanly or is retried.
            self.last_error = str(exc)
            raise ConnectionError(f"{self.port}: {exc}") from exc
        self.lines_out += 1

    def status(self) -> dict:
        return {
            "name": self.name,
            "kind": "serial",
            "port": self.port,
            "connected": self.connected,
            "last_error": self.last_error,
            "lines_in": self.lines_in,
            "lines_out": self.lines_out,
        }


@dataclass
class _Pending:
    node: str
    future: asyncio.Future


class LinkManager:
    """Routes frames between transports and the gateway.

    Remembers which transport each node was last heard on, and delivers
    CMD/CFG frames reliably (ACK, timeout, retries).

    Over LoRa the radio is half duplex: a node cannot hear a command while
    it is sending its own report. So on a radio transport (one whose
    receiver announced itself as a LoRa receiver) commands go one at a time,
    also to different nodes: while the receiver sends the second one, it could
    not hear the answer to the first. They wait longer for the ACK, avoid the
    moments when any node's next report is due, and retry after a random pause.
    """

    ACK_TIMEOUT_S = 1.5          # USB cable
    RADIO_ACK_TIMEOUT_S = 3.0    # LoRa: command + ACK airtime and node work
    # A command and its answer take about 1 s, and a report is on its way for 0.4 s
    # before it is heard here: don't start a send this close to any node's next report.
    RADIO_GUARD_S = 1.4
    RADIO_SLOT_MAX_S = 4.0       # ... but never wait longer than this for a quiet moment
    LONGEST_EXTRA_S = 5.0        # a soil node adds up to 4.3 s to its interval (firmware config.h)
    RADIO_RETRY_PAUSE_S = (0.2, 0.8)
    # Send to a sleeping node only this soon after its report. It sleeps about 1.9 s
    # after the report is heard here, and a message needs about 0.7 s to reach it.
    SLEEPER_AWAKE_S = 0.5
    SLEEPER_TURN_S = 0.2         # give its radio time to change from sending to hearing
    RETRIES = 3

    def __init__(
        self,
        on_frame: Callable[[Frame, "Transport"], Awaitable[None] | None],
        on_link_down: Callable[[str, list[str]], None] | None = None,
    ) -> None:
        self.on_frame = on_frame
        self.on_link_down = on_link_down
        self.transports: dict[str, Transport] = {}
        self.routes: dict[str, str] = {}
        self.seq = SeqCounter(int(time.time()) & 0xFFFF)
        self._pending: dict[int, _Pending] = {}
        self._loop: asyncio.AbstractEventLoop | None = None
        self.frames_in = 0
        self.frames_bad = 0
        self.log_lines: list[str] = []
        self.radio: set[str] = set()                  # transports that are LoRa receivers
        self.last_heard: dict[str, float] = {}        # node -> monotonic time of its last frame
        self._last_report: dict[str, tuple[float, int]] = {}  # node -> monotonic time and number of its last report
        self._period: dict[str, float] = {}          # node -> measured time between two reports (s)
        self.interval_for: Callable[[str], float | None] = lambda node: None
        self.sleeps: Callable[[str], bool] = lambda node: False  # asleep between its reports?
        self._awaiting: dict[str, list[asyncio.Future]] = {}     # resolved by the node's next frame
        self._node_locks: dict[str, asyncio.Lock] = {}
        self._radio_locks: dict[str, asyncio.Lock] = {}          # per LoRa receiver
        self.stats = LinkStats()
        self.last_radio_node: dict[str, str] = {}     # transport -> node of its last frame
        self._uptime: dict[str, int] = {}             # node -> uptime in its last report (s)
        self.on_rssi: Callable[[str, int], None] | None = None
        self.on_restart: Callable[[str], None] | None = None  # node rebooted (its sequence started over)

    # ---- transports -------------------------------------------------------
    def attach(self, transport: Transport) -> None:
        self._loop = self._loop or asyncio.get_running_loop()
        self.transports[transport.name] = transport
        if hasattr(transport, "on_disconnect"):
            loop = self._loop
            name = transport.name
            transport.on_disconnect = lambda: loop.call_soon_threadsafe(self._transport_down, name)
        transport.start(self._loop, self._handle_line)

    def _transport_down(self, name: str) -> None:
        """A transport lost its device: every node heard on it is unreachable."""
        nodes = [node for node, via in self.routes.items() if via == name]
        if self.on_link_down:
            self.on_link_down(name, nodes)

    def detach(self, name: str) -> None:
        transport = self.transports.pop(name, None)
        if transport:
            transport.stop()
        self.routes = {n: t for n, t in self.routes.items() if t != name}

    def stop(self) -> None:
        for name in list(self.transports):
            self.detach(name)

    def status(self) -> list[dict]:
        return [t.status() | {"radio": t.name in self.radio} for t in self.transports.values()]

    def is_radio(self, node: str) -> bool:
        return self.routes.get(node) in self.radio

    # ---- inbound ------------------------------------------------------------
    def _handle_line(self, transport: Transport, line: str) -> None:
        if not line.lstrip().startswith("$"):
            rssi = RSSI_LINE.match(line)
            if rssi:
                self.radio.add(transport.name)        # also when its start message was missed
                # The receiver's report of the signal strength of the packet
                # it has just passed on.
                node = self.last_radio_node.get(transport.name)
                if node:
                    dbm = int(rssi.group(1))
                    self.stats.on_rssi(node, dbm, time.time())
                    if self.on_rssi:
                        self.on_rssi(node, dbm)
                return
            if "LoRa receiver" in line:
                self.radio.add(transport.name)
            self.log_lines = (self.log_lines + [f"{transport.name}: {line}"])[-50:]
            return
        try:
            frame = protocol.decode(line)
        except ProtocolError as exc:
            self.frames_bad += 1
            log.info("dropped frame from %s: %s (%r)", transport.name, exc, line)
            return
        self.frames_in += 1
        self.routes[frame.node] = transport.name
        self.last_radio_node[transport.name] = frame.node
        self.last_heard[frame.node] = time.monotonic()
        if frame.type == protocol.TEL:
            self._note_report(frame)
        for waiter in self._awaiting.pop(frame.node, []):
            if not waiter.done():
                waiter.set_result(None)
        restarts = self.stats._node(frame.node).restarts
        self.stats.on_frame(frame.node, frame.seq, len(line.strip()) + 1, transport.name, time.time(),
                            restarted=self._just_started(frame))
        if self.stats._node(frame.node).restarts > restarts:
            if frame.type != protocol.TEL:
                self._uptime.pop(frame.node, None)     # or the next report shows the same restart again
            if self.on_restart:
                self.on_restart(frame.node)

        if frame.type == protocol.ACK:
            ref = frame.get_int("REF")
            pending = self._pending.get(ref) if ref is not None else None
            if pending and pending.node == frame.node and not pending.future.done():
                pending.future.set_result(frame)
            else:
                log.info("unmatched ACK from %s REF=%s (late or duplicate)", frame.node, ref)
            return

        result = self.on_frame(frame, transport)
        if asyncio.iscoroutine(result):
            asyncio.ensure_future(result)

    def _just_started(self, frame: Frame) -> bool:
        """True for the first frame heard after the node lost power or reset."""
        if frame.type == protocol.HELLO and frame.seq == 0:
            self._uptime.pop(frame.node, None)
            return self.stats._node(frame.node).last_seq not in (None, 0)
        uptime = frame.get_int("UP")
        if frame.type != protocol.TEL or uptime is None:
            return False
        before = self._uptime.get(frame.node)
        self._uptime[frame.node] = uptime
        return before is not None and uptime < before - 5   # late frames are at most a moment older

    # ---- outbound -----------------------------------------------------------
    def _transport_for(self, node: str) -> Transport:
        name = self.routes.get(node)
        transport = self.transports.get(name) if name else None
        if transport is None:
            raise ConnectionError(f"no route to node {node}")
        return transport

    def send(self, node: str, ftype: str, fields: dict | None = None) -> int:
        """Fire-and-forget frame. Returns the sequence number used."""
        seq = self.seq.next()
        line = protocol.encode(Frame(ftype, node, seq, {k: str(v) for k, v in (fields or {}).items()}))
        self._transport_for(node).send(line)
        return seq

    def _note_report(self, frame: Frame) -> None:
        """Learn a node's real rhythm: a soil node adds its own extra time to the interval."""
        now = time.monotonic()
        interval = self.interval_for(frame.node)
        last = self._last_report.get(frame.node)
        # Only two reports with nothing between them show it; a pump that starts
        # or stops makes the node report early.
        if interval and last and frame.seq == last[1] + 1 and interval - 0.5 <= now - last[0]:
            self._period[frame.node] = now - last[0]
        self._last_report[frame.node] = (now, frame.seq)

    def _report_due_in(self, node: str) -> float | None:
        """Seconds until the node's next report is heard, or None if unknown."""
        interval = self.interval_for(node)
        last = self._last_report.get(node)
        if not interval or last is None:
            return None
        period = self._period.get(node, interval)
        if not interval - 0.5 <= period <= interval + self.LONGEST_EXTRA_S:
            period = interval           # measured before its interval was changed
        since = time.monotonic() - last[0]
        if since > 4 * period:
            return None                 # gone, or its rhythm is no longer known
        return period - since % period

    async def _radio_slot(self, node: str) -> None:
        """Wait for a moment in which no node on this radio is about to report.

        A command sent just before a report would collide with it, whichever
        node the report comes from.
        """
        via = self.routes.get(node)
        latest = time.monotonic() + self.RADIO_SLOT_MAX_S
        while (left := latest - time.monotonic()) > 0:
            due = [d for n, t in self.routes.items() if t == via and (d := self._report_due_in(n)) is not None]
            near = [d for d in due if d < self.RADIO_GUARD_S]
            if not near:
                return
            await asyncio.sleep(min(max(near) + 0.25, left))

    async def wait_awake(self, node: str) -> None:
        """Wait until a sleeping node listens: just after its next report.

        Raises TimeoutError when it misses three reports.
        """
        heard = self.last_heard.get(node)
        if heard is None or time.monotonic() - heard > self.SLEEPER_AWAKE_S:
            waiter = asyncio.get_running_loop().create_future()
            self._awaiting.setdefault(node, []).append(waiter)
            await asyncio.wait_for(waiter, 3.5 * (self.interval_for(node) or 60))
        await asyncio.sleep(self.SLEEPER_TURN_S)

    async def _take_turn(self, node: str, radio: bool) -> asyncio.Lock | None:
        """Wait until the radio is free and the node can hear.

        Returns the radio's lock, held; the caller releases it. A sleeping node
        is waited for without holding it, so others are not kept waiting.
        """
        while True:
            if self.sleeps(node):
                await self.wait_awake(node)
            if not radio:
                return None
            lock = self._radio_locks.setdefault(self.routes.get(node, ""), asyncio.Lock())
            await lock.acquire()
            late = time.monotonic() - self.last_heard.get(node, 0.0) > self.SLEEPER_AWAKE_S + self.SLEEPER_TURN_S + 0.2
            if self.sleeps(node) and late:
                lock.release()      # another command took so long that the node sleeps again
                continue
            try:
                if not self.sleeps(node):
                    await self._radio_slot(node)
            except BaseException:
                lock.release()
                raise
            return lock

    async def request(self, node: str, ftype: str, fields: dict) -> Frame:
        """Send a CMD/CFG and wait for its ACK, retrying the same seq.

        Raises TimeoutError if the node never answers, or CommandRejected if
        it answers OK=0. Commands to one node are sent one at a time.
        """
        lock = self._node_locks.setdefault(node, asyncio.Lock())
        async with lock:
            return await self._request(node, ftype, fields)

    async def _request(self, node: str, ftype: str, fields: dict) -> Frame:
        loop = asyncio.get_running_loop()
        seq = self.seq.next()
        line = protocol.encode(Frame(ftype, node, seq, {k: str(v) for k, v in fields.items()}))
        future: asyncio.Future = loop.create_future()
        self._pending[seq] = _Pending(node, future)
        started = time.monotonic()
        sends = 0
        try:
            for attempt in range(1, self.RETRIES + 1):
                radio = self.is_radio(node)
                if radio and attempt > 1 and not self.sleeps(node):
                    await asyncio.sleep(random.uniform(*self.RADIO_RETRY_PAUSE_S))
                try:
                    turn = await self._take_turn(node, radio)
                except TimeoutError:
                    break  # a sleeping node that does not wake up
                try:
                    if sends == 0 and self.sleeps(node):
                        started = time.monotonic()  # its sleep is not part of the reply time
                    if future.done():
                        break  # a late ACK for an earlier attempt arrived meanwhile
                    try:
                        self._transport_for(node).send(line)
                        sends += 1
                    except ConnectionError as exc:
                        if attempt == self.RETRIES:
                            self.stats.on_command(node, sends, "failed", time.monotonic() - started)
                            raise
                        log.info("send to %s failed (attempt %d): %s", node, attempt, exc)
                        await asyncio.sleep(0.5)
                        continue
                    timeout = self.RADIO_ACK_TIMEOUT_S if radio else self.ACK_TIMEOUT_S
                    try:
                        await asyncio.wait_for(asyncio.shield(future), timeout)
                    except asyncio.TimeoutError:
                        log.info("no ACK from %s for seq %d (attempt %d)", node, seq, attempt)
                        continue
                    break
                finally:
                    if turn:
                        turn.release()
            elapsed = time.monotonic() - started
            if not future.done():
                self.stats.on_command(node, sends, "failed", elapsed)
                raise TimeoutError(f"{node} did not acknowledge {ftype}")
            ack = future.result()
            if ack.fields.get("OK") != "1":
                self.stats.on_command(node, sends, "rejected", elapsed)
                raise CommandRejected(node, ack.fields.get("ERR", "?"))
            self.stats.on_command(node, sends, "confirmed", elapsed)
            return ack
        finally:
            self._pending.pop(seq, None)


class CommandRejected(Exception):
    def __init__(self, node: str, reason: str) -> None:
        super().__init__(f"{node} rejected command: {reason}")
        self.node = node
        self.reason = reason
