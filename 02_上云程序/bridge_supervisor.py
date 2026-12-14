#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
常驻监护人：登录时由启动文件夹静默拉起，之后每分钟自检一次守护进程。
bridge_daemon.py 若因任何原因退出，血缘会在 60 秒内被自动拉起。
与计划任务无关，仅依赖用户级启动文件夹（无需管理员权限）。
"""
import os
import subprocess
import sys
import time

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
PYW = sys.executable
DAEMON = os.path.join(BASE_DIR, "bridge_daemon.py")
LOG = os.path.join(BASE_DIR, "bridge_supervisor.log")
CHECK_INTERVAL = 60


def log(msg):
    try:
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {msg}\n")
    except Exception:
        pass


def daemon_running():
    try:
        import win32com.client
        wmi = win32com.client.GetObject("winmgmts:\\\\.\\root\\cimv2")
        for p in wmi.ExecQuery("Select CommandLine,Name from Win32_Process"):
            cl = getattr(p, "CommandLine", "") or ""
            if "bridge_daemon.py" in cl and "python" in (p.Name or "").lower():
                return True
        return False
    except Exception:
        return False


def start_daemon():
    try:
        creation = 0x00000008 | 0x00000200
        subprocess.Popen([PYW, DAEMON], creationflags=creation, close_fds=True)
        log("已拉起 bridge_daemon.py")
    except Exception as e:
        log(f"拉起失败: {e}")


def main():
    log("=== 监护人启动 ===")
    while True:
        try:
            if not daemon_running():
                log("检测到守护进程不在，重新拉起")
                start_daemon()
        except Exception as e:
            log(f"自检异常: {e}")
        time.sleep(CHECK_INTERVAL)


if __name__ == "__main__":
    main()
