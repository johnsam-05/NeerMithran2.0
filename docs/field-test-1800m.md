# Field test — 1.8 km, 5–8 hours

Goal: how stable is the LoRa link between the receiver at home and the field
node at the office, about 1.8 km away, over a working day? The results go
into [lora-range-test.md](lora-range-test.md) and the paper.

## At home, before leaving

**Receiver (CH340 Nano + E220) and laptop**

- [ ] Receiver plugged into the laptop. Antenna screwed on, **vertical**, as
      **high as possible** (upstairs window or terrace; use a USB extension
      cable). Buildings and trees in the way cost more range than distance.
- [ ] Laptop on its charger, and set to **never sleep when plugged in**
      (Settings → System → Power → Screen and sleep → *When plugged in, put my
      device to sleep after*: **Never**). If the laptop sleeps, the test stops.
- [ ] Start the gateway on its own, so it keeps running when the Claude app
      is closed. Close the Claude app first if a gateway is running there
      (only one program can hold the COM port), then in PowerShell:

      ```powershell
      cd E:\Users\john1\Desktop\NeerMithran2.0
      .\start.ps1
      ```

      Leave that window open all day.
- [ ] Dashboard → Settings → Node link: the receiver's COM port
      (`arduino-cli board list`; it was COM9).
- [ ] Dashboard → Zone 1 → **manual** (at the office the soil sensor reads
      "dry", and automatic watering would keep switching the relay).
- [ ] Note the start time.

**Field node (sensors + E220)**

- [ ] Check every jumper, especially **M0 → D6 and M1 → D7**: a loose M0 puts
      the radio in a slow mode (see the wiring guide).
- [ ] Antenna on and vertical.

## At the office

- [ ] Power the node from a **phone charger** (not the power bank: it switched
      itself off at low load during earlier tests).
- [ ] Antenna vertical, near a window facing home, not in a metal cabinet.
- [ ] Write down: building floor, window direction, what is between the two
      places (buildings, trees, open land), and the weather.
- [ ] Optional: every hour or so, press the pump button for Zone 1 from your
      phone (Telegram `/status`, or the dashboard if you can reach it) to test
      commands. The pump is not connected at the office, only the relay clicks.

Expect "N01 went offline" alerts on Telegram whenever the link drops. Repeats
of the same alert are held back for 30 minutes.

## Afterwards

On the laptop (the gateway can keep running):

```powershell
cd E:\Users\john1\Desktop\NeerMithran2.0\gateway
.venv\Scripts\python.exe tools\stability_report.py --node N01 --since "2026-12-07 09:00" --until "2026-12-07 17:00" --out ..\docs\range-1800m-report.md
```

Use the real start and end times. The report gives delivery per hour, every
outage, pump command results and the offline/online events. The dashboard's
**Network** page shows the same live (it restarts counting when the gateway
restarts).

If almost nothing arrives at 1.8 km, that is a result too: try the receiver
antenna higher, then try shorter distances (500 m, 1 km) on the way home to
find where the link holds.
