Proyek Internet of Things (IoT)
Rancangan Arsitektur Smart Refrigerator
Sistem Pemantauan Kondisi Kulkas Cerdas Berbasis IoT dengan Peringatan Suhu dan Pintu secara Real-Time

Platform: ESP32, CloudAMQP/LavinMQ, Python, dan InfluxDB Cloud 2.x
1. Deskripsi Proyek
Smart Refrigerator merupakan sistem pemantauan kondisi kulkas berbasis Internet of Things (IoT). Sistem menggunakan ESP32 untuk membaca sensor suhu dan status pintu kulkas, kemudian mengirimkan data ke broker MQTT CloudAMQP. Data ditampilkan secara langsung pada dashboard web dan disimpan oleh backend Python ke InfluxDB Cloud 2.x agar dapat ditinjau kembali sebagai riwayat.

Sistem terdiri atas tiga bagian utama:
1. Perangkat IoT (ESP32): membaca sensor, mengelola indikator/peringatan lokal, dan mengirimkan telemetri melalui MQTT.
2. Backend Python: menerima pesan MQTT, menyimpan dan membaca data InfluxDB, serta menyediakan REST API untuk dashboard.
3. Dashboard web: menampilkan data real-time, status koneksi, riwayat data, dan fasilitas ekspor CSV.
2. Isi Paket
File	Keterangan
smart_fridge.ino	Program Arduino ESP32 asli. File ini dipertahankan tanpa perubahan.
index.html	Dashboard web, termasuk tampilan real-time, tab riwayat InfluxDB, dan ekspor CSV.
backend.py	MQTT subscriber, pengelola tulis/baca InfluxDB, REST API, dan server dashboard.
requirements.txt	Daftar dependensi Python yang diperlukan backend.
.env.example	Contoh konfigurasi variabel lingkungan dan kredensial.
run_windows.bat	Skrip bantu untuk instalasi dan menjalankan backend pada Windows.


Penting: Jangan mengubah nama file atau memisahkan file dari folder proyek sebelum menjalankan aplikasi, kecuali konfigurasi program juga disesuaikan.

3. Arsitektur Sistem
ESP32 (Arduino)
    |
    | MQTTS - port 8883
    v
CloudAMQP / LavinMQ
    |\
    | \ WSS - port 443, path /ws/mqtt
    |  \--------------------------> Dashboard browser
    |                               (data real-time dan kontrol)
    |
    | MQTTS - port 8883
    v
Backend Python
    |
    | InfluxDB 2.x API
    v
InfluxDB Cloud 2.x
    ^
    |
    | HTTP REST API lokal
Dashboard browser
Alur data:
1. ESP32 membaca sensor dan menerbitkan pesan telemetri ke broker MQTT.
2. Backend Python berlangganan topik MQTT dan menyimpan data yang diterima ke InfluxDB Cloud 2.x.
3. Dashboard menerima data real-time melalui koneksi MQTT over WebSocket.
4. Saat pengguna membuka riwayat atau mengekspor data, dashboard meminta data melalui REST API backend.
5. Backend mengambil data historis dari InfluxDB dan mengirimkannya kembali ke dashboard.
3.1 Catatan kompatibilitas CloudAMQP
CloudAMQP dapat menggunakan broker LavinMQ atau RabbitMQ. Pastikan jenis broker dan fitur MQTT pada instance yang digunakan sudah sesuai:
- LavinMQ: mendukung MQTT secara native. Dokumentasi LavinMQ mencantumkan endpoint WebSocket MQTT /mqtt dan /ws/mqtt.
- RabbitMQ: plugin MQTT harus diaktifkan untuk koneksi MQTT. Untuk koneksi MQTT dari browser melalui WebSocket, plugin Web-MQTT juga harus tersedia dan diaktifkan. Ketersediaannya dapat bergantung pada paket CloudAMQP.
- Untuk konfigurasi CloudAMQP yang menggunakan WebSocket melalui TLS, alamat browser umumnya berbentuk wss://<MQTT_HOST>:443/ws/mqtt. Gunakan hostname dan pengaturan yang diberikan oleh detail instance CloudAMQP.
Jangan menganggap endpoint, port, atau fitur plugin sama untuk semua jenis instance. Periksa detail instance dan dokumentasi broker yang digunakan.
4. Persiapan InfluxDB Cloud 2.x
1. Buat atau siapkan akun InfluxDB yang menyediakan API InfluxDB 2.x.
2. Buat bucket, misalnya dengan nama smart-kulkas.
3. Buat API Token dengan izin Read dan Write untuk bucket yang digunakan.
4. Catat informasi berikut:
   - URL API regional InfluxDB.
   - Organization.
   - Bucket.
   - API Token.
