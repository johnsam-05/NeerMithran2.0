// NeerMithran 2.0 — LoRa receiver (Arduino Nano + Ebyte E220-900T22D)
//
// Plugs into the gateway (laptop now, Raspberry Pi later) over USB and acts
// as a transparent bridge: frames heard on LoRa go to USB, frames from the
// gateway go out on LoRa. It never interprets frames, so the gateway sees
// exactly what it saw with a node on a USB cable.
//
// Wiring: docs/wiring.md (same E220 wiring as the node).

#include <SoftwareSerial.h>
#include "e220.h"

#define LORA_RX_PIN 4   // Nano pin connected to E220 TXD
#define LORA_TX_PIN 5   // Nano pin connected to E220 RXD
#define LORA_M0_PIN 6
#define LORA_M1_PIN 7
#define LED_PIN 13
#define BAUD 9600
#define LINE_MAX 128

// 1 = write the NeerMithran radio settings (channel 16, 2.4 kbps, 22 dBm)
//     into a new E220 module, then stop. Flash once with 1, then again with 0.
// 0 = normal use. In testing (Dec 2026) the module stopped passing received
//     packets after the receiver had been through configuration mode at
//     boot, so normal use leaves the saved settings alone.
#define RECEIVER_CONFIGURE 0

SoftwareSerial lora(LORA_RX_PIN, LORA_TX_PIN);

char fromRadio[LINE_MAX + 1];
uint8_t fromRadioLen = 0;
char fromHost[LINE_MAX + 1];
uint8_t fromHostLen = 0;
unsigned long ledOffAt = 0;

void blink() {
  digitalWrite(LED_PIN, HIGH);
  ledOffAt = millis() + 40;
}

// Forward whole lines only, so radio frames and our own '#' status lines
// never interleave on the USB side.
void pump(Stream &in, Stream &out, char *buf, uint8_t &len) {
  while (in.available()) {
    char c = (char)in.read();
    if (c == '\r') continue;
    if (c == '\n') {
      if (len > 0) {
        buf[len] = '\0';
        out.print(buf);
        out.print('\n');
        blink();
      }
      len = 0;
    } else if (len < LINE_MAX) {
      buf[len++] = c;
    } else {
      len = 0;  // overlong garbage: drop it
    }
  }
}

void setup() {
  pinMode(LED_PIN, OUTPUT);
  Serial.begin(BAUD);
  lora.begin(BAUD);
#if RECEIVER_CONFIGURE
  int cfg = e220Configure(lora, LORA_M0_PIN, LORA_M1_PIN);
  if (cfg < 0) {
    Serial.println(F("# E220 did not answer - check wiring (M0=D6, M1=D7, TXD=D4, RXD=D5)"));
    return;
  }
  Serial.println(F("# E220 configured - reflash with RECEIVER_CONFIGURE 0 to receive"));
#else
  // Transparent mode. The radio settings are kept in the module's own flash,
  // so they are not touched here (see RECEIVER_CONFIGURE above).
  pinMode(LORA_M0_PIN, OUTPUT);
  pinMode(LORA_M1_PIN, OUTPUT);
  digitalWrite(LORA_M0_PIN, LOW);
  digitalWrite(LORA_M1_PIN, LOW);
  delay(300);
  Serial.println(F("# NeerMithran LoRa receiver ready, 866.125 MHz"));
#endif
}

void loop() {
  pump(lora, Serial, fromRadio, fromRadioLen);
  pump(Serial, lora, fromHost, fromHostLen);
  if (ledOffAt && (long)(millis() - ledOffAt) >= 0) {
    digitalWrite(LED_PIN, LOW);
    ledOffAt = 0;
  }
}
