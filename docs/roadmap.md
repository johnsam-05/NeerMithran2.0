# Roadmap

## Phase 1 — Review demo (Dec 11, 2026)
- [ ] Node ↔ gateway packet protocol (works over USB serial and LoRa)
- [ ] Combined demo node firmware (soil, DHT11, ultrasonic, relay + pump)
- [ ] Gateway: storage, weather forecast + cache, dynamic threshold, pump control
- [ ] Dashboard: live data, node management, settings, pump control
- [ ] Node simulator for testing and scale demos
- [ ] LoRa receiver firmware (Ebyte E220-900T22D)

## Phase 2 — Field ready
- [ ] Move gateway to Raspberry Pi 4B
- [ ] Separate land nodes and water/pump nodes, multiple zones
- [ ] Solenoid valve per zone
- [ ] Battery + solar powered nodes with sleep

## Phase 3 — Fully offline intelligence
- [ ] ML model trained on historical weather (Open-Meteo archive) + local sensors
- [ ] BMP280 pressure sensor for local rain prediction
- [ ] DS3231 RTC for correct time without internet
- [ ] GSM (SMS) alerts without internet
