# -Proyek-Internet-of-Things-IoT-
RANCANGAN ARSITEKTUR SMART REFRIGERATOR SISTEM PEMANTAUAN KONDISI KULKAS CERDAS  BERBASIS IOT DENGAN PERINGATAN SUHU DAN PINTU SECARA REAL-TIME
SMART KULKAS + CLOUDAMQP + INFLUXDB CLOUD 2.x
================================================

ISI PAKET
- smart_fridge.ino : program Arduino ESP32 ASLI; disalin tanpa perubahan.
- index.html       : dashboard asli + tab riwayat InfluxDB dan ekspor CSV.
- backend.py       : Python MQTT subscriber, penulis/pembaca InfluxDB, REST API, server dashboard.
- requirements.txt : library Python.
- .env.example    : contoh konfigurasi rahasia.
- run_windows.bat : instalasi dan menjalankan di Windows.

ARSITEKTUR
ESP32 (Arduino) --MQTTS 8883--> CloudAMQP/LavinMQ
                                  |--WSS 443 /ws/mqtt--> browser dashboard (data live + kontrol)
                                  |--MQTTS 8883--> backend Python --> InfluxDB Cloud 2.x
Dashboard browser --HTTP API lokal--> backend Python --> InfluxDB Cloud 2.x

PENTING: Arduino .ino dipertahankan apa adanya. Backend mengikuti topik dan payload aktual:
v1/refrigerator/device_001/telemetry
v1/refrigerator/device_001/status
v1/refrigerator/device_001/config

1. SIAPKAN INFLUXDB CLOUD 2.x
- Buat akun/organisasi InfluxDB Cloud yang menyediakan InfluxDB 2.x API.
- Buat Bucket bernama smart-kulkas (atau nama lain, lalu samakan di .env).
- Buat API Token dengan izin Read dan Write untuk bucket tersebut.
- Salin URL region, Organization, Bucket, dan Token.
  URL harus berupa URL API region, misalnya https://<region>.aws.cloud2.influxdata.com.
- Token jangan ditempel ke HTML, jangan dikirim ke orang lain, dan jangan commit file .env.

2. SIAPKAN FILE .env
- Salin .env.example menjadi .env (tanpa ekstensi .txt).
- Isi MQTT_USERNAME dengan username CloudAMQP yang dipakai ESP32 (format vhost:username).
- Isi MQTT_PASSWORD dengan password broker terbaru.
- Isi INFLUX_URL, INFLUX_ORG, INFLUX_BUCKET, dan INFLUX_TOKEN.
- DEVICE_ID harus sama dengan #define DEVICE_ID di smart_fridge.ino.
- MQTT_BASE_TOPIC harus sama dengan topik BASE di .ino.

3. JALANKAN BACKEND DI WINDOWS / VS CODE
Cara termudah: klik dua kali run_windows.bat.
Atau terminal VS Code:
  py -m venv .venv
  .venv\Scripts\activate
  pip install -r requirements.txt
  copy .env.example .env
  (edit .env terlebih dahulu)
  python backend.py
Buka dashboard melalui http://127.0.0.1:5000
JANGAN membuka index.html langsung dengan file:// untuk mode database; gunakan alamat di atas.

4. JALANKAN ESP32
- Buka smart_fridge.ino di Arduino IDE.
- Isi WIFI_SSID, WIFI_PASS, dan MQTT_PASS pada bagian konfigurasi Arduino.
- MQTT_HOST, MQTT_PORT 8883, MQTT_USER, dan DEVICE_ID disamakan dengan .env.
- Upload ke ESP32. Library Arduino yang diperlukan tetap seperti komentar di .ino:
  OneWire, DallasTemperature, PubSubClient, ArduinoJson v7, LiquidCrystal_I2C.
- Serial Monitor 115200.

5. UJI
- Pastikan log backend menunjukkan InfluxDB Cloud terhubung.
- Pastikan log backend menunjukkan Backend terhubung ke CloudAMQP.
- Pastikan dashboard menunjukkan Broker: terhubung dan Perangkat: online.
- Data baru masuk ke InfluxDB setiap kali ESP32 publish telemetry (normalnya sekitar 10 detik, atau saat pintu/alarm berubah).
- Tab Riwayat Database mengambil data tersimpan dari InfluxDB. Pilih rentang waktu lalu klik Muat riwayat.
- Tombol ekspor menghasilkan CSV yang dapat dibuka di Excel.

6. API YANG DISEDIAKAN
GET /api/health
GET /api/history?start=-24h&stop=now()&limit=1000
GET /api/events?start=-7d&stop=now()&limit=500
GET /api/export.csv?type=telemetry&start=-24h&stop=now()
GET /api/export.csv?type=events&start=-7d&stop=now()

7. CATATAN PENTING
- Backend harus tetap berjalan agar data MQTT baru disimpan ke InfluxDB. Dashboard dapat ditutup; penyimpanan akan tetap berjalan selama backend aktif.
- Dashboard live tetap berlangganan langsung ke CloudAMQP. Fitur historis mengambil data dari backend/InfluxDB.
- Dashboard browser meminta kredensial MQTT sendiri pada dialog Pengaturan Koneksi. Gunakan akun yang minimal memiliki izin subscribe. Untuk kontrol jarak jauh, akun harus punya izin publish ke attributes/cmd. Jangan gunakan akun admin jika tidak diperlukan.
- MQTT password dan InfluxDB token adalah dua kredensial yang berbeda.
- Jika data belum terlihat, periksa log terminal backend, /api/health, nama bucket, izin token, device ID, dan topik MQTT.
- Program ESP32 yang ada mengirim `ts` Unix timestamp. Jika waktu ESP32 belum tersinkron, backend memakai waktu penerimaan server agar data tetap tersimpan.
- Data buffered dari ESP32 disimpan dengan timestamp sampel jika timestamp tersedia.
- InfluxDB Cloud dapat memiliki kuota/biaya sesuai paket dan retensi akun. Atur retention pada bucket sesuai kebutuhan.

KEAMANAN
- Jangan membagikan .env, API token InfluxDB, atau password CloudAMQP.
- .env sudah dimasukkan ke .gitignore.
- Server Flask ini untuk penggunaan lokal pengembangan. Jangan mengekspos ke internet tanpa autentikasi, HTTPS, dan hardening.
