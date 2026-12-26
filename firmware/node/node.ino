// NeerMithran 2.0 — field node firmware (Arduino Nano)
//
// Reads soil moisture, DHT11 and ultrasonic tank level, drives the pump
// relay, and talks to the gateway using the NeerMithran Link Protocol
// (docs/protocol.md). The same code works over USB or an E220 LoRa module;
// see LINK_LORA in config.h.

#include <EEPROM.h>
#include "config.h"

#if CAN_SLEEP
#include <avr/sleep.h>
#include <avr/wdt.h>
#endif

#if HAS_DHT
#include <DHT.h>
DHT dht(DHT_PIN, DHT11);
#endif

#if LINK_LORA
#include <SoftwareSerial.h>
#include "e220.h"
E220Serial loraSerial(LORA_RX_PIN, LORA_TX_PIN);
#define LINK loraSerial
#else
#define LINK Serial
#endif

// ---- Protocol constants -----------------------------------------------------
const uint8_t FAULT_DHT = 1;
const uint8_t FAULT_ULTRASONIC = 2;
const uint8_t FAULT_TANK_DRY = 4;
const uint8_t FAULT_MAX_RUN = 8;

const uint8_t FRAME_MAX = 120;

// ---- Persistent settings ----------------------------------------------------
const uint16_t EEPROM_MAGIC = 0x4E4D;  // "NM"
struct Settings {
  uint16_t magic;
  uint16_t intervalS;
  uint16_t dryCutoffCm;
};
Settings settings;

// ---- State ------------------------------------------------------------------
uint16_t txSeq = 0;
long lastGatewaySeq = -1;
uint8_t lastAckOk = 1;
char lastAckErr[4] = "";

char rxBuf[FRAME_MAX + 1];
uint8_t rxLen = 0;
bool rxOverflow = false;
unsigned long lastRxMs = 0;   // when the last byte from the gateway arrived

unsigned long lastReportMs = 0;
unsigned long reportWaitMs = 0;   // report interval plus this round's random extra
#if HAS_PUMP
struct Pump {
  uint8_t pin;
  bool on;
  unsigned long leaseEndMs;
  unsigned long startMs;
};
Pump pumps[PUMP_COUNT] = {
  {PUMP1_PIN, false, 0, 0},
#if PUMP_COUNT_IS_2
  {PUMP2_PIN, false, 0, 0},
#endif
};
#endif
#if CAN_SLEEP
unsigned long awakeSinceMs = 0;               // start of the current awake time
unsigned long awakeForMs = AWAKE_AFTER_BOOT_MS;
#endif
uint8_t stickyFaults = 0;   // event faults, cleared after one report
float lastDistanceCm = -1;  // -1 = unknown

// ---- Debug output -------------------------------------------------------------
// In USB mode debug lines share the link, so they start with '#'; the gateway
// ignores anything that is not a frame.
void debug(const char *msg) {
  Serial.print(F("# "));
  Serial.println(msg);
}

// ---- Framing ----------------------------------------------------------------
uint8_t xorChecksum(const char *s, size_t len) {
  uint8_t ck = 0;
  for (size_t i = 0; i < len; i++) ck ^= (uint8_t)s[i];
  return ck;
}

// fields: "K=V,K=V" or NULL
void sendFrame(const char *type, const char *fields) {
  char body[FRAME_MAX];
  int n;
  if (fields && fields[0]) {
    n = snprintf(body, sizeof(body), "%s,%s,%u,%s", type, NODE_ID, txSeq, fields);
  } else {
    n = snprintf(body, sizeof(body), "%s,%s,%u", type, NODE_ID, txSeq);
  }
  if (n <= 0 || n >= (int)sizeof(body) - 5) {
    debug("frame too long, dropped");
    return;
  }
  txSeq++;
  char ck[3];
  snprintf(ck, sizeof(ck), "%02X", xorChecksum(body, n));
  LINK.print('$');
  LINK.print(body);
  LINK.print('*');
  LINK.print(ck);
  LINK.print('\n');
}

void sendAck(uint16_t ref, bool ok, const char *err) {
  char fields[32];
  if (ok) {
    snprintf(fields, sizeof(fields), "REF=%u,OK=1", ref);
  } else {
    snprintf(fields, sizeof(fields), "REF=%u,OK=0,ERR=%s", ref, err);
  }
  sendFrame("ACK", fields);
}

