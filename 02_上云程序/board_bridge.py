#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
星闪 WS63 开发板 → 华为云 IoTDA 上云桥接
=========================================
开发板每 5 秒从串口输出一行 JSON：
  {"temp":26.2,"hum":58,"led":0}
本脚本读取串口并原样上报到华为云 IoTDA（温室育苗设备 Terminal 服务）。

运行：
  python board_bridge.py --port COM8 --baud 115200
"""
import argparse
import json
import logging
import os
import sys
import time

import serial

import paho.mqtt.client as mqtt

try:
    import certifi
    DEFAULT_CA = certifi.where()
except ImportError:
    DEFAULT_CA = ""

BASE_DIR = os.path.dirname(os.path.abspath(__file__))


def load_env(path):
    if not os.path.exists(path):
        return
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip())


load_env(os.path.join(BASE_DIR, ".env.greenhouse"))

HOST = os.getenv("IOTDA_HOST", "")
PORT = int(os.getenv("IOTDA_PORT", "8883"))
DEVICE_ID = os.getenv("IOTDA_DEVICE_ID", "")
CLIENT_ID = os.getenv("IOTDA_CLIENT_ID", "") or DEVICE_ID
SECRET = os.getenv("IOTDA_DEVICE_SECRET", "")
CA = os.getenv("IOTDA_CA_CERT", DEFAULT_CA)
TOPIC = f"$oc/devices/{DEVICE_ID}/sys/properties/report"

LOG = logging.getLogger("bridge")


def make_client():
    try:
        client = mqtt.Client(
            mqtt.CallbackAPIVersion.VERSION1,
            client_id=CLIENT_ID,
            protocol=mqtt.MQTTv311,
        )
    except AttributeError:
        client = mqtt.Client(client_id=CLIENT_ID, protocol=mqtt.MQTTv311)
    client.username_pw_set(DEVICE_ID, SECRET)
    if PORT == 8883:
        client.tls_set(
            ca_certs=CA if os.path.exists(CA) else None,
            cert_reqs=__import__("ssl").CERT_REQUIRED,
            tls_version=__import__("ssl").PROTOCOL_TLSv1_2,
        )

    def on_connect(c, u, flags, rc):
        LOG.info("IoTDA 连接结果 rc=%s", rc)

    client.on_connect = on_connect
    return client


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", default="COM8")
    parser.add_argument("--baud", type=int, default=115200)
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s", datefmt="%H:%M:%S")
    if not all([HOST, DEVICE_ID, SECRET]):
        LOG.error("缺少 .env.greenhouse 中的连接参数")
        sys.exit(1)

    client = make_client()
    client.connect(HOST, PORT, keepalive=60)
    client.loop_start()
    LOG.info("已连接 IoTDA，监听串口 %s @ %d", args.port, args.baud)

    ser = serial.Serial(args.port, args.baud, timeout=1)
    try:
        while True:
            raw = ser.readline()
            if not raw:
                continue
            text = raw.decode("utf-8", "replace").strip()
            if not text.startswith("{"):
                continue
            try:
                data = json.loads(text)
            except json.JSONDecodeError:
                LOG.warning("忽略非法 JSON: %s", text)
                continue
            payload = {
                "services": [
                    {
                        "service_id": "Terminal",
                        "properties": {
                            "temp": float(data["temp"]),
                            "hum": int(data["hum"]),
                        },
                    }
                ]
            }
            client.publish(TOPIC, json.dumps(payload, ensure_ascii=False), qos=0)
            LOG.info("上报 temp=%s℃ hum=%s%%（LED=%s）", data["temp"], data["hum"], data.get("led"))
    except KeyboardInterrupt:
        LOG.info("退出")
    finally:
        ser.close()
        client.loop_stop()
        client.disconnect()


if __name__ == "__main__":
    main()
