/*
  Smart Refrigerator - ESP32
  Sensor : DS18B20 (GPIO4), Reed switch (GPIO13), MQ-2 (GPIO34 via pembagi 10k/20k)
  Aktuator: Buzzer (GPIO25 via transistor), LED hijau 14 / merah 27 / kuning 26
  Tampilan: LCD 16x2 + modul I2C (SDA = GPIO21, SCL = GPIO22, alamat 0x27)
  Library (Library Manager): OneWire, DallasTemperature, PubSubClient, ArduinoJson v7,
                             LiquidCrystal I2C (Frank de Brabander)
  Board  : ESP32 Dev Module

  Topik MQTT (base = v1/refrigerator/<DEVICE_ID>/)
    telemetry   perangkat -> broker  data sensor + status alarm
    status      perangkat -> broker  "online"/"offline" (retained, offline = Last Will)
    config      perangkat -> broker  ambang batas yang sedang berlaku (retained)
    attributes  broker -> perangkat  {"temp_min":2,"temp_max":8,"door_max_s":30,"gas_warn":130,"gas_max":160}
    cmd         broker -> perangkat  {"cmd":"mute","minutes":10} | unmute | status | calibrate
*/
#include <WiFi.h>
#include <WiFiClientSecure.h>
#include <PubSubClient.h>
#include <OneWire.h>
#include <DallasTemperature.h>
#include <ArduinoJson.h>
#include <Preferences.h>
#include <time.h>
#include <Wire.h>
#include <LiquidCrystal_I2C.h>

// ====== ISI BAGIAN INI ======
const char* WIFI_SSID = "GANTI_NAMA_WIFI";
const char* WIFI_PASS = "GANTI_PASSWORD_WIFI";
const char* MQTT_HOST = "capybara.lmq.cloudamqp.com";
const int   MQTT_PORT = 8883;                 // MQTTS (TLS)
const char* MQTT_USER = "ikjwplle:ikjwplle";  // format vhost:username dari CloudAMQP
const char* MQTT_PASS = "GANTI_DENGAN_PASSWORD_BROKER_BARU";
#define DEVICE_ID "device_001"
// ============================

#define BASE "v1/refrigerator/" DEVICE_ID "/"
#define PIN_DS    4
#define PIN_REED  13
#define PIN_GAS   34
#define PIN_BUZZ  25      // GPIO12 = strapping pin, hindari untuk buzzer
#define PIN_LED_G 14
#define PIN_LED_R 27
#define PIN_LED_Y 26
const uint32_t WARMUP_MS = 180000, TEMP_HOLD_MS = 60000, GAS_HOLD_MS = 60000;

struct Sample { float t; int raw; float idx; bool door; uint32_t up, ts; };
struct Cfg { float tmin, tmax, gwarn, gmax, base; int doorMax; } cfg;

WiFiClientSecure net;
PubSubClient mqtt(net);
OneWire ow(PIN_DS);
DallasTemperature ds(&ow);
Preferences pref;
LiquidCrystal_I2C lcd(0x27, 16, 2);               // jika layar kosong, coba alamat 0x3F

#define BUF_N 60                                  // buffer offline: 60 sampel (~10 menit)
Sample ring[BUF_N]; int rHead = 0, rCount = 0;

volatile bool doorChanged = false; volatile uint32_t isrAt = 0;
bool doorOpen = false; uint32_t doorSince = 0, doorTotalS = 0; int doorCount = 0, lastDay = -1;
float temp = NAN, gasIdx = 100; int gasRaw = 0;
const char* gst = "WARMUP"; const char* alarmType = "NONE"; const char* prevAlarm = "NONE";
uint32_t tempBad = 0, gasBad = 0, muteUntil = 0, tSample = 0, tGas = 0;