5. Masukkan informasi tersebut ke file .env pada langkah konfigurasi berikutnya.
Contoh bentuk URL:
https://<region>.aws.cloud2.influxdata.com
Ganti <region> dengan alamat region yang tercantum pada akun InfluxDB. Jangan menyalin contoh placeholder tersebut secara langsung. INFLUX_URL harus berisi alamat dasar API, bukan URL endpoint /api/v2/write atau /api/v2/query, kecuali implementasi backend memang meminta endpoint lengkap.

Catatan: InfluxDB API menggunakan token pada header autentikasi. Jangan menempatkan token di index.html, kode JavaScript, atau repository publik.
5. Konfigurasi File .env
File .env digunakan untuk menyimpan konfigurasi backend dan kredensial layanan.
5.1 Membuat file .env
Salin .env.example, lalu ubah nama salinannya menjadi .env pada folder utama proyek.

Melalui terminal PowerShell VS Code:
Copy-Item .env.example .env
Melalui Command Prompt (CMD):
copy .env.example .env
Pastikan nama file benar-benar .env, bukan .env.txt.
5.2 Mengisi konfigurasi
Buka .env, lalu isi nilai konfigurasi sesuai detail layanan dan program ESP32. Variabel utama yang perlu diperiksa meliputi:
Variabel	Nilai yang harus diisi
MQTT_HOST	Hostname broker dari detail instance CloudAMQP.
MQTT_PORT	8883 untuk koneksi MQTT dengan TLS.
MQTT_USERNAME	Username MQTT sesuai detail CloudAMQP. Jika broker meminta vhost pada username, gunakan format vhost:username.
MQTT_PASSWORD	Password MQTT dari CloudAMQP.
INFLUX_URL	URL API regional InfluxDB Cloud 2.x.
INFLUX_ORG	Nama atau identitas Organization sesuai konfigurasi InfluxDB.
INFLUX_BUCKET	Nama bucket, misalnya smart-kulkas.
INFLUX_TOKEN	API Token InfluxDB dengan izin Read dan Write pada bucket terkait.
DEVICE_ID	ID perangkat yang sama dengan DEVICE_ID pada smart_fridge.ino.
MQTT_BASE_TOPIC	Base topic yang sama dengan konstanta base topic pada smart_fridge.ino.


Jangan mengubah nama variabel tanpa menyesuaikan backend.py. Nilai pada .env, konfigurasi ESP32, dan konfigurasi dashboard harus konsisten.

Perbedaan kredensial: MQTT_PASSWORD adalah password broker CloudAMQP, sedangkan INFLUX_TOKEN adalah token API InfluxDB. Keduanya tidak dapat saling menggantikan.
6. Menjalankan Backend pada Windows dan VS Code
6.1 Persiapan
Pastikan Python sudah terpasang dan dapat dipanggil dari terminal dengan perintah py atau python. Buka folder utama proyek di VS Code.
6.2 Instalasi dan menjalankan secara manual
Buka terminal VS Code pada folder proyek, kemudian jalankan perintah berikut.

1. Membuat virtual environment:
py -m venv .venv
2. Mengaktifkan virtual environment:

PowerShell:
.\.venv\Scripts\Activate.ps1
Command Prompt:
.venv\Scripts\activate.bat
3. Memasang dependensi Python:
py -m pip install -r requirements.txt
4. Pastikan file .env sudah dibuat dan diisi mengikuti Bagian 5.

