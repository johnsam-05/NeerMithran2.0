// NeerMithran 2.0 — field node firmware (Arduino Nano)
//
// Reads soil moisture, DHT11 and ultrasonic tank level, drives the pump
// relay, and talks to the gateway using the NeerMithran Link Protocol
// (docs/protocol.md). The same code works over USB or an E220 LoRa module;
// see LINK_LORA in config.h.

#include <EEPROM.h>
#include "config.h"

#if HAS_DHT
#include <DHT.h>
DHT dht(DHT_PIN, DHT11);
#endif

#if LINK_LORA
#include <SoftwareSerial.h>
#include "e220.h"
SoftwareSerial loraSerial(LORA_RX_PIN, LORA_TX_PIN);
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
bool pumpOn = false;
unsigned long pumpLeaseEndMs = 0;
unsigned long pumpStartMs = 0;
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
  char fields[80];
  char caps[24] = "";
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
int readSoilRaw() {
  long sum = 0;
  for (uint8_t i = 0; i < 8; i++) {
    sum += analogRead(SOIL_PIN);
    delay(2);
  }
  return (int)(sum / 8);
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

// ---- Pump -------------------------------------------------------------------
void setRelay(bool on) {
#if HAS_PUMP
  digitalWrite(RELAY_PIN, (on == (bool)RELAY_ACTIVE_HIGH) ? HIGH : LOW);
#endif
}

bool tankIsDry() {
  return settings.dryCutoffCm > 0 && lastDistanceCm > 0 &&
         lastDistanceCm > settings.dryCutoffCm;
}

void pumpStop(uint8_t reasonFault) {
  if (!pumpOn) return;
  pumpOn = false;
  setRelay(false);
  stickyFaults |= reasonFault;
  debug("pump OFF");
  lastReportMs = 0;  // report the change right away
}

void pumpStart(unsigned long durS) {
  unsigned long now = millis();
  if (!pumpOn) {
    pumpOn = true;
    pumpStartMs = now;
    setRelay(true);
    debug("pump ON");
    lastReportMs = 0;
  }
  pumpLeaseEndMs = now + durS * 1000UL;
}

// While the pump runs, the tank level is checked every few seconds no matter
// how long the report interval is, so the dry cut-off reacts quickly.
const unsigned long PUMP_TANK_CHECK_MS = 2000UL;
unsigned long lastTankCheckMs = 0;

void checkPumpSafety() {
  if (!pumpOn) return;
  unsigned long now = millis();
#if HAS_TANK
  if (now - lastTankCheckMs >= PUMP_TANK_CHECK_MS) {
    lastTankCheckMs = now;
    float d = readDistanceCm();
    if (d > 0) lastDistanceCm = d;
  }
#endif
  if ((long)(now - pumpLeaseEndMs) >= 0) {
    debug("lease expired");
    pumpStop(0);
  } else if (now - pumpStartMs >= MAX_CONTINUOUS_RUN_S * 1000UL) {
    pumpStop(FAULT_MAX_RUN);
  } else if (tankIsDry()) {
    pumpStop(FAULT_TANK_DRY);
  }
}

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
  appendField(fields, sizeof(fields), "P", pumpOn ? "1" : "0");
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
  if (!findField(fields, "PUMP", val, sizeof(val))) { *ok = false; *err = "ARG"; return; }
  if (val[0] == '0') {
    pumpStop(0);
    return;
  }
  if (!findField(fields, "DUR", val, sizeof(val))) { *ok = false; *err = "ARG"; return; }
  long dur = atol(val);
  if (dur < 1 || dur > (long)MAX_LEASE_S) { *ok = false; *err = "ARG"; return; }
  if (tankIsDry()) { *ok = false; *err = "DRY"; return; }
  pumpStart((unsigned long)dur);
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

// ---- Arduino entry points -----------------------------------------------------
void setup() {
#if HAS_PUMP
  pinMode(RELAY_PIN, OUTPUT);
  setRelay(false);  // pump off before anything else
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
  debug("NeerMithran node " NODE_ID " v" FW_VERSION " ready");
  sendHello();
}

void loop() {
  pollLink();
  // A partial frame with no end for a while is noise: drop it.
  if (rxLen > 0 && millis() - lastRxMs > 500) {
    rxLen = 0;
    rxOverflow = false;
  }
  checkPumpSafety();

  unsigned long now = millis();
  if (lastReportMs == 0 || now - lastReportMs >= settings.intervalS * 1000UL) {
    lastReportMs = now == 0 ? 1 : now;
    sendTelemetry();
  }
}