void sendHello() {
  char fields[96];
  char caps[40] = "";
#if HAS_SOIL
  strcat(caps, "SOIL+");
#endif
#if HAS_DHT
  strcat(caps, "DHT+");
#endif
#if HAS_TANK
  strcat(caps, "TANK+");
#endif
#if HAS_PUMP
  strcat(caps, "PUMP+");
#endif
#if PUMP_COUNT_IS_2
  strcat(caps, "PUMP2+");
#endif
#if HAS_BATTERY
  strcat(caps, "BAT+");
#endif
#if CAN_SLEEP
  strcat(caps, "SLP+");
#endif
  size_t len = strlen(caps);
  if (len) caps[len - 1] = '\0';
  snprintf(fields, sizeof(fields), "FW=%s,CAP=%s,INT=%u,DRY=%u",
           FW_VERSION, caps, settings.intervalS, settings.dryCutoffCm);
  sendFrame("HELLO", fields);
}

// ---- Settings ---------------------------------------------------------------
void loadSettings() {
  EEPROM.get(0, settings);
  if (settings.magic != EEPROM_MAGIC) {
    settings.magic = EEPROM_MAGIC;
    settings.intervalS = DEFAULT_REPORT_INTERVAL_S;
    settings.dryCutoffCm = DEFAULT_DRY_CUTOFF_CM;
    EEPROM.put(0, settings);
  }
}

void saveSettings() { EEPROM.put(0, settings); }

// ---- Sensors ----------------------------------------------------------------
int readSoilOnce() {
  long sum = 0;
  for (uint8_t i = 0; i < 8; i++) {
    sum += analogRead(SOIL_PIN);
    delay(2);
  }
  return (int)(sum / 8);
}

int readSoilRaw() {
#if CAN_SLEEP
  // The gateway uses a sleeping node's reading as it is, because averaging over
  // several reports would take many minutes. So drop a single spike here: the
  // middle one of three.
  int a = readSoilOnce();
  delay(60);
  int b = readSoilOnce();
  delay(60);
  int c = readSoilOnce();
  return max(min(a, b), min(max(a, b), c));
#else
  return readSoilOnce();
#endif
}

float readDistanceCm() {
  digitalWrite(TRIG_PIN, LOW);
  delayMicroseconds(2);
  digitalWrite(TRIG_PIN, HIGH);
  delayMicroseconds(10);
  digitalWrite(TRIG_PIN, LOW);
  unsigned long us = pulseIn(ECHO_PIN, HIGH, 25000UL);  // ~4 m max
  if (us == 0) return -1;
  return us * 0.0343f / 2.0f;
}

#if HAS_BATTERY
// The 5 V supply is the ADC's reference and is never exactly 5 V, so it is
// measured first against the chip's fixed internal reference.
float readSupplyMv() {
  ADMUX = _BV(REFS0) | _BV(MUX3) | _BV(MUX2) | _BV(MUX1);  // measure the reference
  delay(5);                                                // it settles slowly
  long sum = 0;
  for (uint8_t i = 0; i < 9; i++) {
    ADCSRA |= _BV(ADSC);
    while (ADCSRA & _BV(ADSC)) {}
    uint16_t value = ADC;
    if (i > 0) sum += value;                               // the first one is not reliable
  }
  return sum > 0 ? BANDGAP_MV * 1023.0f * 8.0f / sum : 0;
}

float readBatteryV() {
  float supplyMv = readSupplyMv();
  analogRead(BATTERY_PIN);                                 // first reading after a change of input
  delay(5);
  long sum = 0;
  for (uint8_t i = 0; i < 8; i++) sum += analogRead(BATTERY_PIN);
  return sum / 8.0f / 1023.0f * supplyMv / 1000.0f * BATTERY_DIVIDER;
}
#endif

// ---- Pumps ------------------------------------------------------------------
#if HAS_PUMP
void setRelay(uint8_t pin, bool on) {
  digitalWrite(pin, (on == (bool)RELAY_ACTIVE_HIGH) ? HIGH : LOW);
}

