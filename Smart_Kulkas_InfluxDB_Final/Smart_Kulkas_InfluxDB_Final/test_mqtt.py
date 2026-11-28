
import os
import uuid
import threading

import paho.mqtt.client as mqtt
from dotenv import load_dotenv

# Baca konfigurasi dari .env di folder project
load_dotenv(override=True)

HOST = os.getenv("MQTT_HOST", "").strip()
PORT = int(os.getenv("MQTT_PORT", "8883"))
USERNAME = os.getenv("MQTT_USERNAME", "").strip()
PASSWORD = os.getenv("MQTT_PASSWORD", "")

print("===== TES CLOUDAMQP MQTT =====")
print("Host       :", HOST)
print("Port       :", PORT)
print("Username   :", USERNAME)
print("Password   :", "TERISI" if PASSWORD else "KOSONG")
print("Panjang password:", len(PASSWORD))

if not all([HOST, USERNAME, PASSWORD]):
    raise SystemExit("ERROR: Konfigurasi MQTT belum lengkap!")

result = threading.Event()
success = {"connected": False}

def on_connect(client, userdata, flags, reason_code, properties):
    print("Hasil koneksi:", reason_code)

    if reason_code == 0:
        success["connected"] = True
        print("BERHASIL: MQTT TERHUBUNG!")
    else:
        print("GAGAL: Broker menolak koneksi.")

    result.set()

client = mqtt.Client(
    callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
    client_id="test-smart-kulkas-" + uuid.uuid4().hex[:8]
)

client.username_pw_set(USERNAME, PASSWORD)
client.tls_set()
client.on_connect = on_connect

try:
    print("\nMenghubungkan ke CloudAMQP...")
    client.connect(HOST, PORT, keepalive=45)
    client.loop_start()

    if not result.wait(timeout=15):
        print("TIMEOUT: Tidak menerima respons broker.")
    elif success["connected"]:
        print("\nTES BERHASIL.")
    else:
        print("\nTES GAGAL. Periksa kredensial atau akses broker.")

except Exception as e:
    print("ERROR:", type(e).__name__, str(e))

finally:
    client.disconnect()
    client.loop_stop()
