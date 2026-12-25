// NeerMithran 2.0 — node configuration
#pragma once

// ---- Identity ---------------------------------------------------------------
// Which board is this? Change this one number before flashing each node.
//   0 = N01, the all-in-one demo node (soil, DHT11, tank, pump), USB powered
//   1 = N01, soil node of zone 1 (soil, DHT11, battery)
//   2 = N02, soil node of zone 2 (soil, battery)
//   3 = N03, soil node of zone 3, for wireless tests (soil, battery)
//   4 = W01, water node (tank, two pumps)
#ifndef NODE_BOARD
#define NODE_BOARD 0
#endif
#define FW_VERSION "2.2.2"

#if NODE_BOARD == 0
#define NODE_ID "N01"             // unique per node: 1-8 chars from A-Z 0-9 -
#define DEFAULT_REPORT_INTERVAL_S 5
#elif NODE_BOARD == 1
#define NODE_ID "N01"
#define DEFAULT_REPORT_INTERVAL_S 20
#elif NODE_BOARD == 2
#define NODE_ID "N02"
#define DEFAULT_REPORT_INTERVAL_S 20
#elif NODE_BOARD == 3
#define NODE_ID "N03"
#define DEFAULT_REPORT_INTERVAL_S 10
#elif NODE_BOARD == 4
#define NODE_ID "W01"
#define DEFAULT_REPORT_INTERVAL_S 15
#else
#error "NODE_BOARD must be 0 to 4"
#endif
#define IS_SOIL_NODE (NODE_BOARD >= 1 && NODE_BOARD <= 3)

// ---- Link -------------------------------------------------------------------
// 0 = frames go over the USB cable (Serial) — use this until LoRa arrives.
// 1 = frames go over an Ebyte E220 LoRa module on SoftwareSerial;
//     USB Serial then only carries debug text.
#define LINK_LORA 1
#define LORA_RX_PIN 4      // Nano pin connected to E220 TXD
#define LORA_TX_PIN 5      // Nano pin connected to E220 RXD
#define LORA_M0_PIN 6      // E220 M0 (mode select)
#define LORA_M1_PIN 7      // E220 M1 (mode select)
#define LINK_BAUD 9600

// ---- Sensors / actuators ----------------------------------------------------
// Set by the board number above.
#define HAS_SOIL (NODE_BOARD != 4)
#define HAS_DHT (NODE_BOARD <= 1)
#define HAS_TANK (NODE_BOARD == 0 || NODE_BOARD == 4)
#define PUMP_COUNT (NODE_BOARD == 4 ? 2 : NODE_BOARD == 0 ? 1 : 0)
#define HAS_PUMP (PUMP_COUNT > 0)
#define PUMP_COUNT_IS_2 (NODE_BOARD == 4)
#define HAS_BATTERY IS_SOIL_NODE

#define SOIL_PIN A3
#define DHT_PIN 3
#define TRIG_PIN 9
#define ECHO_PIN 10
#define PUMP1_PIN 8        // relay input 1
#define PUMP2_PIN 11       // relay input 2 (water node)

// 1 = relay switches ON when the input is HIGH (the demo relay board).
// 0 = ON when LOW (the 2-channel relay board of the water node).
// If a pump runs when it should be off, flip this value.
#define RELAY_ACTIVE_HIGH (NODE_BOARD == 0)

// ---- Battery (soil nodes) ---------------------------------------------------
// Two 100k resistors halve the battery voltage for A6 (100 nF from A6 to GND).
#define BATTERY_PIN A6
#define BATTERY_DIVIDER 2.0f
// The chip's own reference is 1.1 V, but each chip is up to 10 % off. To
// correct it: measure the battery with a multimeter, then
//   new value = old value x (multimeter volts / volts on the dashboard)
#ifndef BANDGAP_MV
#define BANDGAP_MV 1100
#endif

// ---- Sharing the radio channel ----------------------------------------------
// Two nodes that send at the same moment lose both messages. Each soil node
// therefore adds its own extra time to every report interval: after a collision
// the next reports are at least 0.9 s apart, about twice as long as a message.
// (Until 2.2.1 it was a random 0-3 s: one collision in four was followed by
// another one.) The water node keeps exact time, because the gateway plans its
// pump commands around the node's reports. The values also avoid falling into
// step with a water node that reports every 15 s.
#define REPORT_EXTRA_MS (NODE_BOARD == 1 ? 1900 : NODE_BOARD == 2 ? 3000 : NODE_BOARD == 3 ? 4100 : 0)
#define REPORT_RANDOM_MS 200

// ---- Sleep (soil nodes on LoRa) ----------------------------------------------
// With a report interval of SLEEP_FROM_S or more, a soil node sleeps between its
// reports, radio included. With a shorter one it stays awake (demo, tests). So
// the "Report every" setting on the dashboard switches sleep on and off.
// A sleeping node hears nothing; it listens for a moment after each report, and
// the gateway sends settings then. Keep SLEEP_FROM_S equal to the gateway's
// SLEEP_FROM_S (service.py).
#ifndef CAN_SLEEP
#define CAN_SLEEP (IS_SOIL_NODE && LINK_LORA)
#endif
#define SLEEP_FROM_S 60
#define LISTEN_MS 3000UL              // awake after each report
#define AWAKE_AFTER_COMMAND_MS 15000UL  // long enough for all retries of a command
#define AWAKE_AFTER_BOOT_MS 60000UL   // time to set up a node that was just switched on

// ---- Defaults (can be changed from the dashboard via CFG) -------------------
#define DEFAULT_DRY_CUTOFF_CM 0   // 0 = disabled until set from dashboard

// ---- Safety -----------------------------------------------------------------
#define MAX_LEASE_S 900UL                 // longest single pump lease
#define MAX_CONTINUOUS_RUN_S 1800UL       // hard stop even if leases keep coming