bool tankIsDry() {
  return settings.dryCutoffCm > 0 && lastDistanceCm > 0 &&
         lastDistanceCm > settings.dryCutoffCm;
}

void pumpStop(Pump &pump, uint8_t reasonFault) {
  if (!pump.on) return;
  pump.on = false;
  setRelay(pump.pin, false);
  stickyFaults |= reasonFault;
  debug("pump OFF");
  lastReportMs = 0;  // report the change right away
}

void pumpStart(Pump &pump, unsigned long durS) {
  unsigned long now = millis();
  if (!pump.on) {
    pump.on = true;
    pump.startMs = now;
    setRelay(pump.pin, true);
    debug("pump ON");
    lastReportMs = 0;
  }
  pump.leaseEndMs = now + durS * 1000UL;
}

// While a pump runs, the tank level is checked every few seconds no matter
// how long the report interval is, so the dry cut-off reacts quickly.
const unsigned long PUMP_TANK_CHECK_MS = 2000UL;
unsigned long lastTankCheckMs = 0;

void checkPumpSafety() {
  bool anyOn = false;
  for (Pump &pump : pumps) anyOn |= pump.on;
  if (!anyOn) return;
  unsigned long now = millis();
#if HAS_TANK
  if (now - lastTankCheckMs >= PUMP_TANK_CHECK_MS) {
    lastTankCheckMs = now;
    float d = readDistanceCm();
    if (d > 0) lastDistanceCm = d;
  }
#endif
  for (Pump &pump : pumps) {
    if (!pump.on) continue;
    if ((long)(now - pump.leaseEndMs) >= 0) {
      debug("lease expired");
      pumpStop(pump, 0);
    } else if (now - pump.startMs >= MAX_CONTINUOUS_RUN_S * 1000UL) {
      pumpStop(pump, FAULT_MAX_RUN);
    } else if (tankIsDry()) {
      pumpStop(pump, FAULT_TANK_DRY);
    }
  }
}
#endif

// ---- Telemetry --------------------------------------------------------------
void appendField(char *buf, size_t size, const char *key, const char *value) {
  size_t len = strlen(buf);
  snprintf(buf + len, size - len, "%s%s=%s", len ? "," : "", key, value);
}

#if HAS_DHT
const unsigned long DHT_EVERY_MS = 10000UL;
unsigned long lastDhtMs = 0;
float dhtT = NAN;
float dhtH = NAN;
#endif

void pollLink();

// Sending blocks reception (SoftwareSerial, and the half-duplex radio), so
// if a frame from the gateway has started arriving, take it in first.
void waitForQuietLink() {
  unsigned long start = millis();
  while ((rxLen > 0 || LINK.available()) && millis() - start < 400) {
    pollLink();
  }
}

void sendTelemetry() {
  waitForQuietLink();
  char fields[96] = "";
  char num[12];
  uint8_t faults = stickyFaults;

#if HAS_SOIL
  itoa(readSoilRaw(), num, 10);
  appendField(fields, sizeof(fields), "SR", num);
#endif

#if HAS_DHT
  // Reading the DHT11 blocks interrupts for a few ms, which garbles any
  // command arriving on SoftwareSerial at that moment; temperature and
  // humidity change slowly, so read them at most every DHT_EVERY_MS.
  unsigned long nowMs = millis();
  if (lastDhtMs == 0 || nowMs - lastDhtMs >= DHT_EVERY_MS) {
    lastDhtMs = nowMs == 0 ? 1 : nowMs;
    dhtT = dht.readTemperature();
    dhtH = dht.readHumidity();
  }
  float t = dhtT;
  float h = dhtH;
  if (isnan(t) || isnan(h)) {
    faults |= FAULT_DHT;
    appendField(fields, sizeof(fields), "T", "NA");
    appendField(fields, sizeof(fields), "H", "NA");
  } else {
    dtostrf(t, 0, 1, num);
    appendField(fields, sizeof(fields), "T", num);
    dtostrf(h, 0, 1, num);
    appendField(fields, sizeof(fields), "H", num);
  }
#endif

#if HAS_TANK
  float d = readDistanceCm();
  lastDistanceCm = d;
  if (d < 0) {
    faults |= FAULT_ULTRASONIC;
    appendField(fields, sizeof(fields), "D", "NA");
  } else {
    dtostrf(d, 0, 1, num);
    appendField(fields, sizeof(fields), "D", num);
  }
#endif

#if HAS_PUMP
  appendField(fields, sizeof(fields), "P", pumps[0].on ? "1" : "0");
#endif
#if PUMP_COUNT_IS_2
  appendField(fields, sizeof(fields), "P2", pumps[1].on ? "1" : "0");
#endif

#if HAS_BATTERY
  float volts = readBatteryV();
  if (volts < 2.0f) {
    appendField(fields, sizeof(fields), "BV", "NA");  // nothing connected to A6
  } else {
    dtostrf(volts, 0, 2, num);
    appendField(fields, sizeof(fields), "BV", num);
  }
#endif

  itoa(faults, num, 10);
  appendField(fields, sizeof(fields), "F", num);
  ultoa(millis() / 1000UL, num, 10);
  appendField(fields, sizeof(fields), "UP", num);

  waitForQuietLink();
  sendFrame("TEL", fields);
  stickyFaults = 0;
}

