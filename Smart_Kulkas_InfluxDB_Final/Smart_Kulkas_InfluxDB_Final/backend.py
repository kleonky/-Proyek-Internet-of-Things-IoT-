"""Smart Kulkas bridge: CloudAMQP MQTT -> InfluxDB Cloud 2 -> dashboard API."""
from __future__ import annotations

import csv
import io
import json
import logging
import os
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from flask import Flask, Response, jsonify, request, send_from_directory
from influxdb_client import InfluxDBClient, Point
from influxdb_client.client.write_api import SYNCHRONOUS
import paho.mqtt.client as mqtt

ROOT = Path(__file__).resolve().parent
load_dotenv(ROOT / ".env")



logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"), format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("smart-kulkas")

DEVICE_ID = os.getenv("DEVICE_ID", "device_001").strip()
MQTT_HOST = os.getenv("MQTT_HOST", "capybara.lmq.cloudamqp.com").strip()
MQTT_PORT = int(os.getenv("MQTT_PORT", "8883"))
MQTT_USERNAME = os.getenv("MQTT_USERNAME", "").strip()
MQTT_PASSWORD = os.getenv("MQTT_PASSWORD", "")
MQTT_BASE_TOPIC = os.getenv("MQTT_BASE_TOPIC", f"v1/refrigerator/{DEVICE_ID}/").strip()
INFLUX_URL = os.getenv("INFLUX_URL", "").strip()
INFLUX_ORG = os.getenv("INFLUX_ORG", "").strip()
INFLUX_BUCKET = os.getenv("INFLUX_BUCKET", "smart-kulkas").strip()
INFLUX_TOKEN = os.getenv("INFLUX_TOKEN", "").strip()
PORT = int(os.getenv("PORT", "5000"))

app = Flask(__name__, static_folder=None)
influx_client: InfluxDBClient | None = None
write_api = None
query_api = None
mqtt_client: mqtt.Client | None = None
mqtt_connected = threading.Event()
state_lock = threading.Lock()
last_values: dict[str, Any] = {"temperature": None, "gas_index": None, "door_status": None, "alarm": None, "last_seen": None}
previous: dict[str, Any] = {}


def require_config() -> list[str]:
    missing = []
    for key, value in (("INFLUX_URL", INFLUX_URL), ("INFLUX_ORG", INFLUX_ORG), ("INFLUX_BUCKET", INFLUX_BUCKET), ("INFLUX_TOKEN", INFLUX_TOKEN), ("MQTT_USERNAME", MQTT_USERNAME), ("MQTT_PASSWORD", MQTT_PASSWORD)):
        if not value:
            missing.append(key)
    return missing


def get_timestamp(payload: dict[str, Any]) -> datetime:
    """Use ESP32 epoch timestamp when available; otherwise use backend UTC time."""
    ts = payload.get("ts")
    try:
        ts_num = float(ts)
        if ts_num > 1_700_000_000:
            return datetime.fromtimestamp(ts_num, tz=timezone.utc)
    except (TypeError, ValueError, OSError):
        pass
    return datetime.now(timezone.utc)


def add_field(point: Point, key: str, value: Any) -> Point:
    if value is None:
        return point
    if isinstance(value, bool):
        return point.field(key, value)
    if isinstance(value, (int, float)):
        if isinstance(value, float) and (value != value or value in (float("inf"), float("-inf"))):
            return point
        return point.field(key, value)
    if isinstance(value, str):
        return point.field(key, value[:200])
    return point


def write_event(event_type: str, state: str, message: str, timestamp: datetime) -> None:
    if write_api is None:
        return
    p = (Point("fridge_events").tag("device_id", DEVICE_ID)
         .field("event_type", event_type).field("state", state).field("message", message)
         .time(timestamp))
    write_api.write(bucket=INFLUX_BUCKET, org=INFLUX_ORG, record=p)
    log.info("Event tersimpan: %s = %s", event_type, state)

