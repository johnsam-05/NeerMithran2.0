import asyncio
import time

import pytest

from neermithran import protocol
from neermithran.link import CommandRejected, LinkManager
from neermithran.protocol import Frame
from neermithran.simulator import SimulatedField, SimulatorTransport


class FakeTransport:
    """Records sent lines; the test decides what (if anything) comes back."""

    name = "fake"

    def __init__(self):
        self.sent: list[str] = []
        self.on_line = None
        self.reply = None

    def start(self, loop, on_line):
        self.on_line = on_line

    def stop(self):
        pass

    def send(self, line):
        self.sent.append(line)
        if self.reply:
            frame = protocol.decode(line)
            reply = self.reply(frame)
            if reply:
                asyncio.get_running_loop().call_soon(self.on_line, self, protocol.encode(reply))

    def status(self):
        return {"name": self.name}


def run(coro):
    return asyncio.run(coro)


def test_inbound_frames_are_routed_and_logs_kept():
    received = []

    async def scenario():
        link = LinkManager(lambda frame, t: received.append(frame))
        fake = FakeTransport()
        link.attach(fake)
        fake.on_line(fake, "# booting")
        fake.on_line(fake, protocol.encode(Frame("TEL", "N01", 1, {"SR": "600"})))
        fake.on_line(fake, "$TEL,N01,2*00")  # bad checksum
        return link

    link = run(scenario())
    assert [f.type for f in received] == ["TEL"]
    assert link.routes == {"N01": "fake"}
    assert link.frames_bad == 1
    assert link.log_lines == ["fake: # booting"]


def test_request_retries_until_ack():
    async def scenario():
        link = LinkManager(lambda f, t: None)
        link.ACK_TIMEOUT_S = 0.05
        fake = FakeTransport()
        link.attach(fake)
        link.routes["N01"] = "fake"
        attempts = {"n": 0}

        def reply(frame):
            attempts["n"] += 1
            if attempts["n"] < 3:
                return None  # lost on air
            return Frame("ACK", "N01", 9, {"REF": str(frame.seq), "OK": "1"})

        fake.reply = reply
        await link.request("N01", "CMD", {"PUMP": 1, "DUR": 60})
        return fake.sent

    sent = run(scenario())
    assert len(sent) == 3
    assert len(set(sent)) == 1  # same seq on every retry


def test_request_times_out():
    async def scenario():
        link = LinkManager(lambda f, t: None)
        link.ACK_TIMEOUT_S = 0.02
        fake = FakeTransport()
        link.attach(fake)
        link.routes["N01"] = "fake"
        await link.request("N01", "CMD", {"PUMP": 0})

    with pytest.raises(TimeoutError):
        run(scenario())


def test_request_without_route_fails():
    async def scenario():
        await LinkManager(lambda f, t: None).request("N09", "CMD", {"PUMP": 0})

    with pytest.raises(ConnectionError):
        run(scenario())


def test_simulator_pump_lease_and_rejection():
    async def scenario():
        frames = []
        link = LinkManager(lambda frame, t: frames.append(frame))
        sim = SimulatorTransport()
        link.attach(sim)
        await asyncio.sleep(0.01)  # HELLO frames
        await link.request("SIM-W1", "CMD", {"PUMP": 1, "DUR": 30})
        assert sim.field.pump_on == {1: True, 2: False}
        await link.request("SIM-W1", "CMD", {"PUMP2": 1, "DUR": 30})
        assert sim.field.pump_on == {1: True, 2: True}
        await link.request("SIM-W1", "CMD", {"PUMP": 0})
        assert sim.field.pump_on == {1: False, 2: True}
        with pytest.raises(CommandRejected) as rejected:
            await link.request("SIM-L1", "CMD", {"PUMP": 1, "DUR": 30})
        sim.stop()
        return frames, rejected.value.reason

    frames, reason = run(scenario())
    assert {f.node for f in frames if f.type == "HELLO"} == {"SIM-L1", "SIM-L2", "SIM-L3", "SIM-W1"}
    assert reason == "CAP"