// ---- Command handling -------------------------------------------------------
// Returns pointer to the value of key in "K=V,K=V" list, or NULL.
// The list is modified in place by the caller's tokenizer, so we search a copy.
bool findField(const char *fields, const char *key, char *out, size_t outSize) {
  size_t keyLen = strlen(key);
  const char *p = fields;
  while (p && *p) {
    if (strncmp(p, key, keyLen) == 0 && p[keyLen] == '=') {
      const char *v = p + keyLen + 1;
      size_t n = strcspn(v, ",");
      if (n >= outSize) n = outSize - 1;
      memcpy(out, v, n);
      out[n] = '\0';
      return true;
    }
    p = strchr(p, ',');
    if (p) p++;
  }
  return false;
}

void handleCmd(uint16_t seq, const char *fields, bool *ok, const char **err) {
#if HAS_PUMP
  char val[8];
  uint8_t index = 0;
  if (!findField(fields, "PUMP", val, sizeof(val))) {
    if (!findField(fields, "PUMP2", val, sizeof(val))) { *ok = false; *err = "ARG"; return; }
    index = 1;
  }
  if (index >= PUMP_COUNT) { *ok = false; *err = "CAP"; return; }
  if (val[0] == '0') {
    pumpStop(pumps[index], 0);
    return;
  }
  if (!findField(fields, "DUR", val, sizeof(val))) { *ok = false; *err = "ARG"; return; }
  long dur = atol(val);
  if (dur < 1 || dur > (long)MAX_LEASE_S) { *ok = false; *err = "ARG"; return; }
  if (tankIsDry()) { *ok = false; *err = "DRY"; return; }
  pumpStart(pumps[index], (unsigned long)dur);
#else
  *ok = false;
  *err = "CAP";
#endif
}

void handleCfg(const char *fields, bool *ok, const char **err) {
  char val[8];
  bool changed = false;
  if (findField(fields, "INT", val, sizeof(val))) {
    long v = atol(val);
    if (v < 2 || v > 3600) { *ok = false; *err = "ARG"; return; }
    settings.intervalS = (uint16_t)v;
    reportWaitMs = v * 1000UL;  // from now on, not after the old wait
    changed = true;
  }
  if (findField(fields, "DRY", val, sizeof(val))) {
    long v = atol(val);
    if (v < 0 || v > 1000) { *ok = false; *err = "ARG"; return; }
    settings.dryCutoffCm = (uint16_t)v;
    changed = true;
  }
  if (!changed) { *ok = false; *err = "ARG"; return; }
  saveSettings();
}

#if CAN_SLEEP
// Never shortens the time that is already promised.
void stayAwake(unsigned long ms) {
  unsigned long now = millis();
  unsigned long used = now - awakeSinceMs;
  if (used < awakeForMs && awakeForMs - used >= ms) return;
  awakeSinceMs = now;
  awakeForMs = ms;
}
#endif

