# Parts to buy (updated 20 Dec 2026)

For 2 soil nodes, 1 water node and 1 gateway, watering through **5 mm tube**
(inside diameter). Nodes A and B already cover 2 Nanos, 2 E220 radios and one
set of sensors. Prices are approximate, without delivery; * = estimate, the
rest are from online listings. Check the live price before paying.

## Order 1: now, about ₹5,400

| Part | Qty | Approx. cost | Check before buying |
|---|---|---|---|
| Arduino Nano, CH340, soldered | 2 | ₹460 | |
| Ebyte E220-900T22D LoRa module | 2 | ₹1,440 | Exactly this model |
| 868 MHz SMA antenna | 2 | ₹300* | SMA male, to fit the module |
| Capacitive soil sensor v1.2 | 2 | ₹160 | One is a spare |
| 12 V mini solenoid valve | 2 | ₹500 | Normally closed, for water, push-on ports about 6 mm |
| R385 12 V diaphragm pump | 1 | ₹170 | |
| 4-channel 5 V relay module | 1 | ₹200 | |
| 12 V 2 A adapter | 1 | ₹250* | |
| 12 V to 5 V converter module | 1 | ₹100* | Set to 5 V before connecting anything |
| Soft silicone tube, 5 mm inside | 5 m | ₹150* | |
| T-joints and 8 mm to 5 mm reducers | 1 set | ₹150* | The pump's ports are about 8.5 mm outside |
| TP4056 charger module **with protection** (6 pads) | 2 | ₹100* | Labels must include OUT+ and OUT- |
| MT3608 booster module | 2 | ₹100* | Set to 5.2 V before use |
| 2 x 18650 holder, **parallel**, with wires (BH2P) | 2 | ₹80 | Must say parallel or 3.7 V. Not 7.4 V: that is series |
| 18650 cells | 4 | ₹800 | Known brand, all the same model, bought together |
| Perfboard, wires, resistors, capacitors | - | ₹400* | 1 kΩ, 2 kΩ, 10 kΩ, 100 kΩ; 470 µF; 100 nF |

## Order 2: around 5 Jan, about ₹3,400

| Part | Qty | Approx. cost |
|---|---|---|
| 6 V 3 W solar panel (one is already in hand) | 1 | ₹500 |
| PCBs (after the circuit is tested) | 5 | ₹1,800 |
| PCB connectors, sockets and diodes | - | ₹300* |
| Weatherproof boxes | 3 | ₹800* |

## Notes

- The earlier ½-inch valves and 4 L/min pump are dropped: too big for 5 mm tube.
- The gateway opens a valve before it starts the pump, so the pump never
  pushes against closed valves.
- Pump (up to 1 A) and two valves (about 0.25 A each) fit within the 2 A adapter.
- The panel in hand (5.8 V, 567 mA, 7 V open circuit) has a suitable voltage for the TP4056 charger.
  The second panel must also be a 6 V type with no more than 7 V open circuit.
- The charger, booster, holder and cells are in Order 1 so they can be measured and tested
  before the PCB is ordered.
- The Raspberry Pi 4 is expected to be borrowed. The laptop is the backup.