def test_simulated_field_dries_and_waters():
    field = SimulatedField()
    start = field.land[0].soil_pct
    field.step()
    assert field.land[0].soil_pct < start
    field.pump_on[1], field.lease_end[1] = True, float("inf")
    before = [n.soil_pct for n in field.land]
    field.step()
    after = [n.soil_pct for n in field.land]
    assert after[0] > before[0]                              # pump 1 waters field 1 only
    assert after[1] < before[1] and after[2] < before[2]


def test_simulator_resumes_from_last_readings():
    sim = SimulatorTransport({"SIM-L1": {"soil_pct": 71.5}, "SIM-W1": {"tank_pct": 22.0}})
    assert sim.field.land[0].soil_pct == 71.5
    assert sim.field.land[1].soil_pct == 44.0  # no stored reading: default
    assert sim.field.tank_pct == 22.0


def test_unplugged_link_reports_its_nodes():
    down = []

    class UnpluggableTransport(FakeTransport):
        on_disconnect = None

    async def scenario():
        link = LinkManager(lambda frame, t: None, lambda name, nodes: down.append((name, nodes)))
        fake = UnpluggableTransport()
        link.attach(fake)
        fake.on_line(fake, protocol.encode(Frame("TEL", "N01", 1, {"SR": "600"})))
        fake.on_disconnect()  # called from the reader thread in real life
        await asyncio.sleep(0)

    run(scenario())
    assert down == [("fake", ["N01"])]


def test_commands_to_one_node_go_one_at_a_time():
    async def scenario():
        link = LinkManager(lambda f, t: None)
        fake = FakeTransport()
        link.attach(fake)
        link.routes["N01"] = "fake"
        in_flight = {"now": 0, "max": 0}

        def reply(frame):
            in_flight["now"] += 1
            in_flight["max"] = max(in_flight["max"], in_flight["now"])

            def ack():
                in_flight["now"] -= 1
                fake.on_line(fake, protocol.encode(Frame("ACK", "N01", 1, {"REF": str(frame.seq), "OK": "1"})))

            asyncio.get_running_loop().call_later(0.02, ack)
            return None

        fake.reply = reply
        await asyncio.gather(*(link.request("N01", "CFG", {"INT": i}) for i in (5, 6, 7)))
        return in_flight["max"], len(fake.sent)

    most, sent = run(scenario())
    assert most == 1
    assert sent == 3


def test_lora_receiver_banner_marks_transport_as_radio():
    async def scenario():
        link = LinkManager(lambda f, t: None)
        fake = FakeTransport()
        link.attach(fake)
        fake.on_line(fake, "# NeerMithran LoRa receiver ready, 866.125 MHz")
        fake.on_line(fake, protocol.encode(Frame("TEL", "N01", 1, {"SR": "600"})))
        return link

    link = run(scenario())
    assert link.is_radio("N01")
    assert link.status()[0]["radio"] is True


def test_radio_command_waits_out_the_nodes_next_report():
    async def scenario():
        link = LinkManager(lambda f, t: None)
        link.RADIO_GUARD_S = 0.3
        link.RADIO_RETRY_PAUSE_S = (0.0, 0.0)
        fake = FakeTransport()
        link.attach(fake)
        link.radio.add("fake")
        link.interval_for = lambda node: 1.0
        link.routes["N01"] = "fake"
        loop = asyncio.get_running_loop()
        # Last report heard 0.85 s ago: the next one is due in 0.15 s.
        link._last_report["N01"] = (time.monotonic() - 0.85, 1)
        fake.reply = lambda frame: Frame("ACK", "N01", 2, {"REF": str(frame.seq), "OK": "1"})
        start = loop.time()
        await link.request("N01", "CMD", {"PUMP": 0})
        return loop.time() - start

    waited = run(scenario())
    assert 0.35 <= waited < 1.0  # held back until just after the report


