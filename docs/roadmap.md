# Roadmap

## Phase 1 — Review demo (Dec 11, 2026)
- [x] Node ↔ gateway packet protocol (works over USB serial and LoRa)
- [x] Combined demo node firmware (soil, DHT11, ultrasonic, relay + pump)
- [x] Gateway: storage, weather forecast + cache, dynamic threshold, pump control
- [x] Dashboard: live data, node management, settings, pump control
- [x] Node simulator for testing and scale demos
- [x] LoRa receiver firmware (Ebyte E220-900T22D)
- [x] Demo mode: controlled weather, blackout and faults driving the real pump
- [ ] Wire and test the demo node on real hardware
- [ ] Switch the demo node to LoRa when the modules arrive

## Phase 2 — Field ready
- [ ] Move gateway to Raspberry Pi 4B (after Dec 20)
- [ ] Separate land nodes and water/pump nodes, multiple zones
- [ ] Solenoid valve per zone
- [ ] Battery + solar powered nodes with sleep
- [x] Link quality per node (delivery rate, confirm time) and LoRa capacity planner
- [x] Signal strength (RSSI) per node on the dashboard

## Phase 3 — Fully offline intelligence
- [x] ML model trained on historical weather (Open-Meteo archive) + local sensors
- [x] Water-saved report: timer vs fixed vs dynamic threshold
- [x] Dashboard login with admin and user accounts
- [x] Simple view for older users (English and Tamil)
- [x] Telegram bot: status, pump control, alerts, optional AI helper
- [ ] BMP280 pressure sensor for local rain prediction
- [ ] DS3231 RTC for correct time without internet
- [ ] GSM (SMS) alerts without internet