// ---------- konfigurasi tersimpan (NVS) ----------
void loadCfg() {
  pref.begin("fridge", false);
  cfg = { pref.getFloat("tmin", 2), pref.getFloat("tmax", 8), pref.getFloat("gwarn", 130),
          pref.getFloat("gmax", 160), pref.getFloat("base", 0), (int)pref.getInt("door", 30) };
}
void saveCfg() {
  pref.putFloat("tmin", cfg.tmin); pref.putFloat("tmax", cfg.tmax); pref.putFloat("gwarn", cfg.gwarn);
  pref.putFloat("gmax", cfg.gmax); pref.putFloat("base", cfg.base); pref.putInt("door", cfg.doorMax);
}
void publishConfig() {
  JsonDocument d; char o[220];
  d["temp_min"] = cfg.tmin; d["temp_max"] = cfg.tmax; d["gas_warn"] = cfg.gwarn;
  d["gas_max"] = cfg.gmax; d["door_max_s"] = cfg.doorMax; d["gas_base"] = cfg.base;
  serializeJson(d, o);
  mqtt.publish(BASE "config", o, true);
}

// ---------- util ----------
bool isMuted() { return muteUntil && (int32_t)(muteUntil - millis()) > 0; }
uint32_t nowTs() { time_t n = time(nullptr); return n > 1700000000 ? (uint32_t)n : 0; }
void IRAM_ATTR onDoor() { isrAt = millis(); doorChanged = true; }   // ISR hanya set flag

// ---------- publish ----------
void publishSample(const Sample& s, bool buffered) {
  JsonDocument d; char o[420];
  if (isnan(s.t)) d["temperature"] = nullptr; else d["temperature"] = roundf(s.t * 10) / 10;
  d["door_status"] = s.door ? "OPEN" : "CLOSED";
  d["gas_raw"] = s.raw; d["gas_index"] = roundf(s.idx * 10) / 10; d["uptime"] = s.up; d["ts"] = s.ts;
  if (buffered) d["buffered"] = true;
  else {
    uint32_t cur = doorOpen ? (millis() - doorSince) / 1000 : 0;
    d["gas_status"] = gst; d["door_open_s"] = cur; d["door_count"] = doorCount;
    d["door_total_s"] = doorTotalS + cur; d["alarm"] = alarmType; d["muted"] = isMuted();
  }
  serializeJson(d, o);
  mqtt.publish(BASE "telemetry", o);
}
void pushBuf(const Sample& s) {
  ring[(rHead + rCount) % BUF_N] = s;
  if (rCount < BUF_N) rCount++; else rHead = (rHead + 1) % BUF_N;
}
void flushBuf() {
  while (rCount > 0 && mqtt.connected()) {
    publishSample(ring[rHead], true); rHead = (rHead + 1) % BUF_N; rCount--;
    mqtt.loop(); delay(30);
  }
}
void sendLive() {
  Sample s = { temp, gasRaw, gasIdx, doorOpen, millis() / 1000, nowTs() };
  if (mqtt.connected()) publishSample(s, false); else pushBuf(s);
}

// ---------- MQTT ----------
void onMsg(char* topic, byte* p, unsigned int len) {
  JsonDocument d;
  if (deserializeJson(d, p, len)) return;
  String tp = topic;
  if (tp.endsWith("/attributes")) {
    cfg.tmin = d["temp_min"] | cfg.tmin;   cfg.tmax = d["temp_max"] | cfg.tmax;
    cfg.gwarn = d["gas_warn"] | cfg.gwarn; cfg.gmax = d["gas_max"] | cfg.gmax;
    cfg.doorMax = d["door_max_s"] | cfg.doorMax;
    saveCfg(); publishConfig();
  } else if (tp.endsWith("/cmd")) {
    String c = d["cmd"] | "";
    if (c == "mute") muteUntil = millis() + (uint32_t)(d["minutes"] | 5) * 60000UL;
    else if (c == "unmute") muteUntil = 0;
    else if (c == "calibrate") { cfg.base = gasRaw; saveCfg(); publishConfig(); }
    sendLive();                             // c == "status" hanya memicu kirim ulang
  }
}
void mqttConnect() {
  static uint32_t lastAttempt = 0;

  if (mqtt.connected()) return;
  if (WiFi.status() != WL_CONNECTED) return;
  if (millis() - lastAttempt < 5000) return;
  lastAttempt = millis();

  Serial.print("[MQTT] Menghubungkan ke ");
  Serial.print(MQTT_HOST);
  Serial.print(":");
  Serial.println(MQTT_PORT);

  bool ok = mqtt.connect(
    "esp32-" DEVICE_ID,
    MQTT_USER,
    MQTT_PASS,
    BASE "status",
    1,
    true,
    "offline"
  );

  if (ok) {
    Serial.println("[MQTT] BERHASIL TERHUBUNG ke CloudAMQP");
    mqtt.publish(BASE "status", "online", true);
    mqtt.subscribe(BASE "attributes", 1);
    mqtt.subscribe(BASE "cmd", 1);
    publishConfig();
    flushBuf();
  } else {
    int state = mqtt.state();
    Serial.print("[MQTT] GAGAL, kode=");
    Serial.print(state);
    Serial.print(" (");
    switch (state) {
      case -4: Serial.println("timeout"); break;
      case -3: Serial.println("connection lost"); break;
      case -2: Serial.println("network/host/port gagal"); break;
      case -1: Serial.println("disconnected"); break;
      case  1: Serial.println("protocol version ditolak"); break;
      case  2: Serial.println("client ID ditolak"); break;
      case  3: Serial.println("broker unavailable"); break;
      case  4: Serial.println("username/password salah"); break;
      case  5: Serial.println("akses ditolak / tidak diizinkan"); break;
      default: Serial.println("kode tidak dikenal"); break;
    }
  }
}

