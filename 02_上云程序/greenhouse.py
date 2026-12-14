#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
温室育苗 - 温湿度数据上云（华为云 IoTDA）
==========================================================
按期末任务书要求：
  - 服务标识 service_id 固定为 Terminal
  - 属性 temp(温度, ℃) / hum(湿度, %)
  - 每 5 秒上报一次
  - Topic 使用平台预置：$oc/devices/{device_id}/sys/properties/report
  - 云端下发命令本版不作要求，故本程序只上报、不订阅命令

报文样例（与任务书一致）：
  {"services":[{"service_id":"Terminal","properties":{"temp":26.5,"hum":58}}]}

运行：
  python greenhouse.py                 # 连接真实平台，每 5 秒上报
  python greenhouse.py --dry-run        # 离线打印报文（无需账号）
  python greenhouse.py --once           # 只上报一次后退出

说明：本程序在电脑上模拟温湿度读数（真实项目中由温湿度传感器读取）。
      数值按小幅正弦波动模拟环境变化，便于在控制台观察"数值会刷新"。
"""

import json
import logging
import math
import os
import sys
import time
from datetime import datetime, timezone

import paho.mqtt.client as mqtt

try:
    import certifi
    DEFAULT_CA = certifi.where()
except ImportError:
    DEFAULT_CA = ""

# ---------- 配置（环境变量 / .env.greenhouse）----------
BASE_DIR = os.path.dirname(os.path.abspath(__file__))


def load_env(path):
    """简易 .env 加载：不覆盖已有环境变量"""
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
DEVICE_SECRET = os.getenv("IOTDA_DEVICE_SECRET", "")
CA_CERT = os.getenv("IOTDA_CA_CERT", DEFAULT_CA)
REPORT_INTERVAL = int(os.getenv("REPORT_INTERVAL", "5"))

SERVICE_ID = "Terminal"          # 任务书固定要求
TOPIC_REPORT = f"$oc/devices/{DEVICE_ID}/sys/properties/report"

LOG = logging.getLogger("greenhouse")


def utc_time():
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def read_sensor(t):
    """模拟温湿度读数：温度约 26℃ 波动，湿度约 58% 波动"""
    temp = round(26.0 + 2.5 * math.sin(t / 12.0), 1)
    hum = int(58 + 6 * math.sin(t / 17.0 + 1.0))
    return temp, hum


class GreenhouseDevice:
    def __init__(self):
        try:
            self.client = mqtt.Client(
                mqtt.CallbackAPIVersion.VERSION1,
                client_id=CLIENT_ID,
                protocol=mqtt.MQTTv311,
            )
        except AttributeError:
            self.client = mqtt.Client(client_id=CLIENT_ID, protocol=mqtt.MQTTv311)

        self.client.username_pw_set(DEVICE_ID, DEVICE_SECRET)
        self.client.on_connect = self._on_connect
        self.client.on_disconnect = self._on_disconnect
        self.connected = False

        if PORT == 8883:
            self.client.tls_set(
                ca_certs=CA_CERT if os.path.exists(CA_CERT) else None,
                cert_reqs=__import__("ssl").CERT_REQUIRED,
                tls_version=__import__("ssl").PROTOCOL_TLSv1_2,
            )

    def _on_connect(self, client, userdata, flags, rc):
        if rc == 0:
            self.connected = True
            LOG.info("连接鉴权成功，设备在线（%s）", DEVICE_ID)
        else:
            self.connected = False
            reason = {1: "协议版本错误", 4: "用户名或密码错误", 5: "鉴权失败"}.get(rc, "未知")
            LOG.error("连接失败 rc=%s（%s）", rc, reason)

    def _on_disconnect(self, client, userdata, rc):
        self.connected = False
        if rc != 0:
            LOG.warning("连接断开 rc=%s，将自动重连", rc)

    def report(self, temp, hum):
        """上报温湿度（任务书报文格式）"""
        payload = {
            "services": [
                {
                    "service_id": SERVICE_ID,
                    "properties": {"temp": temp, "hum": hum},
                    "eventTime": utc_time(),
                }
            ]
        }
        data = json.dumps(payload, ensure_ascii=False)
        self.client.publish(TOPIC_REPORT, data, qos=0)
        LOG.info("上报 → temp=%s℃ hum=%s%% | %s", temp, hum, data)

    def run(self, once=False):
        LOG.info("连接 %s:%s ...", HOST, PORT)
        try:
            self.client.connect(HOST, PORT, keepalive=60)
        except Exception as exc:
            LOG.error("连接失败：%s", exc)
            sys.exit(1)
        self.client.loop_start()

        start = time.time()
        try:
            while True:
                elapsed = int(time.time() - start)
                temp, hum = read_sensor(elapsed)
                if self.connected:
                    self.report(temp, hum)
                if once:
                    time.sleep(1)
                    break
                time.sleep(REPORT_INTERVAL)
        except KeyboardInterrupt:
            LOG.info("收到退出信号")
        finally:
            self.client.loop_stop()
            self.client.disconnect()


def dry_run():
    temp, hum = read_sensor(0)
    payload = {
        "services": [
            {
                "service_id": SERVICE_ID,
                "properties": {"temp": temp, "hum": hum},
                "eventTime": utc_time(),
            }
        ]
    }
    print("=" * 60)
    print("温室育苗 - 温湿度上云报文（离线模拟）")
    print("=" * 60)
    print(f"Topic   : {TOPIC_REPORT}")
    print("Payload :", json.dumps(payload, ensure_ascii=False, indent=2))
    print("=" * 60)


def main():
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(message)s",
        datefmt="%H:%M:%S",
    )
    if "--dry-run" in sys.argv:
        dry_run()
        return
    if not all([HOST, DEVICE_ID, DEVICE_SECRET]):
        LOG.error("连接参数缺失，请检查 .env.greenhouse")
        sys.exit(1)
    GreenhouseDevice().run(once="--once" in sys.argv)


if __name__ == "__main__":
    main()