def test_radio_command_waits_out_the_reports_of_other_nodes():
    """Three tries in a row met another node's report, so a setting was not taken."""
    async def scenario(ages):
        link = LinkManager(lambda f, t: None)
        link.RADIO_GUARD_S, link.RADIO_SLOT_MAX_S = 0.3, 0.6
        fake = FakeTransport()
        link.attach(fake)
        link.radio.add("fake")
        link.interval_for = lambda node: 1.0
        for node, age in ages.items():
            link.routes[node] = "fake"
            link._last_report[node] = (time.monotonic() - age, 1)
        fake.reply = lambda frame: Frame("ACK", "N01", 2, {"REF": str(frame.seq), "OK": "1"})
        start = time.monotonic()
        await link.request("N01", "CMD", {"PUMP": 0})
        return time.monotonic() - start

    assert run(scenario({"N01": 0.2, "N02": 0.3})) < 0.1            # nobody is about to send
    assert 0.35 <= run(scenario({"N01": 0.2, "N02": 0.85})) < 0.6   # N02 is
    assert run(scenario({"N01": 0.2, "N02": 4.85})) < 0.1           # N02 has been silent for long
    crowd = {"N01": 0.2, "N02": 0.8, "N03": 0.45, "N04": 0.1}
    assert run(scenario(crowd)) < 0.9                               # never held back for ever


def test_the_real_time_between_reports_is_learned():
    """A soil node adds its own extra time (1.9 to 4.3 s) to the interval."""
    link = LinkManager(lambda f, t: None)
    interval = 5
    link.interval_for = lambda node: interval
    link._note_report(Frame("TEL", "N01", 7, {}))

    def ago(seconds, seq):
        link._last_report["N01"] = (time.monotonic() - seconds, seq)

    assert 4.9 < link._report_due_in("N01") <= 5
    ago(6.9, 7)
    link._note_report(Frame("TEL", "N01", 8, {}))
    assert 6.8 < link._report_due_in("N01") <= 6.95
    ago(13.8, 8)
    link._note_report(Frame("TEL", "N01", 10, {}))       # one was lost: says nothing about the rhythm
    ago(1.0, 10)
    link._note_report(Frame("TEL", "N01", 11, {}))       # early, because a pump was switched
    assert 6.8 < link._report_due_in("N01") <= 6.95
    interval = 20                                        # new setting: the old rhythm is void
    assert 19 < link._report_due_in("N01") <= 20


def test_late_ack_during_retry_pause_is_accepted():
    async def scenario():
        link = LinkManager(lambda f, t: None)
        link.RADIO_ACK_TIMEOUT_S = 0.05
        link.RADIO_RETRY_PAUSE_S = (0.1, 0.1)
        fake = FakeTransport()
        link.attach(fake)
        link.radio.add("fake")
        link.routes["N01"] = "fake"

        def reply(frame):
            # The ACK arrives after the timeout, while the gateway pauses.
            asyncio.get_running_loop().call_later(
                0.08, fake.on_line, fake,
                protocol.encode(Frame("ACK", "N01", 3, {"REF": str(frame.seq), "OK": "1"})))
            return None

        fake.reply = reply
        await link.request("N01", "CMD", {"PUMP": 0})
        return len(fake.sent)

    assert run(scenario()) == 1


def test_a_failed_write_is_retried():
    async def scenario():
        link = LinkManager(lambda f, t: None)
        link.ACK_TIMEOUT_S = 0.05
        fake = FakeTransport()
        link.attach(fake)
        link.routes["N01"] = "fake"
        calls = {"n": 0}
        real_send = fake.send

        def flaky_send(line):
            calls["n"] += 1
            if calls["n"] == 1:
                raise ConnectionError("write timeout")
            real_send(line)

        fake.send = flaky_send
        fake.reply = lambda frame: Frame("ACK", "N01", 4, {"REF": str(frame.seq), "OK": "1"})
        await link.request("N01", "CMD", {"PUMP": 0})
        return calls["n"]

    assert run(scenario()) == 2