void handleLine(char *line) {
  char *start = strchr(line, '$');
  if (!start) return;
  start++;
  char *star = strrchr(start, '*');
  if (!star || strlen(star) < 3) return;

  size_t bodyLen = star - start;
  char ckText[3] = {star[1], star[2], '\0'};
  if ((uint8_t)strtoul(ckText, NULL, 16) != xorChecksum(start, bodyLen)) {
    debug("bad checksum");
    return;
  }
  *star = '\0';

  // Header: TYPE,NODE,SEQ[,fields]
  char *type = start;
  char *node = strchr(type, ',');
  if (!node) return;
  *node++ = '\0';
  char *seqText = strchr(node, ',');
  if (!seqText) return;
  *seqText++ = '\0';
  char *fields = strchr(seqText, ',');
  if (fields) *fields++ = '\0';
  else fields = (char *)"";

  if (strcmp(node, NODE_ID) != 0 && strcmp(node, "*") != 0) return;
  uint16_t seq = (uint16_t)strtoul(seqText, NULL, 10);
#if CAN_SLEEP
  stayAwake(AWAKE_AFTER_COMMAND_MS);  // more may follow, or a retry if our answer is lost
#endif

  if (strcmp(type, "PING") == 0) {
    sendHello();
    return;
  }

  bool isCmd = strcmp(type, "CMD") == 0;
  bool isCfg = strcmp(type, "CFG") == 0;
  if (!isCmd && !isCfg) return;

  // Retry of the frame we already applied: acknowledge again, don't re-apply.
  if ((long)seq == lastGatewaySeq) {
    sendAck(seq, lastAckOk, lastAckErr);
    return;
  }

  bool ok = true;
  const char *err = "";
  if (isCmd) handleCmd(seq, fields, &ok, &err);
  else handleCfg(fields, &ok, &err);

  lastGatewaySeq = seq;
  lastAckOk = ok;
  strncpy(lastAckErr, err, sizeof(lastAckErr) - 1);
  lastAckErr[sizeof(lastAckErr) - 1] = '\0';
  sendAck(seq, ok, err);
}

void pollLink() {
  while (LINK.available()) {
    char c = (char)LINK.read();
    lastRxMs = millis();
    if (c == '\r') continue;
    if (c == '\n') {
      if (!rxOverflow && rxLen > 0) {
        rxBuf[rxLen] = '\0';
        handleLine(rxBuf);
      }
      rxLen = 0;
      rxOverflow = false;
    } else if (rxLen < FRAME_MAX) {
      rxBuf[rxLen++] = c;
    } else {
      rxOverflow = true;
    }
  }
}

// ---- Sleep ------------------------------------------------------------------
#if CAN_SLEEP
extern volatile unsigned long timer0_millis;  // the counter behind millis()
volatile bool wdtFired = false;
uint16_t wdtSecondMs = 1000;                  // real length of the watchdog's "1 s"

ISR(WDT_vect) { wdtFired = true; }

// The watchdog timer is the only clock that runs in deep sleep. Here it only
// wakes the chip; it never resets it. `period`: 6 = 1 s, 7 = 2 s, 8 = 4 s, 9 = 8 s.
void wdtStart(uint8_t period) {
  uint8_t bits = _BV(WDIE) | (period & 7) | (period & 8 ? _BV(WDP3) : 0);
  cli();
  wdt_reset();
  wdtFired = false;
  MCUSR &= ~_BV(WDRF);
  WDTCSR = _BV(WDCE) | _BV(WDE);
  WDTCSR = bits;
  sei();
}

// The watchdog's clock is up to 10 % off, so it is compared with the crystal.
void calibrateWdt() {
  unsigned long start = millis();
  wdtStart(6);
  while (!wdtFired && millis() - start < 1500) {}
  wdt_disable();
  unsigned long ms = millis() - start;
  if (wdtFired && ms > 700 && ms < 1400) wdtSecondMs = ms;
}

void deepSleep(uint8_t period) {
  wdtStart(period);
  set_sleep_mode(SLEEP_MODE_PWR_DOWN);
  while (true) {
    cli();
    if (wdtFired) break;
    sleep_enable();
    sleep_bod_disable();
    sei();
    sleep_cpu();      // the instruction after sei() always runs: no wake-up is missed
    sleep_disable();
  }
  // millis() stood still: add the time that has passed.
  timer0_millis += (unsigned long)wdtSecondMs << (period - 6);
  sei();
  wdt_disable();
}