// ---------- sensor ----------
void readTemp() {
  ds.requestTemperatures();
  float t = ds.getTempCByIndex(0);
  temp = (t == DEVICE_DISCONNECTED_C) ? NAN : t;
}
void readGas() {                                   // moving average 5 sampel
  static int b[5], i = 0, n = 0;
  b[i] = analogRead(PIN_GAS); i = (i + 1) % 5; if (n < 5) n++;
  long s = 0; for (int k = 0; k < n; k++) s += b[k];
  gasRaw = s / n;
}
void handleDoor() {                                // debounce 50 ms
  if (!doorChanged || millis() - isrAt < 50) return;
  doorChanged = false;
  bool op = digitalRead(PIN_REED) == HIGH;         // HIGH = magnet jauh = pintu terbuka
  if (op == doorOpen) return;
  doorOpen = op;
  if (op) { doorSince = millis(); doorCount++; }
  else doorTotalS += (millis() - doorSince) / 1000;
  sendLive();
}
void checkDay() {                                  // reset hitungan pintu tiap ganti hari
  struct tm t;
  if (!getLocalTime(&t, 0)) return;
  if (lastDay != t.tm_yday) { if (lastDay != -1) { doorCount = 0; doorTotalS = 0; } lastDay = t.tm_yday; }
}

// ---------- logika alarm (jalan lokal, tanpa internet) ----------
void evaluate() {
  uint32_t now = millis();
  bool warm = now < WARMUP_MS;
  if (!warm && cfg.base <= 0 && gasRaw > 0) { cfg.base = gasRaw; saveCfg(); publishConfig(); }  // baseline otomatis pertama
  gasIdx = cfg.base > 0 ? gasRaw * 100.0f / cfg.base : 100;
  if (warm) { gst = "WARMUP"; gasBad = 0; }
  else if (gasIdx >= cfg.gmax) { if (!gasBad) gasBad = now; gst = (now - gasBad >= GAS_HOLD_MS) ? "BUSUK" : "WASPADA"; }
  else { gasBad = 0; gst = gasIdx >= cfg.gwarn ? "WASPADA" : "NORMAL"; }

  bool hi = !isnan(temp) && temp > cfg.tmax, lo = !isnan(temp) && temp < cfg.tmin;
  if (hi || lo) { if (!tempBad) tempBad = now; } else tempBad = 0;
  const char* a = "NONE";
  if (tempBad && now - tempBad >= TEMP_HOLD_MS) a = hi ? "SUHU_TINGGI" : "SUHU_RENDAH";
  if (doorOpen && (now - doorSince) / 1000 >= (uint32_t)cfg.doorMax) a = "PINTU_LAMA";
  if (!strcmp(gst, "BUSUK")) a = "GAS_BUSUK";
  alarmType = a;
}
void actuate() {
  uint32_t now = millis();
  bool alarm = strcmp(alarmType, "NONE") != 0;
  digitalWrite(PIN_BUZZ, alarm && !isMuted() && ((now / 500) % 2));
  digitalWrite(PIN_LED_R, alarm);
  digitalWrite(PIN_LED_G, !alarm && (mqtt.connected() || (now / 1000) % 2));   // kedip = offline
  bool y = !strcmp(gst, "WARMUP") ? ((now / 300) % 2) : !strcmp(gst, "WASPADA");
  digitalWrite(PIN_LED_Y, y);
}

