"""一键截取开发板 LVGL 屏幕为 PNG（配合 core/app.py 的 _maybe_shot）。

流程：上传 _shot 标记（可含页号）-> 硬复位 -> 冷启动约2.5s app 自动
lv.snapshot_take 当前屏存 /shot.rgb565 -> 串口出现 #SHOT saved -> 拉回原始
像素 -> 纯 Python 转 PNG（无 Pillow 依赖）。

用法：python _shot.py [页号0/1/2] [输出.png]
  页号省略 = 冷启动默认页（PFD）。例：python _shot.py 2 sys.png
注意：mpremote 文件操作会打断 app 主循环，截图已在冷启动中完成落盘，无影响。
"""
import os
import re
import struct
import subprocess
import sys
import time
import zlib

import serial

COM = "COM35"
MP = r"C:\Users\Administrator\AppData\Local\Programs\Python\Python314\Scripts\mpremote.exe"
HERE = os.path.dirname(os.path.abspath(__file__))


def run_mp(*args, tries=5):
    # 本地参数一律用相对文件名 + cwd=HERE：mpremote 把含 ':' 的 Windows
    # 盘符绝对路径（d:\...）误判为设备远程路径，导致 get 静默不写本地文件。
    for i in range(tries):
        r = subprocess.run([MP, "connect", COM] + list(args),
                           capture_output=True, cwd=HERE)
        if r.returncode == 0:
            return r.stdout
        time.sleep(1.1)
    raise SystemExit("mpremote failed: %s\n%s" %
                     (args, r.stderr.decode("utf-8", "replace")))


def to_png(data, w, h, swapped, path):
    n = w * h * 2
    if len(data) < n:
        raise SystemExit("short rgb565 file: %d < %d" % (len(data), n))
    raw = bytearray()
    for y in range(h):
        raw.append(0)  # PNG filter: None
        base = y * w * 2
        for x in range(w):
            i = base + x * 2
            a, b = data[i], data[i + 1]
            v = ((a << 8) | b) if swapped else ((b << 8) | a)
            r = (v >> 11) & 31
            g = (v >> 5) & 63
            bl = v & 31
            raw += bytes(((r << 3) | (r >> 2),
                          (g << 2) | (g >> 4),
                          (bl << 3) | (bl >> 2)))

    def chunk(tag, payload):
        c = tag + payload
        return (struct.pack(">I", len(payload)) + c +
                struct.pack(">I", zlib.crc32(c) & 0xFFFFFFFF))

    png = b"\x89PNG\r\n\x1a\n"
    png += chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
    png += chunk(b"IDAT", zlib.compress(bytes(raw), 6))
    png += chunk(b"IEND", b"")
    with open(path, "wb") as f:
        f.write(png)


def main():
    page = sys.argv[1] if len(sys.argv) > 1 else ""
    out = sys.argv[2] if len(sys.argv) > 2 else "shot.png"
    marker = os.path.join(HERE, "_shot")
    with open(marker, "w") as f:
        f.write(page)
    run_mp("fs", "cp", "_shot", ":_shot")
    print("[1/3] marker uploaded, hard reset + waiting for snapshot...")

    s = serial.Serial(COM, 115200, dsrdtr=False)
    s.dtr = False
    s.rts = True
    time.sleep(0.2)
    s.rts = False
    time.sleep(0.5)
    s.timeout = 0.2
    t0 = time.time()
    log = b""
    meta = None
    while time.time() - t0 < 20:
        d = s.read(4096)
        if d:
            log += d
            m = re.search(rb"#SHOT saved (\S+) (\d+) bytes (\d+)x(\d+) "
                          rb"cf=(\d+) sw=(\d+)", log)
            if m:
                meta = m
                time.sleep(0.5)
                break
    s.close()
    sys.stdout.buffer.write(log)
    if not meta:
        raise SystemExit("\nno #SHOT saved within 20s (see log above)")
    w, h = int(meta.group(3)), int(meta.group(4))
    swapped = meta.group(6) == b"1"
    print("\n[2/3] snapshot %dx%d cf=%s swapped=%s, downloading..." %
          (w, h, meta.group(5).decode(), swapped))

    raw = os.path.join(HERE, "shot.rgb565")
    # 本机 mpremote 版本无 fs get/put（静默忽略且 exit=0）；下载用 cp :remote local
    run_mp("fs", "cp", ":/shot.rgb565", "shot.rgb565")
    with open(raw, "rb") as f:
        data = f.read()
    to_png(data, w, h, swapped, os.path.join(HERE, out))
    print("[3/3] PNG saved: %s (%dx%d)" % (out, w, h))


if __name__ == "__main__":
    main()
