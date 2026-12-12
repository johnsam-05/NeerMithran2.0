# Range test phone app

The **NeerMithran Range** Android app measures how far the LoRa link reaches.
You walk away from the receiver with the field node; the app sends the phone's
GPS position to the gateway, and the gateway matches every packet it hears to
where the phone was at that moment. Each packet gets a distance from the
receiver and a signal strength.

## Install

Download the APK from the latest
[range-app release](https://github.com/johnsam-05/NeerMithran2.0/releases?q=range-app)
on the phone and open it (allow installs from the browser if asked).

## Run a test

1. Send `/rangetest` to the farm bot. It opens an internet link to the gateway
   (a cloudflared quick tunnel) and replies with a link.
2. Copy the link and open the app: it picks the link up. Press **Connect**.
3. Allow precise location and notifications. On vivo, OPPO, realme and
   similar phones also press **Allow running with the screen off**.
4. Stand next to the receiver (Node B), wait for GPS better than about ±10 m
   and press **Set receiver here & Start**.
5. Walk with the node. The app shows link up / weak / lost, distance, signal
   and the farthest point heard, and vibrates when the link is lost. Telegram
   gets an update every 10 s.
6. Press **Stop test** (or send `/rangestop`). The summary goes to Telegram.

Every test is kept on the gateway: dashboard → **Network → Range tests**,
with a CSV of every packet (time, signal, position, distance) and every GPS
point (heard or not).

## How it works

- The phone reaches the laptop over the internet, so both need a data
  connection during the test. The tunnel points at a separate small server
  (port 8765, localhost only) that serves only the range endpoints and checks
  a one-time token in the link; the dashboard is never exposed. The link
  closes when the test stops, or after 30 min if no test is started.
- A packet takes the position of the GPS point nearest in time (within 10 s).
  A GPS point counts as *heard* if a packet arrived within 3 s of it.
- A test stops by itself after 3 h, or after 15 min with no GPS from the phone.

Code: `gateway/neermithran/rangetest.py` (gateway), `range-app/` (Android,
Kotlin, no extra libraries). GitHub Actions builds the APK on every change;
a `range-app-v*` tag publishes a release.
