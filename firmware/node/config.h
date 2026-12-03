// NeerMithran 2.0 — node configuration
// Change these before flashing each node.
#pragma once

// ---- Identity ---------------------------------------------------------------
// Unique per node: 1-8 chars from A-Z 0-9 -
#define NODE_ID "N01"
#define FW_VERSION "2.0.0"

// ---- Link -------------------------------------------------------------------
// 0 = frames go over the USB cable (Serial) — use this until LoRa arrives.
// 1 = frames go over an Ebyte E220 LoRa module on SoftwareSerial;
//     USB Serial then only carries debug text.
#define LINK_LORA 0
#define LORA_RX_PIN 4      // Nano pin connected to E220 TXD
#define LORA_TX_PIN 5      // Nano pin connected to E220 RXD
#define LORA_M0_PIN 6      // E220 M0 (mode select)
#define LORA_M1_PIN 7      // E220 M1 (mode select)
#define LINK_BAUD 9600

// ---- Sensors / actuators ----------------------------------------------------
// Set a feature to 0 if this node does not have that hardware.
#define HAS_SOIL 1
#define HAS_DHT 1
#define HAS_TANK 1
#define HAS_PUMP 1

#define SOIL_PIN A3
#define DHT_PIN 3
#define TRIG_PIN 9
#define ECHO_PIN 10
#define RELAY_PIN 8

// 1 = relay switches ON when the input is HIGH (the demo relay board).
// If the pump runs when it should be off, flip this value.
#define RELAY_ACTIVE_HIGH 1

// ---- Defaults (can be changed from the dashboard via CFG) -------------------
#define DEFAULT_REPORT_INTERVAL_S 5
#define DEFAULT_DRY_CUTOFF_CM 0   // 0 = disabled until set from dashboard

// ---- Safety -----------------------------------------------------------------
#define MAX_LEASE_S 900UL                 // longest single pump lease
#define MAX_CONTINUOUS_RUN_S 1800UL       // hard stop even if leases keep coming
