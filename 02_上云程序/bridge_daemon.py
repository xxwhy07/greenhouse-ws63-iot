#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
温室开发板 -> 华为云 IoTDA 上云守护进程
=========================================
开机后台常驻，自动完成：
  1. 找到 CH340K 串口（COM5/COM8 都能自动识别，不写死）
  2. 等开发板插上 / 从异常恢复后自动继续
  3. 连接 IoTDA，断线自动重连
  4. 读开发板每 5 秒输出的温湿度 JSON，上报 Terminal 服务
日志写到本目录 bridge_daemon.log
"""
import json
import logging
import os
import sys
import time

import serial
from serial.tools import list_ports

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

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
    handlers=[
        logging.FileHandler(os.path.join(BASE_DIR, "bridge_daemon.log"), encoding="utf-8"),
    ],
)
log = logging.getLogger("daemon")


def find_board_port():
    """按 CH340 芯片描述找开发板串口，避免 COM 号写死。"""
    for p in list_ports.comports():
        desc = (p.description or "") + " " + (p.hwid or "")
        if "CH340" in desc.upper() or "1A86:7522" in desc.upper():
            return p.device
    return None


def make_client():
    try:
        client = mqtt.Client(
            mqtt.CallbackAPIVersion.VERSION1, client_id=CLIENT_ID, protocol=mqtt.MQTTv311
        )
    except AttributeError:
        client = mqtt.Client(client_id=CLIENT_ID, protocol=mqtt.MQTTv311)
    client.username_pw_set(DEVICE_ID, SECRET)
    if PORT == 8883:
        import ssl
        client.tls_set(
            ca_certs=CA if os.path.exists(CA) else None,
            cert_reqs=ssl.CERT_REQUIRED,
            tls_version=ssl.PROTOCOL_TLSv1_2,
        )

    state = {"connected": False}

    def on_connect(c, u, flags, rc):
        state["connected"] = (rc == 0)
        log.info("IoTDA 连接结果 rc=%s", rc)

    def on_disconnect(c, u, rc):
        state["connected"] = False
        log.warning("IoTDA 断开 rc=%s，将重连", rc)

    client.on_connect = on_connect
    client.on_disconnect = on_disconnect
    return client, state


def wait_and_connect(client, state):
    """反复尝试连 IoTDA，直到成功。开发板串口是否插好不影响这一步。"""
    while not state["connected"]:
        try:
            client.connect(HOST, PORT, keepalive=60)
            client.loop_start()
        except Exception as e:
            log.warning("IoTDA 连接失败，10 秒后重试: %s", e)
            time.sleep(10)
            continue
        # 等 on_connect 回调
        for _ in range(20):
            if state["connected"]:
                return True
            time.sleep(0.5)
        try:
            client.loop_stop()
        except Exception:
            pass
        log.warning("IoTDA 握手超时，重连中")
        time.sleep(5)
    return True


def run():
    log.info("=== 守护进程启动 ===")
    if not all([HOST, DEVICE_ID, SECRET]):
        log.error("缺少 .env.greenhouse 连接参数，退出")
        return

    client, state = make_client()
    wait_and_connect(client, state)

    ser = None
    port_seen = None
    while True:
        # 确保 IoTDA 在线
        if not state["connected"]:
            log.info("等待 IoTDA 恢复连接...")
            wait_and_connect(client, state)

        # 确保串口连着开发板
        if ser is None:
            port = find_board_port()
            if port is None:
                log.info("未发现开发板(CH340K)，等待 5 秒...")
                time.sleep(5)
                continue
            try:
                ser = serial.Serial(port, 115200, timeout=1)
                port_seen = port
                log.info("已打开串口 %s，等待温湿度数据", port)
            except Exception as e:
                log.warning("打开串口 %s 失败，5 秒后重试: %s", port, e)
                time.sleep(5)
                continue

        try:
            raw = ser.readline()
        except Exception as e:
            log.warning("串口读取异常，关闭并等待重插: %s", e)
            try:
                ser.close()
            except Exception:
                pass
            ser = None
            time.sleep(3)
            continue

        if not raw:
            continue
        text = raw.decode("utf-8", "replace").strip()
        if not text.startswith("{"):
            # 记录板子的按键打印，便于验证按键控制 LED
            if "button" in text.lower() or "pressed" in text.lower():
                log.info("板子按键: %s", text)
            continue
        try:
            data = json.loads(text)
            temp = float(data["temp"])
            hum = int(data["hum"])
            led = data.get("led", None)
        except (json.JSONDecodeError, KeyError, ValueError) as e:
            log.warning("忽略非法数据 %r : %s", text, e)
            continue

        payload = {
            "services": [{
                "service_id": "Terminal",
                "properties": {"temp": temp, "hum": hum},
            }]
        }
        try:
            client.publish(TOPIC, json.dumps(payload, ensure_ascii=False), qos=0)
            led_str = "" if led is None else f" led={led}"
            log.info("上报 temp=%s℃ hum=%s%%%s（串口 %s）", temp, hum, led_str, port_seen)
        except Exception as e:
            log.warning("上报失败，将重连 IoTDA: %s", e)
            state["connected"] = False
            time.sleep(2)


if __name__ == "__main__":
    try:
        run()
    except KeyboardInterrupt:
        log.info("退出")
