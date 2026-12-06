// NeerMithran 2.0 - LoRa link test, sender (flash on Node A).
// Sends "MSG,<n>" every 2 s over the E220 in transparent mode. It does not
// change the module's settings: run the node or receiver sketch once first
// so the module is on channel 16 / 2.4 kbps (the settings stay in its flash).
// USB serial (9600) prints what was sent.

#include <SoftwareSerial.h>

#define LORA_RX_PIN 4   // E220 TXD
#define LORA_TX_PIN 5   // E220 RXD
#define LORA_M0_PIN 6
#define LORA_M1_PIN 7
#define SEND_EVERY_MS 2000

SoftwareSerial lora(LORA_RX_PIN, LORA_TX_PIN);
unsigned long n = 0;

void setup() {
  pinMode(LORA_M0_PIN, OUTPUT);
  pinMode(LORA_M1_PIN, OUTPUT);
  digitalWrite(LORA_M0_PIN, LOW);  // M0 = M1 = LOW: transparent mode
  digitalWrite(LORA_M1_PIN, LOW);
  Serial.begin(9600);
  lora.begin(9600);
  delay(500);
  Serial.println(F("# link test sender ready"));
}

void loop() {
  lora.print(F("MSG,"));
  lora.print(n);
  lora.print('\n');
  Serial.print(F("sent MSG,"));
  Serial.println(n);
  n++;
  delay(SEND_EVERY_MS);
}
