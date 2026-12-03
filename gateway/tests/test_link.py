import asyncio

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
        assert sim.field.pump_on
        await link.request("SIM-W1", "CMD", {"PUMP": 0})
        assert not sim.field.pump_on
        with pytest.raises(CommandRejected) as rejected:
            await link.request("SIM-L1", "CMD", {"PUMP": 1, "DUR": 30})
        sim.stop()
        return frames, rejected.value.reason

    frames, reason = run(scenario())
    assert {f.node for f in frames if f.type == "HELLO"} == {"SIM-L1", "SIM-L2", "SIM-W1"}
    assert reason == "CAP"


def test_simulated_field_dries_and_waters():
    field = SimulatedField()
    start = field.land[0].soil_pct
    field.step()
    assert field.land[0].soil_pct < start
    field.pump_on, field.lease_end = True, float("inf")
    before = field.land[0].soil_pct
    field.step()
    assert field.land[0].soil_pct > before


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
