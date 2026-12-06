"""Measure how reliably commands reach a node over the LoRa link.

Sends N settings commands (CFG INT=<interval>, which changes nothing on the
node) through the receiver on a serial port, using the gateway's own
LinkManager, and reports first-try and overall success and the confirm
time. Stop the gateway first: it holds the serial port.

    .venv/Scripts/python.exe tools/lora_cmd_test.py COM10 --node N01 --interval 5 --count 50
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from neermithran import protocol  # noqa: E402
from neermithran.link import CommandRejected, LinkManager, SerialTransport  # noqa: E402


async def main(args: argparse.Namespace) -> None:
    if args.verbose:
        logging.basicConfig(level=logging.INFO, format="%(asctime)s.%(msecs)03d %(message)s", datefmt="%H:%M:%S")
    reports = []
    def on_frame(frame, t):
        if frame.type == protocol.TEL:
            reports.append(frame)
            if args.verbose:
                logging.info("TEL seq %d", frame.seq)

    link = LinkManager(on_frame)
    link.interval_for = lambda node: args.interval
    transport = SerialTransport(args.port)
    sends: dict[str, int] = {}
    original_send = transport.send

    def counting_send(line: str) -> None:
        key = line.split("*")[0]
        sends[key] = sends.get(key, 0) + 1
        if args.verbose:
            logging.info("send %s", key)
        original_send(line)

    transport.send = counting_send  # type: ignore[method-assign]
    link.attach(transport)

    print(f"waiting for {args.node} on {args.port} ...")
    deadline = time.monotonic() + 30
    while args.node not in link.routes and time.monotonic() < deadline:
        await asyncio.sleep(0.2)
    if args.node not in link.routes:
        sys.exit(f"{args.node} not heard within 30 s")
    print(f"radio link: {link.is_radio(args.node)}")

    first_try = ok = 0
    attempts_total = 0
    confirm_ms = []
    started = time.monotonic()
    for i in range(args.count):
        before = dict(sends)
        t0 = time.monotonic()
        outcome = "ok"
        try:
            await link.request(args.node, protocol.CFG, {"INT": args.interval})
        except TimeoutError:
            outcome = "FAILED"
        except CommandRejected as exc:
            outcome = f"rejected {exc.reason}"
        elapsed = (time.monotonic() - t0) * 1000
        attempts = sum(sends.values()) - sum(before.values())
        attempts_total += attempts
        if outcome == "ok":
            ok += 1
            confirm_ms.append(elapsed)
            if attempts == 1:
                first_try += 1
        print(f"{i + 1:3d}: {outcome:8s} attempts {attempts}  {elapsed:6.0f} ms")
        await asyncio.sleep(args.gap)
    duration = time.monotonic() - started
    link.stop()

    n = args.count
    print()
    print(f"commands        {n}")
    print(f"confirmed       {ok}/{n} = {100 * ok / n:.1f}%")
    print(f"first try       {first_try}/{n} = {100 * first_try / n:.1f}%")
    print(f"sends per cmd   {attempts_total / n:.2f}")
    if confirm_ms:
        print(f"confirm time    median {statistics.median(confirm_ms):.0f} ms, "
              f"max {max(confirm_ms):.0f} ms")
    print(f"reports heard   {len(reports)} in {duration:.0f} s "
          f"(expected ~{duration / args.interval:.0f})")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("port")
    parser.add_argument("--node", default="N01")
    parser.add_argument("--interval", type=int, default=5, help="node report interval in s (sent back unchanged)")
    parser.add_argument("--count", type=int, default=50)
    parser.add_argument("--verbose", action="store_true", help="log every report, late ACK and bad frame")
    parser.add_argument("--gap", type=float, default=1.0, help="pause between commands in s")
    asyncio.run(main(parser.parse_args()))
