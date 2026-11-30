"""BNO085 UART-RVC 数据源（code-only：未在本机硬件验证）。

打开 UART1（RX=5/TX=4 @115200），持续读取 RVC 帧并解析。
无数据超过 STALE_MS 则标记 invalid，供上层回退模拟或显示 ATT FAIL。
"""
import time
from machine import UART, Pin

import config as C
from drivers.bno_rvc import RvcParser
from sources.base import AttitudeSource

STALE_MS = 500


class BnoSource(AttitudeSource):
    name = "BNO"

    def __init__(self):
        self.uart = None
        self.parser = RvcParser()
        self._latest = None
        self._last_frame = 0
        self._drop_total = 0
        self.frames = 0
        # 零位校准偏移（SYS 页“姿态校准”写入）
        self.off_yaw = 0.0
        self.off_pitch = 0.0
        self.off_roll = 0.0
        # 轴向映射符号（模块平放 Y 指向机头、Z 朝上；接硬件后按实测翻）
        self.sign_pitch = 1.0
        self.sign_roll = 1.0
        self.inv_yaw = False

    def start(self):
        try:
            self.uart = UART(1, baudrate=C.BNO_BAUD, bits=8, parity=None, stop=1,
                             rx=Pin(C.PIN_BNO_RX), tx=Pin(C.PIN_BNO_TX),
                             timeout=0)
            print("BNO: UART1 opened rx=%d tx=%d" % (C.PIN_BNO_RX, C.PIN_BNO_TX))
        except Exception as exc:
            self.uart = None
            print("BNO: UART init failed:", exc)

    def poll(self):
        if self.uart is None:
            return None
        try:
            data = self.uart.read()
        except OSError:
            data = None
        if data:
            samples = self.parser.feed(data)
            if samples:
                s = samples[-1]
                self._latest = s
                self._last_frame = time.ticks_ms()
                self.frames += 1
                self._drop_total += s.get("drop", 0)
        now = time.ticks_ms()
        if self._latest is None or time.ticks_diff(now, self._last_frame) > STALE_MS:
            return None
        s = self._latest
        yaw = s["yaw"] - self.off_yaw
        pitch = self.sign_pitch * (s["pitch"] - self.off_pitch)
        roll = self.sign_roll * (s["roll"] - self.off_roll)
        if self.inv_yaw:
            yaw = -yaw
        yaw %= 360
        return {
            "yaw": yaw, "pitch": pitch, "roll": roll, "hdg": yaw,
            "alt_ft": 0.0, "ias_kt": 0.0,
            "ax": s["ax"], "ay": s["ay"], "az": s["az"],
            "valid": True, "drop_cnt": self._drop_total,
        }

    def calibrate_zero(self):
        """记录当前姿态为零位（SYS 页长按 OK 触发）。"""
        s = self._latest
        if s is None:
            return False
        self.off_yaw = s["yaw"]
        self.off_pitch = s["pitch"]
        self.off_roll = s["roll"]
        return True

    def stop(self):
        if self.uart is not None:
            try:
                self.uart.deinit()
            except Exception:
                pass
            self.uart = None

    def status(self):
        if self.uart is None:
            return "UART FAIL"
        if self._latest is None:
            return "NO DATA"
        age = time.ticks_diff(time.ticks_ms(), self._last_frame)
        if age > STALE_MS:
            return "STALE"
        return "ok %dHz" % (1000 // max(1, (age + 1)))