def test_rssi_line_is_credited_to_the_node_just_heard():
    seen = []

    async def scenario():
        link = LinkManager(lambda frame, t: None)
        link.on_rssi = lambda node, dbm: seen.append((node, dbm))
        fake = FakeTransport()
        link.attach(fake)
        fake.on_line(fake, "# RSSI -60")          # before any frame: nobody to credit
        fake.on_line(fake, protocol.encode(Frame("TEL", "N01", 1, {"SR": "600"})))
        fake.on_line(fake, "# RSSI -87")
        fake.on_line(fake, protocol.encode(Frame("TEL", "N01", 2, {"SR": "600"})))
        fake.on_line(fake, "# RSSI -93")
        return link

    link = run(scenario())
    assert seen == [("N01", -87), ("N01", -93)]
    view = link.stats.view(0)[0]
    assert view["rssi_dbm"] == -93
    assert view["rssi_avg_dbm"] == -90
    assert link.log_lines == []                  # RSSI lines don't flood the log


def test_node_restart_is_reported_once():
    restarted = []

    async def scenario():
        link = LinkManager(lambda frame, t: None)
        link.on_restart = restarted.append
        fake = FakeTransport()
        link.attach(fake)
        for seq in (300, 301, 302):                 # running normally
            fake.on_line(fake, protocol.encode(Frame("TEL", "N01", seq, {"SR": "600"})))
        fake.on_line(fake, protocol.encode(Frame("HELLO", "N01", 0, {"FW": "1"})))   # power came back
        fake.on_line(fake, protocol.encode(Frame("TEL", "N01", 1, {"SR": "600"})))
        fake.on_line(fake, protocol.encode(Frame("TEL", "N01", 4, {"SR": "600"})))   # lost frames, not a restart

    run(scenario())
    assert restarted == ["N01"]


def sleeper(link, interval=1.0):
    """A fake radio with a node that sleeps between its reports."""
    fake = FakeTransport()
    link.attach(fake)
    link.radio.add("fake")
    link.routes["N02"] = "fake"
    link.interval_for = lambda node: interval
    link.sleeps = lambda node: True
    link.SLEEPER_TURN_S = 0.01
    link.RADIO_ACK_TIMEOUT_S = 0.05
    return fake


def report(fake, seq=5):
    fake.on_line(fake, protocol.encode(Frame("TEL", "N02", seq, {"SR": "600", "F": "0"})))


def test_settings_for_a_sleeping_node_wait_for_its_report():
    async def scenario():
        link = LinkManager(lambda f, t: None)
        fake = sleeper(link)
        fake.reply = lambda frame: Frame("ACK", "N02", 6, {"REF": str(frame.seq), "OK": "1"})
        task = asyncio.ensure_future(link.request("N02", "CFG", {"INT": 10}))
        await asyncio.sleep(0.15)
        assert fake.sent == []  # it would not hear it
        report(fake)
        await asyncio.wait_for(task, 0.5)
        return len(fake.sent)

    assert run(scenario()) == 1


def test_a_sleeping_node_is_asked_again_only_after_the_next_report():
    async def scenario():
        link = LinkManager(lambda f, t: None)
        link.SLEEPER_AWAKE_S = 0.03
        fake = sleeper(link)
        task = asyncio.ensure_future(link.request("N02", "CFG", {"INT": 10}))
        await asyncio.sleep(0.02)
        report(fake)              # this first message to the node gets lost
        await asyncio.sleep(0.3)
        assert len(fake.sent) == 1 and not task.done()
        fake.reply = lambda frame: Frame("ACK", "N02", 7, {"REF": str(frame.seq), "OK": "1"})
        report(fake, 6)
        await asyncio.wait_for(task, 0.5)
        return fake.sent

    sent = run(scenario())
    assert len(sent) == 2 and sent[0] == sent[1]  # same number: the node applies it once


def test_a_sleeping_node_that_never_reports_times_out():
    async def scenario():
        link = LinkManager(lambda f, t: None)
        fake = sleeper(link, interval=0.03)
        with pytest.raises(TimeoutError):
            await link.request("N02", "CFG", {"INT": 10})
        return fake.sent

    assert run(scenario()) == []


