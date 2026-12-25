# Parts to buy: low-cost plan (updated 22 Dec 2026)

For 2 soil nodes, 1 water node and 1 gateway receiver: 4 units, and each needs its
own Nano, E220 radio and antenna. Two of each are in hand (nodes A and B), with one
set of sensors. Soil node 3 was dropped to save money: soil node 2 is carried away
to prove the wireless link instead. **Nothing has been ordered yet.**

## From robu.in: ₹2,931

Price and stock were read from the live robu.in pages on 22 Dec 2026; all were in
stock. Delivery is free above ₹999.

| Part | SKU | Qty | Cost | Why it is needed |
|---|---|---|---|---|
| [Nano V3.0, CH340, USB-C](https://robu.in/product/atmega328p-5v-nano-v3-0-development-board-16mhz-ch340-type-c/) | 1317985 | 2 | ₹466 | The brain of each unit. 4 units, 2 in hand |
| [Ebyte E220-900T22D LoRa module](https://robu.in/product/ebyte-e220-900t22d-lora-wireless-uart-module-rssi-ism-868mhz-915mhz-22dbm-module-lora-spread-spectrum-uart-interface-sma-k-antenna/) | R150366 | 2 | ₹1,362 | The radio of each unit. 4 units, 2 in hand. Exactly this model, or it may not talk to the other two |
| [865-868 MHz antenna, SMA male](https://robu.in/product/865-868-mhz-1dbi-gain-rubber-duck-antenna/) | 778994 | 2 | ₹178 | One per radio. Sending without an antenna can damage the radio |
| [Resistive soil moisture sensor with LM393 board](https://robu.in/product/soil-moisture-meter-soil-humidity-sensor-water-sensor-soil-hygrometer-ardunio/) | 12251 | 1 | ₹38 | For soil node 2. Node 1 keeps the one in hand. Use its A0 (analog) pin. The probe rusts in wet soil over time, so check it before the final demo |
| [3-6 V mini submersible pump](https://robu.in/product/dc-3-6-v-mini-micro-submersible-water-pump/) | 301183 | 2 | ₹90 | One each for zones 1 and 2 |
| [Water pump pipe, 1 m, 6 mm inside](https://robu.in/product/1m-long-water-pipe/) | 1307998 | 2 | ₹138 | One per pump. Pump outlet is 7.5 mm outside: warm the pipe end to push it on |
| [2-channel 5 V relay module](https://robu.in/product/2-channel-isolated-5v-10a-relay-module-opto-coupler-arduino-pic-avr-dsp-arm/) | 31557 | 1 | ₹65 | Lets the Nano switch the two pumps. Switches on LOW |
| [TP4056 charger with protection, USB-C](https://robu.in/product/tp4056-1a-li-ion-lithium-battery-charging-module-with-current-protection-type-c/) | 835842 | 2 | ₹36 | Charges the battery safely, from the solar panel or a USB-C phone charger. One per soil node |
| [MT3608 booster](https://robu.in/product/mt3608-2a-max-dc-dc-step-up-power-module-booster-power-module/) | 1510169 | 2 | ₹70 | Raises the battery's 3.7 V to 5 V for the Nano and radio. One per soil node. Set to 5.2 V before use |
| [18650 cell, DMEGC 2600 mAh](https://robu.in/product/dmegc-inr18650-26e-3-7v-2600mah-li-ion-battery/) | R101322 | 2 | ₹458 | Power without a cable. One per soil node; a second one can be added in parallel later |
| [Single 18650 holder with wires, pack of 2](https://robu.in/product/1-x-18650-cell-box/) | 31515 | 1 | ₹30 | Holds the cells without soldering on them |

### Buying in three steps

The budget is tight, so the order is split (25 Dec 2026). Step 1 comes first because
it shows two nodes sending at the same time.

| Step | Parts | Cost |
|---|---|---|
| 1 | 1 Nano, 1 E220, 1 antenna, 1 soil sensor | ₹1,041 |
| 2 | 1 Nano, 1 E220, 1 antenna, relay module, 2 pumps, 2 pipes | ₹1,296 |
| 3 | 2 cells, holder pack, 2 TP4056, 2 MT3608 | ₹594 |

Until step 2, node A keeps its own pump. Until step 3, the nodes run from a phone
charger or a power bank.

## From a local electronics shop: about ₹200 (estimate, not checked)

| Part | Qty | Why it is needed |
|---|---|---|
| Resistors: 1k and 2k | 6 each | Lower the Nano's 5 V signals to the radio's 3.3 V (3 per new unit) |
| Resistors: 100k | 4 | Halve the battery voltage so the Nano can measure it (battery %) |
| Resistors: 10k | 3 | Keep the relays off while the Nano starts |
| 1N5819 diodes | 5 | Stop current flowing backwards in the power path |
| 470 µF and 100 nF capacitors | 3 and 6 | Steady the supply when the radio sends |
| Perfboard | 2 | Carries the circuit in place of a printed board |

## Used instead of buying

| Not bought | Used instead | Saves |
|---|---|---|
| Raspberry Pi 4 | The laptop is the gateway. If it stops, the pumps stop by themselves within 60 s | the Pi |
| Printed boards (PCB) | Perfboard. The PCB design stays in the repository and can be ordered later | about ₹1,800 |
| 5 V 2 A adapter and jack | A phone charger marked 5 V 2 A and an old USB cable, cut open (red +, black -) | ₹198 |
| Second solar panel | One panel in hand. Nodes without a panel charge over USB-C | about ₹500 |
| Second cell per node | One cell per node | ₹458 |
| Soil node 3 | Soil node 2 is carried away for the wireless test | ₹1,366 |
| Weatherproof boxes | Lidded plastic food boxes (about ₹50 each) | about ₹870 |
| Resistor kit, spares | Loose resistors, no spares | about ₹550 |

## Notes

- One pump per zone instead of one pump and two valves (decided 22 Dec 2026): the
  low-cost valves and the R385 pump were out of stock on robu.in.
- The pumps lift about 40 to 110 cm and must stay under water. Keep the pipe's end
  above the tank's water level, or water keeps flowing after the pump stops.
- robu.in's 2-cell 18650 holders are wired in series (7.4 V): do not buy those.
- The panel in hand (5.8 V, 567 mA, 7 V open circuit) has a suitable voltage for the
  charger. Never connect a 9 V or 12 V panel.
- Do not connect the battery to the booster's load until the booster is set to 5.2 V.
