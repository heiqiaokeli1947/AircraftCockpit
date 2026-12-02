"""BNO085 I2C 数据源（GY-BNO08x，0x4B），接口与 bno_source.py 一致。

硬件：SDA=GPIO13 / SCL=GPIO14 独立 I2C0（默认），不与触摸共用。
协议细节见 drivers/bno_i2c.py 顶部说明（STOP 分隔读、通道 2/3、批量包）。
"""
import math
import time

from machine import I2C, Pin, SoftI2C

import config as C
from drivers.bno_i2c import BnoI2c
from sources.base import AttitudeSource

STALE_MS = 500
DEG = 57.29578
# 热插拔/断链自愈：无数据超过 STALE_RECOVER_MS 判定断链，每 RECOVER_MS 重连一次。
# 重连前先做单次在线探测（驱动 present()），模块没插时立即返回，不会卡 UI。
STALE_RECOVER_MS = 2500
RECOVER_MS = 3000


class BnoI2cSource(AttitudeSource):
    name = "BNO"

    def __init__(self):
        self.i2c = None
        self.dev = None
        self._latest = None
        self._last = 0
        self._t0 = 0
        self._retry_t = 0
        self._print_t = 0
        self.frames = 0
        self.drop = 0
        # 零位校准偏移（SYS 页“姿态校准”写入）
        self.off_yaw = 0.0
        self.off_pitch = 0.0
        self.off_roll = 0.0
        # 轴向符号：模块平放、Y 朝机头、Z 朝上；上板后按实测翻
        self.sign_pitch = 1.0
        self.sign_roll = 1.0
        self.inv_yaw = False

    def start(self):
        self.stop()                  # 释放可能已占用的 I2C(0)，否则重复初始化会 ValueError
        self._retry_t = time.ticks_ms()
        self._latest = None
        try:
            sda = Pin(C.PIN_BNO_SDA)
            scl = Pin(C.PIN_BNO_SCL)
            if C.BNO_SOFT_I2C:
                self.i2c = SoftI2C(sda=sda, scl=scl, freq=C.BNO_I2C_FREQ)
            else:
                try:   # 限时，避免模块异常时阻塞整个 UI
                    self.i2c = I2C(0, sda=sda, scl=scl,
                                   freq=C.BNO_I2C_FREQ, timeout=20)
                except (TypeError, ValueError):
                    self.i2c = I2C(0, sda=sda, scl=scl,
                                   freq=C.BNO_I2C_FREQ)
            self.dev = BnoI2c(self.i2c, C.BNO_I2C_ADDR)
            self._t0 = time.ticks_ms()
            self.frames = 0
            ok = self.dev.init()
            if ok:
                print("BNO-I2C: addr=%s init=True" % hex(C.BNO_I2C_ADDR))
        except Exception as exc:
            self.dev = None
            print("BNO-I2C: start failed:", exc)

    def _maybe_recover(self, now):
        """热插拔自愈：节流后重建总线与设备（重新软复位 + 使能报告）。"""
        if time.ticks_diff(now, self._retry_t) < RECOVER_MS:
            return
        if time.ticks_diff(now, self._print_t) >= 30000:
            self._print_t = now
            print("BNO-I2C: link lost, reconnecting...")
        self.start()

    def poll(self):
        now = time.ticks_ms()
        if self.dev is None or self.dev.dead:
            # 未连接 / 连续失败判死：周期性重连（模块插回后自动恢复）
            self._maybe_recover(now)
            return None
        q = self.dev.poll()
        now = time.ticks_ms()
        if q:
            qi, qj, qk, qw = q
            yaw = math.atan2(2 * (qw * qk + qi * qj),
                             1 - 2 * (qj * qj + qk * qk)) * DEG
            s = 2 * (qw * qj - qk * qi)
            if s > 1.0:
                s = 1.0
            elif s < -1.0:
                s = -1.0
            pitch = math.asin(s) * DEG
            roll = math.atan2(2 * (qw * qi + qj * qk),
                              1 - 2 * (qi * qi + qj * qj)) * DEG
            self._latest = (yaw, pitch, roll)
            self._last = now
            self.frames += 1

        if self._latest is None:
            # 总线已通但一直没报告（模块内部异常）→ 同样周期性重建
            self._maybe_recover(now)
            return None
        if time.ticks_diff(now, self._last) > STALE_RECOVER_MS:
            # 设备还在线但长时间没报告（模块内部挂起 / 线接触不良瞬断）→ 也重连
            self._maybe_recover(now)
            return None
        if time.ticks_diff(now, self._last) > STALE_MS:
            return None
        yaw, pitch, roll = self._latest
        yaw = yaw - self.off_yaw
        pitch = self.sign_pitch * (pitch - self.off_pitch)
        roll = self.sign_roll * (roll - self.off_roll)
        if self.inv_yaw:
            yaw = -yaw
        yaw %= 360
        return {
            "yaw": yaw, "pitch": pitch, "roll": roll, "hdg": yaw,
            "alt_ft": 0.0, "ias_kt": 0.0,
            "ax": 0.0, "ay": 0.0, "az": 0.0,
            "valid": True, "drop_cnt": self.drop,
        }

    def calibrate_zero(self):
        if self._latest is None:
            return False
        self.off_yaw, self.off_pitch, self.off_roll = self._latest
        return True

    def stop(self):
        self.dev = None
        if self.i2c is not None:
            try:
                self.i2c.deinit()
            except Exception:
                pass
            self.i2c = None

    def status(self):
        if self.dev is None:
            return "I2C FAIL"
        if self.dev.dead:
            return "I2C LOST"
        if self._latest is None:
            return "NO DATA"
        age = time.ticks_diff(time.ticks_ms(), self._last)
        if age > STALE_MS:
            return "STALE"
        dt = time.ticks_diff(time.ticks_ms(), self._t0) or 1
        return "ok %dHz" % (self.frames * 1000 // dt)