// ---------- LCD 16x2 ----------
// Baris 1: suhu + status pintu. Baris 2: alarm aktif, atau indeks gas. Karakter terakhir: * = terhubung MQTT, - = offline
void updateLcd() {
  char l1[24], l2[24], o1[17], o2[17];
  if (isnan(temp)) snprintf(l1, sizeof l1, "--.-C Pt:%s", doorOpen ? "BUKA" : "TUTUP");
  else snprintf(l1, sizeof l1, "%.1fC Pt:%s", temp, doorOpen ? "BUKA" : "TUTUP");
  if (strcmp(alarmType, "NONE")) snprintf(l2, sizeof l2, "!%s", alarmType);
  else snprintf(l2, sizeof l2, "G:%.0f%% %s", gasIdx, gst);
  snprintf(o1, sizeof o1, "%-16s", l1);
  snprintf(o2, sizeof o2, "%-15s%c", l2, mqtt.connected() ? '*' : '-');
  lcd.setCursor(0, 0); lcd.print(o1);
  lcd.setCursor(0, 1); lcd.print(o2);
}

void setup() {
  Serial.begin(115200);
  Wire.begin(21, 22); lcd.init(); lcd.backlight();
  lcd.print("Smart Kulkas"); lcd.setCursor(0, 1); lcd.print("Memulai...");
  pinMode(PIN_REED, INPUT_PULLUP);
  pinMode(PIN_BUZZ, OUTPUT); pinMode(PIN_LED_G, OUTPUT); pinMode(PIN_LED_R, OUTPUT); pinMode(PIN_LED_Y, OUTPUT);
  loadCfg(); ds.begin(); ds.setResolution(12);
  doorOpen = digitalRead(PIN_REED) == HIGH; doorSince = millis();
  attachInterrupt(digitalPinToInterrupt(PIN_REED), onDoor, CHANGE);
  WiFi.mode(WIFI_STA);
  WiFi.setSleep(false);
  WiFi.setAutoReconnect(true);
  WiFi.begin(WIFI_SSID, WIFI_PASS);
  Serial.print("[WiFi] Menghubungkan ke: ");
  Serial.println(WIFI_SSID);
  configTime(7 * 3600, 0, "pool.ntp.org", "time.google.com");   // WIB
  net.setInsecure();                 // terenkripsi tapi sertifikat tidak diverifikasi; produksi: net.setCACert(ISRG Root X1)
  mqtt.setServer(MQTT_HOST, MQTT_PORT);
  mqtt.setBufferSize(512);           // default 256 byte memotong JSON -> pesan gagal terkirim
  mqtt.setCallback(onMsg); mqtt.setKeepAlive(30);
  readGas(); readTemp();
}

void loop() {
  uint32_t now = millis();
  static uint32_t lastWiFiLog = 0;
  if (now - lastWiFiLog >= 10000) {
    lastWiFiLog = now;
    if (WiFi.status() == WL_CONNECTED) {
      Serial.print("[WiFi] Terhubung, IP: ");
      Serial.println(WiFi.localIP());
    } else {
      Serial.println("[WiFi] Belum terhubung; mencoba koneksi ulang...");
      WiFi.reconnect();
    }
  }
  mqttConnect(); mqtt.loop(); handleDoor();
  if (now - tGas >= 2000) { tGas = now; readGas(); }
  bool tick = now - tSample >= 10000;
  if (tick) { tSample = now; readTemp(); checkDay(); }
  evaluate(); actuate();
  static uint32_t tLcd = 0;
  if (now - tLcd >= 1000) { tLcd = now; updateLcd(); }
  if (tick || strcmp(prevAlarm, alarmType)) {
    prevAlarm = alarmType; sendLive();
    Serial.printf("T=%.1f door=%s gas=%d (%.0f%%) %s alarm=%s\n", temp, doorOpen ? "OPEN" : "CLOSED", gasRaw, gasIdx, gst, alarmType);
  }
  delay(10);
}
