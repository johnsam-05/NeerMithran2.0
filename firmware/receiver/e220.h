// Ebyte E220-900T22D setup shared by the node and receiver sketches.
// Keep firmware/node/e220.h and firmware/receiver/e220.h identical.
//
// At boot the module is put in configuration mode (M0=M1=HIGH), its
// registers are read, and rewritten only if they differ from what every
// NeerMithran device must use. Then it returns to transparent mode.
#pragma once
#include <Arduino.h>

// 850.125 MHz + channel -> 16 = 866.125 MHz (inside India's 865-867 MHz
// licence-free band).
#define E220_CHANNEL 16

// Registers from address 0x00: ADDH ADDL REG0 REG1 REG2 REG3
//  ADDH/ADDL 0x0000  : same address on all devices (transparent broadcast)
//  REG0 0x62         : UART 9600 8N1, air data rate 2.4 kbps
//  REG1 0x00         : 200-byte sub-packets, 22 dBm
//  REG2 channel
//  REG3 0x03         : transparent mode, no RSSI byte, no LBT
//       0x83         : the same plus an RSSI byte after every received
//                      packet (the receiver sets E220_REG3 to this)
#ifndef E220_REG3
#define E220_REG3 0x03
#endif
static const uint8_t E220_WANTED[6] = {0x00, 0x00, 0x62, 0x00, E220_CHANNEL, E220_REG3};

// Wait until the module has been quiet for `quietMs` (or `maxMs` passed),
// dropping whatever it sent: echoes of earlier commands, boot noise.
template <typename S>
static void e220Drain(S &port, unsigned long quietMs, unsigned long maxMs) {
  unsigned long start = millis();
  unsigned long last = millis();
  while (millis() - last < quietMs && millis() - start < maxMs) {
    if (port.available()) {
      port.read();
      last = millis();
    }
  }
}

template <typename S>
static bool e220ReadOnce(S &port, uint8_t *out) {
  e220Drain(port, 20, 200);
  const uint8_t cmd[3] = {0xC1, 0x00, 0x06};
  port.write(cmd, 3);
  uint8_t buf[9];
  uint8_t n = 0;
  unsigned long start = millis();
  while (n < 9 && millis() - start < 500) {
    if (port.available()) buf[n++] = port.read();
  }
  if (n < 9 || buf[0] != 0xC1) return false;
  memcpy(out, buf + 3, 6);
  return true;
}

// The module can take a moment after power-up or a mode change (and after
// saving settings) before it answers, so try a few times.
template <typename S>
static bool e220ReadRegs(S &port, uint8_t *out) {
  for (uint8_t attempt = 0; attempt < 4; attempt++) {
    if (e220ReadOnce(port, out)) return true;
    delay(150);
  }
  return false;
}

// Saves `len` registers from `addr`; true when the module echoes them back.
template <typename S>
static bool e220Write(S &port, uint8_t addr, const uint8_t *values, uint8_t len) {
  e220Drain(port, 20, 200);
  uint8_t cmd[3 + 6] = {0xC0, addr, len};
  memcpy(cmd + 3, values, len);
  port.write(cmd, 3 + len);
  uint8_t reply[3 + 6];
  uint8_t n = 0;
  unsigned long start = millis();
  while (n < 3 + len && millis() - start < 1000) {
    if (port.available()) reply[n++] = port.read();
  }
  delay(50);
  return n == 3 + len && reply[0] == 0xC1 && memcmp(reply + 3, values, len) == 0;
}

// Returns 0 = already correct, 1 = updated, -1 = module did not answer.
template <typename S>
static int e220Configure(S &port, uint8_t m0Pin, uint8_t m1Pin) {
  pinMode(m0Pin, OUTPUT);
  pinMode(m1Pin, OUTPUT);
  digitalWrite(m0Pin, HIGH);
  digitalWrite(m1Pin, HIGH);
  delay(500);

  int result = -1;
  uint8_t current[6];
  if (e220ReadRegs(port, current)) {
    if (memcmp(current, E220_WANTED, sizeof(E220_WANTED)) == 0) {
      result = 0;
    } else {
      // Write the address and the settings as two separate commands: some
      // E220 firmware answers a 6-byte write starting at 0x00 with FF FF FF
      // (format error) but accepts these.
      bool ok = true;
      if (memcmp(current, E220_WANTED, 2) != 0) ok = e220Write(port, 0x00, E220_WANTED, 2);
      if (ok && memcmp(current + 2, E220_WANTED + 2, 4) != 0) {
        ok = e220Write(port, 0x02, E220_WANTED + 2, 4);
      }
      result = ok && e220ReadRegs(port, current) && memcmp(current, E220_WANTED, 6) == 0 ? 1 : -1;
    }
  }

  digitalWrite(m0Pin, LOW);
  digitalWrite(m1Pin, LOW);
  delay(300);
  return result;
}
