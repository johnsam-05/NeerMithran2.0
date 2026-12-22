# Parts to buy (updated 22 Dec 2026)

For 3 soil nodes, 1 water node and 1 gateway: 5 units, and each needs its own Nano,
E220 radio and antenna. Nodes A and B already cover 2 of each and one set of sensors,
so 3 more are needed. Soil node 3 is for wireless tests: it only measures (no pump) and
runs on one battery cell without a solar panel. **Nothing has been ordered yet.**

## Order 1: now, from robu.in, about ₹5,800

Price and stock were read from the live robu.in pages on 22 Dec 2026; all were in
stock. Delivery is free above ₹999.

| Part | SKU | Qty | Cost | Note |
|---|---|---|---|---|
| [Nano V3.0, CH340, USB-C](https://robu.in/product/atmega328p-5v-nano-v3-0-development-board-16mhz-ch340-type-c/) | 1317985 | 3 | ₹699 | The page does not say if the pins are soldered |
| [Ebyte E220-900T22D LoRa module](https://robu.in/product/ebyte-e220-900t22d-lora-wireless-uart-module-rssi-ism-868mhz-915mhz-22dbm-module-lora-spread-spectrum-uart-interface-sma-k-antenna/) | R150366 | 3 | ₹2,043 | Exactly this model |
| [865-868 MHz antenna, SMA male](https://robu.in/product/865-868-mhz-1dbi-gain-rubber-duck-antenna/) | 778994 | 3 | ₹267 |  |
| [Capacitive soil moisture sensor](https://robu.in/product/capacitive-soil-moisture-sensor-v2-0/) | 130230 | 3 | ₹153 | One is a spare |
| [3-6 V mini submersible pump](https://robu.in/product/dc-3-6-v-mini-micro-submersible-water-pump/) | 301183 | 3 | ₹135 | One each for zones 1 and 2, one spare |
| [Water pump pipe, 1 m, 6 mm inside](https://robu.in/product/1m-long-water-pipe/) | 1307998 | 3 | ₹207 | Pump outlet is 7.5 mm outside: warm the pipe end to push it on |
| [2-channel 5 V relay module](https://robu.in/product/2-channel-isolated-5v-10a-relay-module-opto-coupler-arduino-pic-avr-dsp-arm/) | 31557 | 1 | ₹65 | Switches on LOW |
| [5 V 2 A adapter](https://robu.in/product/orange-5v-2a-power-supply-with-dual-pin-dc-plug-adapter/) | 585800 | 1 | ₹180 | Powers the whole water node |
| [DC jack with screw terminals (male + female)](https://robu.in/product/male-female-2-15-5mm-dc-power-jack-adapter-connector-plug-cctv-camera/) | 31471 | 1 | ₹18 |  |
| [TP4056 charger with protection, USB-C](https://robu.in/product/tp4056-1a-li-ion-lithium-battery-charging-module-with-current-protection-type-c/) | 835842 | 4 | ₹72 | One is a spare |
| [MT3608 booster](https://robu.in/product/mt3608-2a-max-dc-dc-step-up-power-module-booster-power-module/) | 1510169 | 4 | ₹140 | One is a spare. Set to 5.2 V before use |
| [18650 cell, DMEGC 2600 mAh](https://robu.in/product/dmegc-inr18650-26e-3-7v-2600mah-li-ion-battery/) | R101322 | 5 | ₹1,145 | Two each for soil nodes 1 and 2, one for node 3 |
| [Single 18650 holder with wires, pack of 2](https://robu.in/product/1-x-18650-cell-box/) | 31515 | 3 | ₹90 | For two cells, join + to + and - to - |
| [Resistor kit, 10 ohm to 1 Mohm](https://robu.in/product/pro-range-resistor-assortment-kit/) | R189082 | 1 | ₹339 | Skip if you can buy 1k, 2k, 10k and 100k loose |
| 1N5819 diodes, 470 µF and 100 nF capacitors, perfboard, jumper wires | - | - | ₹250* | *Estimate, not checked |

## Order 2: around 5 Jan, about ₹3,700

| Part | Qty | Approx. cost |
|---|---|---|
| 6 V 3 W solar panel (one is already in hand) | 1 | ₹500 |
| PCBs (after the circuit is tested) | 5 | ₹1,800 |
| PCB connectors, sockets and diodes | - | ₹300* |
| Weatherproof boxes | 4 | ₹1,070* |

## Notes

- **Two pumps instead of one pump and two valves (decided 22 Dec 2026):** the low-cost 12 V
  water valve and the R385 pump are out of stock on robu.in. A 1/4 inch valve is listed
  at about ₹689 each (stock not checked). One small
  5 V pump per zone does the same job with no valves, 12 V adapter or 12 V to 5 V
  converter. The PCB does not change.
- The pumps lift about 40 to 110 cm and must stay under water. Keep the pipe's end
  above the tank's water level, or water keeps flowing after the pump stops.
- The pipe is 6 mm inside, not 5 mm: no 5 mm tube was found on robu.in.
- robu.in's 2-cell 18650 holders are wired in series (7.4 V): do not buy those.
- The panel in hand (5.8 V, 567 mA, 7 V open circuit) has a suitable voltage for the
  charger. The second panel must also be a 6 V type, 7 V open circuit at most.
- The charger, booster and cells are in Order 1 so they can be measured and tested
  before the PCB is ordered.
- The Raspberry Pi 4 is expected to be borrowed. The laptop is the backup.