def test_a_node_that_has_just_reported_is_reached_at_once():
    async def scenario():
        link = LinkManager(lambda f, t: None)
        fake = sleeper(link)
        fake.reply = lambda frame: Frame("ACK", "N02", 6, {"REF": str(frame.seq), "OK": "1"})
        report(fake)
        await asyncio.wait_for(link.request("N02", "CFG", {"INT": 10}), 0.3)

    run(scenario())


def test_no_message_is_sent_to_a_node_that_is_about_to_sleep():
    async def scenario():
        link = LinkManager(lambda f, t: None)
        fake = sleeper(link)
        link.last_heard["N02"] = asyncio.get_running_loop().time() - 1.0
        task = asyncio.ensure_future(link.request("N02", "CFG", {"INT": 10}))
        await asyncio.sleep(0.1)
        task.cancel()
        return fake.sent

    assert run(scenario()) == []


def restarts_seen(frames):
    restarted = []

    async def scenario():
        link = LinkManager(lambda frame, t: None)
        link.on_restart = restarted.append
        fake = FakeTransport()
        link.attach(fake)
        for ftype, seq, fields in frames:
            fake.on_line(fake, protocol.encode(Frame(ftype, "N02", seq, fields)))

    run(scenario())
    return len(restarted)


def test_a_restart_soon_after_the_start_is_noticed():
    def tel(seq, up):
        return ("TEL", seq, {"SR": "600", "UP": str(up)})

    hello = ("HELLO", 0, {"FW": "1"})
    assert restarts_seen([hello, tel(1, 2), tel(2, 62), tel(3, 122)]) == 0      # the first start
    assert restarts_seen([hello, tel(1, 2), tel(2, 62), hello, tel(1, 2)]) == 1
    assert restarts_seen([hello, tel(1, 2), tel(2, 62), tel(1, 2), tel(2, 62)]) == 1     # HELLO lost
    assert restarts_seen([tel(9, 500), tel(11, 620), tel(10, 618)]) == 0        # a late frame
    ack = ("ACK", 2, {"REF": "7", "OK": "1"})
    assert restarts_seen([tel(40, 500), ack, tel(3, 6), tel(4, 66)]) == 1       # an answer is heard first


def test_signal_lines_mark_the_link_as_radio():
    async def scenario():
        link = LinkManager(lambda frame, t: None)
        fake = FakeTransport()
        link.attach(fake)
        report(fake)
        assert not link.is_radio("N02")
        fake.on_line(fake, "# RSSI -70")
        return link.is_radio("N02")

    assert run(scenario())


def test_commands_to_different_nodes_share_one_radio():
    async def scenario():
        link = LinkManager(lambda f, t: None)
        fake = FakeTransport()
        link.attach(fake)
        link.radio.add("fake")
        link.routes.update(N01="fake", W01="fake")
        waiting = 0
        most = 0

        def reply(frame):
            nonlocal waiting, most
            waiting += 1
            most = max(most, waiting)

            def answer():
                nonlocal waiting
                waiting -= 1
                fake.on_line(fake, protocol.encode(Frame("ACK", frame.node, 1, {"REF": str(frame.seq), "OK": "1"})))
            asyncio.get_running_loop().call_later(0.05, answer)

        fake.reply = reply
        await asyncio.gather(link.request("N01", "CFG", {"INT": 10}), link.request("W01", "CFG", {"DRY": 90}),
                             link.request("W01", "CMD", {"PUMP": 0}))
        return most, len(fake.sent)

    assert run(scenario()) == (1, 3)


def test_a_sleeping_node_does_not_hold_up_the_others():
    async def scenario():
        link = LinkManager(lambda f, t: None)
        fake = sleeper(link, interval=5)
        link.sleeps = lambda node: node == "N02"
        link.routes["W01"] = "fake"
        fake.reply = lambda frame: Frame("ACK", frame.node, 6, {"REF": str(frame.seq), "OK": "1"})
        slow = asyncio.ensure_future(link.request("N02", "CFG", {"INT": 10}))
        await asyncio.sleep(0.02)
        await asyncio.wait_for(link.request("W01", "CMD", {"PUMP": 0}), 1)
        assert not slow.done()
        report(fake)
        await asyncio.wait_for(slow, 1)

    run(scenario())