def save_telemetry(payload: dict[str, Any]) -> None:
    if write_api is None:
        raise RuntimeError("InfluxDB belum siap")

    timestamp = get_timestamp(payload)

    fields = {
        "temperature": payload.get("temperature"),
        "gas_raw": payload.get("gas_raw"),

        # Nama baru untuk menghindari konflik tipe data InfluxDB
        "gas_index_pct": (
            float(payload["gas_index"])
            if payload.get("gas_index") is not None
            else None
        ),

        "gas_status": payload.get("gas_status"),
        "door_status": payload.get("door_status"),
        "door_open_s": payload.get("door_open_s"),
        "door_count": payload.get("door_count"),
        "door_total_s": payload.get("door_total_s"),
        "alarm": payload.get("alarm"),
        "muted": payload.get("muted"),
        "uptime": payload.get("uptime"),
        "buffered": bool(payload.get("buffered", False)),
    }

    point = Point("fridge_telemetry").tag(
        "device_id", DEVICE_ID
    )

    for key, value in fields.items():
        point = add_field(point, key, value)

    point = point.time(timestamp)

    write_api.write(
        bucket=INFLUX_BUCKET,
        org=INFLUX_ORG,
        record=point
    )

    with state_lock:
        for key in ("temperature", "gas_index", "door_status", "alarm"):
            if key in payload:
                last_values[key] = payload[key]

    logging.info("Telemetry berhasil disimpan ke InfluxDB")


    # Record only state transitions to keep the event bucket useful and compact.
    door = payload.get("door_status")
    if door in ("OPEN", "CLOSED") and previous.get("door_status") != door:
        previous["door_status"] = door
        write_event("door", door, "Pintu dibuka" if door == "OPEN" else "Pintu ditutup", timestamp)

    alarm = payload.get("alarm")
    if isinstance(alarm, str) and previous.get("alarm") != alarm:
        previous["alarm"] = alarm
        if alarm != "NONE":
            write_event("alarm", alarm, f"Alarm aktif: {alarm}", timestamp)
        elif snapshot.get("alarm") not in (None, "NONE"):
            write_event("alarm", "NONE", "Kondisi kembali normal", timestamp)


def mqtt_on_connect(client, userdata, flags, reason_code, properties=None):
    if getattr(reason_code, "is_failure", False):
        log.error("MQTT ditolak broker: %s", reason_code)
        mqtt_connected.clear()
        return
    mqtt_connected.set()
    log.info("Backend terhubung ke CloudAMQP %s:%s", MQTT_HOST, MQTT_PORT)
    topics = [(MQTT_BASE_TOPIC + "telemetry", 1), (MQTT_BASE_TOPIC + "status", 1), (MQTT_BASE_TOPIC + "config", 1)]
    client.subscribe(topics)


def mqtt_on_disconnect(client, userdata, disconnect_flags, reason_code, properties=None):
    mqtt_connected.clear()
    log.warning("Koneksi MQTT backend terputus: %s", reason_code)


def mqtt_on_message(client, userdata, msg):
    topic = msg.topic
    raw = msg.payload.decode("utf-8", errors="replace")
    timestamp = datetime.now(timezone.utc)
    try:
        if topic == MQTT_BASE_TOPIC + "telemetry":
            payload = json.loads(raw)
            if isinstance(payload, dict):
                save_telemetry(payload)
        elif topic == MQTT_BASE_TOPIC + "status":
            point = (Point("fridge_device_status").tag("device_id", DEVICE_ID)
                     .field("status", raw[:40]).time(timestamp))
            write_api.write(bucket=INFLUX_BUCKET, org=INFLUX_ORG, record=point)
            write_event("device", raw[:40], f"Perangkat {raw[:40]}", timestamp)
        elif topic == MQTT_BASE_TOPIC + "config":
            config = json.loads(raw)
            if isinstance(config, dict):
                point = Point("fridge_config").tag("device_id", DEVICE_ID)
                for key in ("temp_min", "temp_max", "gas_warn", "gas_max", "door_max_s", "gas_base"):
                    if isinstance(config.get(key), (int, float)):
                        point = point.field(key, config[key])
                write_api.write(bucket=INFLUX_BUCKET, org=INFLUX_ORG, record=point.time(timestamp))
    except Exception:
        log.exception("Gagal memproses MQTT topic=%s payload=%s", topic, raw[:300])


def start_services() -> None:
    global influx_client, write_api, query_api, mqtt_client
    missing = require_config()
    if missing:
        log.error("Konfigurasi .env belum lengkap: %s", ", ".join(missing))
        return
    try:
        influx_client = InfluxDBClient(url=INFLUX_URL, token=INFLUX_TOKEN, org=INFLUX_ORG, timeout=15000)
        if not influx_client.ping():
            raise RuntimeError("InfluxDB Cloud tidak merespons ping")
        write_api = influx_client.write_api(write_options=SYNCHRONOUS)
        query_api = influx_client.query_api()
        log.info("InfluxDB Cloud terhubung; bucket=%s", INFLUX_BUCKET)
    except Exception:
        log.exception("Gagal menghubungkan ke InfluxDB Cloud. Periksa URL, token, org, dan bucket.")
        influx_client = write_api = query_api = None
        return

    mqtt_client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"influx-bridge-{DEVICE_ID}", protocol=mqtt.MQTTv311)
    mqtt_client.username_pw_set(MQTT_USERNAME, MQTT_PASSWORD)
    mqtt_client.tls_set()  # validasi sertifikat TLS memakai CA sistem
    mqtt_client.reconnect_delay_set(min_delay=2, max_delay=30)
    mqtt_client.on_connect = mqtt_on_connect
    mqtt_client.on_disconnect = mqtt_on_disconnect
    mqtt_client.on_message = mqtt_on_message
    mqtt_client.connect_async(MQTT_HOST, MQTT_PORT, keepalive=45)
    mqtt_client.loop_start()