5. Menjalankan backend:
py backend.py
Jika backend berhasil berjalan, buka browser dan akses:
http://127.0.0.1:5000
Dashboard sebaiknya dibuka melalui alamat tersebut. Jangan membuka index.html secara langsung menggunakan file://, karena fitur riwayat database dan REST API membutuhkan backend yang berjalan.
6.3 Menggunakan run_windows.bat
Sebagai alternatif, setelah file .env dibuat dan diisi, jalankan run_windows.bat dari folder proyek. Ikuti pesan yang muncul pada terminal. Jika skrip mengalami kendala, gunakan langkah manual pada Bagian 6.2 agar pesan error dapat diperiksa.
Backend harus tetap berjalan agar pesan MQTT baru terus diterima dan disimpan ke InfluxDB. Menutup tab dashboard tidak menghentikan proses penyimpanan selama backend masih aktif dan koneksi broker tersedia.

7. Menjalankan ESP32
1. Buka smart_fridge.ino menggunakan Arduino IDE.
2. Isi konfigurasi Wi-Fi dan MQTT pada bagian konfigurasi program:
   - WIFI_SSID
   - WIFI_PASS
   - MQTT_HOST
   - MQTT_PORT (8883 untuk MQTTS)
   - MQTT_USER
   - MQTT_PASS
   - DEVICE_ID
3. Samakan MQTT_HOST, username, password, DEVICE_ID, dan base topic dengan konfigurasi backend.
4. Pasang library Arduino yang digunakan oleh sketch:
   - OneWire
   - DallasTemperature
   - PubSubClient
   - ArduinoJson versi 7
   - LiquidCrystal_I2C
5. Pilih board ESP32 dan port serial yang sesuai pada Arduino IDE.
6. Upload program ke ESP32.
7. Buka Serial Monitor dengan baud rate 115200 untuk memeriksa proses koneksi dan pengiriman data.
Program smart_fridge.ino dalam paket ini dinyatakan dipertahankan tanpa perubahan. Karena itu, jangan mengubah topik, nama field payload, maupun format pesan secara terpisah tanpa menyesuaikan backend dan dashboard.
8. Topik MQTT dan Payload
Backend mengikuti topik yang digunakan oleh program ESP32:
v1/refrigerator/device_001/telemetry
v1/refrigerator/device_001/status
v1/refrigerator/device_001/config
Pastikan device_001 sesuai dengan DEVICE_ID yang digunakan perangkat. Jika DEVICE_ID diubah, pastikan pembentukan topik pada ESP32, DEVICE_ID dan MQTT_BASE_TOPIC pada .env, serta subscription pada dashboard tetap konsisten.

Nama field dan struktur payload harus mengikuti implementasi aktual dalam smart_fridge.ino. Jangan mengganti nama field hanya berdasarkan contoh dokumentasi; backend dan dashboard harus membaca struktur JSON yang benar-benar dikirim ESP32.
9. Pengujian Sistem
Lakukan pemeriksaan berikut secara berurutan:
1. Pastikan ESP32 menyala dan berhasil terhubung ke Wi-Fi.
2. Periksa Serial Monitor untuk memastikan ESP32 terhubung ke broker dan menerbitkan telemetri.
3. Jalankan backend.py dan periksa terminal untuk memastikan koneksi ke CloudAMQP berhasil.
4. Periksa log backend untuk memastikan koneksi InfluxDB berhasil dan tidak ada pesan error saat menulis data.
5. Buka http://127.0.0.1:5000.
6. Periksa indikator koneksi broker dan status perangkat pada dashboard.
7. Buka tab Riwayat Database, pilih rentang waktu, lalu tekan Muat Riwayat.
8. Uji fitur ekspor CSV dan buka file hasil ekspor menggunakan aplikasi spreadsheet.
Secara normal, data telemetri dikirim sekitar setiap 10 detik, atau ketika terjadi perubahan status pintu/alarm sesuai logika pada firmware. Interval aktual tetap mengikuti program ESP32.
10. REST API Backend
Backend menyediakan endpoint berikut:
Method	Endpoint	Fungsi
GET	/api/health	Memeriksa status layanan/backend.
GET	/api/history?start=-24h&stop=now()&limit=1000	Mengambil riwayat telemetri.
GET	/api/events?start=-7d&stop=now()&limit=500	Mengambil riwayat kejadian/event.
GET	/api/export.csv?type=telemetry&start=-24h&stop=now()	Mengunduh riwayat telemetri dalam format CSV.
GET	/api/export.csv?type=events&start=-7d&stop=now()	Mengunduh riwayat event dalam format CSV.


