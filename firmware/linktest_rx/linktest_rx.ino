// NeerMithran 2.0 - LoRa link test, receiver (flash on Node B).
// Prints every "MSG,<n>" heard from linktest_tx and keeps a running count of
// received and missed messages (from gaps in <n>). Does not change the
// module's settings. USB serial 9600.

#include <SoftwareSerial.h>

#define LORA_RX_PIN 4   // E220 TXD
#define LORA_TX_PIN 5   // E220 RXD
#define LORA_M0_PIN 6
#define LORA_M1_PIN 7
#define LED_PIN 13

SoftwareSerial lora(LORA_RX_PIN, LORA_TX_PIN);
char line[64];
uint8_t len = 0;
long lastN = -1;
unsigned long received = 0, missed = 0;

void handle(const char *s) {
  Serial.print(F("got "));
  Serial.print(s);
  if (strncmp(s, "MSG,", 4) == 0) {
    long n = atol(s + 4);
    if (lastN >= 0 && n > lastN) missed += n - lastN - 1;
    lastN = n;
    received++;
    Serial.print(F("  | received "));
    Serial.print(received);
    Serial.print(F(" missed "));
    Serial.print(missed);
    Serial.print(F(" delivery "));
    Serial.print(100.0 * received / (received + missed), 1);
    Serial.print('%');
  }
  Serial.println();
  digitalWrite(LED_PIN, HIGH);
  delay(30);
  digitalWrite(LED_PIN, LOW);
}

void setup() {
  pinMode(LED_PIN, OUTPUT);
  pinMode(LORA_M0_PIN, OUTPUT);
  pinMode(LORA_M1_PIN, OUTPUT);
  digitalWrite(LORA_M0_PIN, LOW);  // transparent mode
  digitalWrite(LORA_M1_PIN, LOW);
  Serial.begin(9600);
  lora.begin(9600);
  Serial.println(F("# link test receiver ready, waiting for MSG..."));
}

void loop() {
  while (lora.available()) {
    char c = (char)lora.read();
    if (c == '\r') continue;
    if (c == '\n') {
      line[len] = '\0';
      if (len) handle(line);
      len = 0;
    } else if (len < sizeof(line) - 1) {
      line[len++] = c;
    }
  }
}
