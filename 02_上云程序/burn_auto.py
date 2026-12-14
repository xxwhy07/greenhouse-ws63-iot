"""自动烧录：检测到复位提示时自动拉 DTR/RTS 复位板子，卡准握手窗口。"""
import subprocess, sys, os, time, threading

fw = r"E:\HiSparkStudioSDK\fbb_ws63\src\output\ws63\fwpkg\ws63-liteos-app\ws63-liteos-app_load_only.fwpkg"
tool = r"E:\HiSparkStudioToolCHain\tools\BurnToolCmd\BurnToolCmd.exe"
PORT = "COM5"
cmd = [tool, "--burn", "-n", "ws63", "-m", "serial", PORT,
       "115200", "0", "0", "-f", fw, "-p", "HiSpark-Trace"]

import serial

def auto_reset():
    """通过串口 DTR/RTS 给板子复位脉冲（CH340K 接了 RST）。"""
    try:
        s = serial.Serial(PORT, 115200, timeout=0.1)
        # 拉低 RST 再释放：DTR/RTS 组合，按常见 CH340 自动下载电路
        s.dtr = True
        s.rts = False
        time.sleep(0.2)
        s.dtr = False
        s.rts = False
        time.sleep(0.2)
        s.close()
        print(">>> AUTO_RESET_PULSE_SENT <<<", flush=True)
    except Exception as e:
        print("AUTO_RESET_ERR", e, flush=True)

print("LAUNCH_BURN_AUTO", flush=True)
p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, bufsize=0)
tail = ""
notified_reset = False
reset_count = 0
while True:
    chunk = os.read(p.stdout.fileno(), 1024)
    if not chunk:
        break
    sys.stdout.buffer.write(chunk)
    sys.stdout.buffer.flush()
    tail += chunk.decode("utf-8", "replace")
    tail = tail[-4000:]
    if "Please reset the device" in tail:
        if not notified_reset:
            print("\n>>> MARK_RESET_NOW <<<\n", flush=True)
            notified_reset = True
        # 每隔几秒重复发复位脉冲，直到看到下载开始，覆盖握手窗口
        if reset_count < 6:
            threading.Thread(target=auto_reset, daemon=True).start()
            reset_count += 1
            time.sleep(3)
    if "Start download" in tail:
        print("\n>>> MARK_DOWNLOAD_STARTED <<<\n", flush=True)
        notified_reset = False  # 停止继续复位
p.wait()
print("EXIT", p.returncode, flush=True)
