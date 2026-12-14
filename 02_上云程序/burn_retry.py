"""循环重试烧录：每轮进入等待复位窗口，用户按 RESET 后即可握手；失败自动重试。"""
import subprocess, sys, os, time

fw = r"E:\HiSparkStudioSDK\fbb_ws63\src\output\ws63\fwpkg\ws63-liteos-app\ws63-liteos-app_load_only.fwpkg"
tool = r"E:\HiSparkStudioToolCHain\tools\BurnToolCmd\BurnToolCmd.exe"
cmd = [tool, "--burn", "-n", "ws63", "-m", "serial", "COM5",
       "115200", "0", "0", "-f", fw, "-p", "HiSpark-Trace"]

MAX_ROUNDS = 30
for rnd in range(1, MAX_ROUNDS + 1):
    print(f"\n========== 第 {rnd} 轮烧录开始 ==========", flush=True)
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, bufsize=0)
    tail = ""
    notified = False
    download_started = False
    while True:
        chunk = os.read(p.stdout.fileno(), 1024)
        if not chunk:
            break
        sys.stdout.buffer.write(chunk)
        sys.stdout.buffer.flush()
        tail += chunk.decode("utf-8", "replace")
        tail = tail[-4000:]
        if "Please reset the device" in tail and not notified:
            print("\n>>>>>> 现在请按下开发板上的 RESET 键（30 秒内）<<<<<<\n", flush=True)
            notified = True
        if "Start download" in tail and not download_started:
            print("\n>>>>>> 已开始下载，请勿断电 <<<<<<\n", flush=True)
            download_started = True
    p.wait()
    print(f"本轮退出码: {p.returncode}", flush=True)
    if p.returncode == 0:
        print("\n******** 烧录成功 ********", flush=True)
        break
    print(f"本轮失败，3 秒后重试（共 {MAX_ROUNDS} 轮）...", flush=True)
    time.sleep(3)
else:
    print("\n******** 达到最大重试次数，仍未成功 ********", flush=True)