bool maySleep() {
  return settings.intervalS >= SLEEP_FROM_S && lastReportMs != 0 && rxLen == 0 &&
         !LINK.available() && millis() - awakeSinceMs >= awakeForMs;
}

// Sleeps until the next report is due. Radio and chip sleep together.
void sleepUntilReport() {
  unsigned long used = millis() - lastReportMs;
  if (used + 2 * wdtSecondMs >= reportWaitMs) return;  // not worth it
  debug("sleeping");
  Serial.flush();
  LINK.stopListening();
  e220Sleep(LORA_M0_PIN, LORA_M1_PIN);
  uint8_t adc = ADCSRA;
  ADCSRA = 0;
  for (;;) {
    used = millis() - lastReportMs;
    if (used >= reportWaitMs) break;
    unsigned long left = reportWaitMs - used;
    uint8_t period = 9;
    while (period > 6 && ((unsigned long)wdtSecondMs << (period - 6)) > left) period--;
    if (wdtSecondMs > left) break;
    deepSleep(period);
  }
  ADCSRA = adc;
  e220Wake(LORA_M0_PIN, LORA_M1_PIN);
  LINK.listen();
}
#endif

// ---- Arduino entry points -----------------------------------------------------
void setup() {
#if LINK_LORA
  loraSerial.release();  // no 5 V on the radio's RXD (see e220.h)
#endif
#if HAS_PUMP
  // Pumps off before anything else. The level is set before the pin becomes an
  // output: the other way round, a relay that switches on LOW would click on.
  for (Pump &pump : pumps) {
    setRelay(pump.pin, false);
    pinMode(pump.pin, OUTPUT);
  }
#endif
#if HAS_SOIL
  // The first readings after a reset were up to 25 % too high for about 1 s.
  // Start that now, long before the first report. (Seen without a probe on the
  // sensor board; to be checked again with one.)
  analogRead(SOIL_PIN);
#endif
  Serial.begin(LINK_BAUD);
#if LINK_LORA
  loraSerial.begin(LINK_BAUD);
  if (e220Configure(loraSerial, LORA_M0_PIN, LORA_M1_PIN) < 0) {
    debug("E220 did not answer - check wiring");
  }
#endif
#if HAS_TANK
  pinMode(TRIG_PIN, OUTPUT);
  pinMode(ECHO_PIN, INPUT);
#endif
#if HAS_DHT
  dht.begin();
#endif
  loadSettings();
  delay(1500);  // let sensors settle and the host open the port
#if IS_SOIL_NODE
  // A different random sequence on every node, also when all get power together.
  uint16_t seed = 0;
  for (const char *p = NODE_ID; *p; p++) seed = seed * 31 + *p;
  randomSeed(seed);
  delay(REPORT_EXTRA_MS + random(REPORT_RANDOM_MS));
#endif
#if CAN_SLEEP
  calibrateWdt();
  awakeSinceMs = millis();
#endif
  debug("NeerMithran node " NODE_ID " v" FW_VERSION " ready");
#if LINK_LORA
  // The E220 swallows the first 9 bytes it gets after its settings were read
  // (measured), which broke every HELLO. Give it blank lines to swallow.
  for (uint8_t i = 0; i < 12; i++) LINK.write('\n');
#endif
  sendHello();
}

void loop() {
  pollLink();
  // A partial frame with no end for a while is noise: drop it.
  if (rxLen > 0 && millis() - lastRxMs > 500) {
    rxLen = 0;
    rxOverflow = false;
  }
#if HAS_PUMP
  checkPumpSafety();
#endif

  unsigned long now = millis();
  if (lastReportMs == 0 || now - lastReportMs >= reportWaitMs) {
    lastReportMs = now == 0 ? 1 : now;
    reportWaitMs = settings.intervalS * 1000UL;
#if IS_SOIL_NODE
    reportWaitMs += REPORT_EXTRA_MS + random(REPORT_RANDOM_MS);
#endif
    sendTelemetry();
#if CAN_SLEEP
    stayAwake(LISTEN_MS);
#endif
  }
#if CAN_SLEEP
  if (maySleep()) sleepUntilReport();
#endif
}
