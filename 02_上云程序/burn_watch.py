import subprocess, sys, os

fw = r"E:\HiSparkStudioSDK\fbb_ws63\src\output\ws63\fwpkg\ws63-liteos-app\ws63-liteos-app_load_only.fwpkg"
tool = r"E:\HiSparkStudioToolCHain\tools\BurnToolCmd\BurnToolCmd.exe"
cmd = [tool, "--burn", "-n", "ws63", "-m", "serial", "COM5",
       "115200", "0", "0", "-f", fw, "-p", "HiSpark-Trace"]

print("LAUNCH_BURN", flush=True)
p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, bufsize=0)
tail = ""
notified_reset = False
notified_download = False
while True:
    chunk = os.read(p.stdout.fileno(), 1024)
    if not chunk:
        break
    sys.stdout.buffer.write(chunk)
    sys.stdout.buffer.flush()
    tail += chunk.decode("utf-8", "replace")
    tail = tail[-4000:]
    if "Please reset the device" in tail and not notified_reset:
        print("\n>>> MARK_RESET_NOW <<<\n", flush=True)
        notified_reset = True
    if "Start download" in tail and not notified_download:
        print("\n>>> MARK_DOWNLOAD_STARTED <<<\n", flush=True)
        notified_download = True
p.wait()
print("EXIT", p.returncode, flush=True)
