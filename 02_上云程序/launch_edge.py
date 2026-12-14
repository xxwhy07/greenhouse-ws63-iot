#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""启动一个带远程调试端口的 Edge，用于 CDP 反复连接。浏览器保持打开。"""
import os
import subprocess
import time
import urllib.request

EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
PROFILE = r"C:\Users\Lenovo\.workbuddy\state\browser-automation\cdp-profile"
PORT = 9222
URL = "https://console.huaweicloud.com/iotda/"

os.makedirs(PROFILE, exist_ok=True)

args = [
    EDGE,
    f"--remote-debugging-port={PORT}",
    f"--user-data-dir={PROFILE}",
    "--no-first-run",
    "--no-default-browser-check",
    "--disable-blink-features=AutomationControlled",
    URL,
]
print("启动 Edge:", " ".join(args), flush=True)
proc = subprocess.Popen(args)

# 等待调试端口就绪
for _ in range(30):
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{PORT}/json/version", timeout=2) as r:
            data = r.read().decode("utf-8")
            print("CDP_READY", data[:200], flush=True)
            break
    except Exception:
        time.sleep(1)
else:
    print("CDP_FAILED", flush=True)

print("浏览器保持运行中，PID=", proc.pid, flush=True)
proc.wait()
