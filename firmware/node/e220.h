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
static const uint8_t E220_WANTED[6] = {0x00, 0x00, 0x62, 0x00, E220_CHANNEL, 0x03};

template <typename S>
static bool e220ReadRegs(S &port, uint8_t *out) {
  while (port.available()) port.read();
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

// Returns 0 = already correct, 1 = updated, -1 = module did not answer.
template <typename S>
static int e220Configure(S &port, uint8_t m0Pin, uint8_t m1Pin) {
  pinMode(m0Pin, OUTPUT);
  pinMode(m1Pin, OUTPUT);
  digitalWrite(m0Pin, HIGH);
  digitalWrite(m1Pin, HIGH);
  delay(200);

  int result = -1;
  uint8_t current[6];
  if (e220ReadRegs(port, current)) {
    if (memcmp(current, E220_WANTED, sizeof(E220_WANTED)) == 0) {
      result = 0;
    } else {
      uint8_t cmd[9] = {0xC0, 0x00, 0x06};
      memcpy(cmd + 3, E220_WANTED, 6);
      port.write(cmd, 9);
      delay(150);
      while (port.available()) port.read();
      result = e220ReadRegs(port, current) && memcmp(current, E220_WANTED, 6) == 0 ? 1 : -1;
    }
  }

  digitalWrite(m0Pin, LOW);
  digitalWrite(m1Pin, LOW);
  delay(200);
  return result;
}