def flux_string(value: str) -> str:
    return json.dumps(value, ensure_ascii=False)


def parse_range() -> tuple[str, str]:
    start = request.args.get("start", "-24h")
    stop = request.args.get("stop", "now()")
    if start.startswith("-") and start[1:].replace("h", "").replace("d", "").replace("m", "").isdigit():
        if not (start.endswith("h") or start.endswith("d") or start.endswith("m")):
            raise ValueError("Rentang waktu tidak valid")
        flux_start = start
    else:
        dt = datetime.fromisoformat(start.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        flux_start = f'time(v: "{dt.astimezone(timezone.utc).isoformat()}")'
    if stop == "now()":
        flux_stop = "now()"
    else:
        dt = datetime.fromisoformat(stop.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        flux_stop = f'time(v: "{dt.astimezone(timezone.utc).isoformat()}")'
    return flux_start, flux_stop


def query_rows(measurement: str, limit: int = 5000) -> list[dict[str, Any]]:
    if query_api is None:
        raise RuntimeError("InfluxDB belum terhubung. Periksa konfigurasi .env dan log backend.")
    start, stop = parse_range()
    device = flux_string(DEVICE_ID)
    query = (
        f'from(bucket: {flux_string(INFLUX_BUCKET)})\n'
        f'  |> range(start: {start}, stop: {stop})\n'
        f'  |> filter(fn: (r) => r._measurement == {flux_string(measurement)})\n'
        f'  |> filter(fn: (r) => r.device_id == {device})\n'
        '  |> pivot(rowKey: ["_time"], columnKey: ["_field"], valueColumn: "_value")\n'
        '  |> sort(columns: ["_time"], desc: true)\n'
        f'  |> limit(n: {max(1, min(limit, 10000))})'
    )
    tables = query_api.query(org=INFLUX_ORG, query=query)
    rows = []
    for table in tables:
        for record in table.records:
            row = dict(record.values)
            row["time"] = record.get_time().astimezone(timezone.utc).isoformat() if record.get_time() else None
            rows.append(row)
    return rows


@app.get("/")
def dashboard():
    return send_from_directory(ROOT, "index.html")


@app.get("/api/health")
def health():
    missing = require_config()
    influx_ok = bool(influx_client and not missing)
    return jsonify({
        "ok": influx_ok,
        "influx_configured": not bool(missing),
        "influx_connected": influx_ok,
        "mqtt_connected": mqtt_connected.is_set(),
        "device_id": DEVICE_ID,
        "missing_config": missing,
        "last": last_values,
    }), (200 if influx_ok else 503)


@app.get("/api/history")
def history():
    try:
        rows = query_rows("fridge_telemetry", int(request.args.get("limit", "1000")))
        clean = []
        for row in rows:
            clean.append({k: v for k, v in row.items() if not k.startswith("_") and k not in ("result", "table", "device_id")})
        return jsonify({"device_id": DEVICE_ID, "count": len(clean), "rows": clean})
    except Exception as exc:
        log.exception("Query riwayat gagal")
        return jsonify({"error": str(exc)}), 400


@app.get("/api/events")
def events():
    try:
        rows = query_rows("fridge_events", int(request.args.get("limit", "500")))
        clean = [{k: v for k, v in row.items() if not k.startswith("_") and k not in ("result", "table", "device_id")} for row in rows]
        return jsonify({"count": len(clean), "rows": clean})
    except Exception as exc:
        log.exception("Query event gagal")
        return jsonify({"error": str(exc)}), 400


@app.get("/api/export.csv")
def export_csv():
    try:
        kind = request.args.get("type", "telemetry")
        measurement = "fridge_events" if kind == "events" else "fridge_telemetry"
        rows = query_rows(measurement, 10000)
        if not rows:
            return Response("Belum ada data pada rentang waktu ini.\n", mimetype="text/plain", status=404)
        keys = sorted({k for row in rows for k in row if not k.startswith("_") and k not in ("result", "table", "device_id")})
        output = io.StringIO()
        writer = csv.DictWriter(output, fieldnames=["time", *keys], extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow(row)
        filename = "riwayat_alarm_pintu.csv" if kind == "events" else "riwayat_sensor_smart_kulkas.csv"
        return Response("\ufeff" + output.getvalue(), mimetype="text/csv; charset=utf-8",
                        headers={"Content-Disposition": f'attachment; filename="{filename}"'})
    except Exception as exc:
        log.exception("Ekspor CSV gagal")
        return jsonify({"error": str(exc)}), 400


if __name__ == "__main__":
    start_services()
    app.run(host="0.0.0.0", port=PORT, debug=False, threaded=True)