Parameter start, stop, dan limit digunakan untuk menentukan rentang serta jumlah data yang diminta. Format rentang waktu harus mengikuti format yang didukung oleh query InfluxDB yang digunakan backend.
11. Catatan Operasional
- Backend Python harus aktif agar data MQTT baru diteruskan dan disimpan ke InfluxDB.
- Dashboard dapat ditutup tanpa menghentikan penyimpanan data, selama backend tetap berjalan.
- Dashboard live berlangganan langsung ke CloudAMQP melalui MQTT over WebSocket. Riwayat data diambil melalui REST API backend dari InfluxDB.
- Dashboard meminta kredensial MQTT melalui dialog pengaturan koneksi. Gunakan akun khusus dengan izin minimum yang diperlukan.
- Akun yang hanya digunakan untuk melihat data sebaiknya dibatasi pada izin subscribe. Fitur kontrol jarak jauh memerlukan izin publish hanya pada topik kontrol yang benar-benar digunakan.
- Program ESP32 mengirimkan ts berupa Unix timestamp. Apabila timestamp tidak tersedia atau tidak valid, backend menggunakan waktu penerimaan server sesuai logika implementasinya.
- Untuk data yang dibuffer, backend menggunakan timestamp sampel apabila timestamp tersebut tersedia dan valid sesuai pemeriksaan program.
- Penggunaan InfluxDB Cloud dapat tunduk pada batas kuota, retensi, dan ketentuan paket akun. Periksa pengaturan bucket dan pemakaian akun secara berkala.
12. Pemecahan Masalah
Gejala	Hal yang perlu diperiksa
ESP32 tidak terhubung ke broker	Periksa Wi-Fi, hostname broker, port 8883, username, password, dan konfigurasi TLS.
Backend gagal terhubung ke MQTT	Periksa MQTT_HOST, MQTT_PORT, MQTT_USERNAME, MQTT_PASSWORD, serta izin akun broker.
Backend gagal menyimpan ke InfluxDB	Periksa INFLUX_URL, Organization, Bucket, Token, izin Read/Write, dan log error backend.
Dashboard tidak menampilkan data live	Periksa koneksi browser ke WebSocket, endpoint WSS, kredensial MQTT, topik subscription, dan izin subscribe.
Riwayat database kosong	Pastikan backend aktif saat data diterbitkan, penulisan ke InfluxDB berhasil, rentang waktu sesuai, dan bucket benar.
Dashboard tidak dapat dibuka	Pastikan backend berjalan dan alamat yang dibuka adalah http://127.0.0.1:5000.
Data perangkat tidak dikenali	Cocokkan DEVICE_ID, base topic, nama topik, dan struktur payload antara ESP32, backend, serta dashboard.


13. Keamanan
- Jangan membagikan file .env, password Wi-Fi, password MQTT, atau API Token InfluxDB.
- Jangan mengunggah .env ke repository Git. Pastikan .env tercantum di .gitignore.
- Program .ino dapat berisi kredensial Wi-Fi dan MQTT. Sebelum mengunggah source code ke repository publik, ganti kredensial asli dengan placeholder dan jangan commit versi yang berisi password aktif.
- Jika kredensial pernah terlanjur dipublikasikan, segera ganti atau rotasi kredensial tersebut.
- Buat akun MQTT khusus dengan izin minimum untuk perangkat, backend, dan dashboard. Hindari menggunakan akun administrator untuk koneksi harian.
- Jangan mengekspos Flask/backend pengembangan ini langsung ke internet tanpa autentikasi, HTTPS, pembatasan akses, dan pengamanan tambahan.
- Jangan menaruh API Token InfluxDB pada HTML atau JavaScript sisi browser. Akses InfluxDB dilakukan melalui backend.
14. Referensi Teknis
- CloudAMQP – MQTT
- CloudAMQP – MQTT over WebSockets
- LavinMQ – WebSockets
- InfluxDB Cloud – API Quick Start
Catatan pengembangan: README ini menjelaskan alur dan konfigurasi berdasarkan struktur paket yang disebutkan. Pastikan nama variabel .env, port, topik, field payload, route API, dan perilaku fallback timestamp benar-benar sama dengan implementasi file backend.py, smart_fridge.ino, serta index.html yang digunakan.
