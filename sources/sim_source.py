"""软件模拟飞行数据源（BNO085 未连接时使用）。

生成平滑机动：滚转/俯仰正弦，航向由标准转弯公式积分，
空速缓变，高度随俯仰爬升/下降并被弱恢复力约束在中空。
所有量写回同一个 dict，poll 零分配。
"""
import math
import time

from sources.base import AttitudeSource


class SimSource(AttitudeSource):
    name = "SIM"

    def __init__(self):
        self._t0 = None
        self._last_t = 0
        self._yaw = 0.0
        self._alt = 3000.0
        # 可复用样本（零分配）
        self._s = {
            "pitch": 0.0, "roll": 0.0, "yaw": 0.0, "hdg": 0.0,
            "alt_ft": 0.0, "ias_kt": 0.0, "vs_fpm": 0.0,
            "ax": 0.0, "ay": 0.0, "az": 1.0,
            "valid": True, "drop_cnt": 0,
        }

    def start(self):
        self._t0 = time.ticks_ms()
        self._last_t = self._t0
        self._yaw = 0.0
        self._alt = 3000.0

    def poll(self):
        now = time.ticks_ms()
        if self._t0 is None:
            self.start()
        dt = (now - self._last_t) / 1000.0
        if dt < 0:
            dt = 0
        self._last_t = now
        t = (now - self._t0) / 1000.0

        roll = 25.0 * math.sin(2 * math.pi * t / 18.0)
        pitch = 10.0 * math.sin(2 * math.pi * t / 26.0) + \
                2.5 * math.sin(2 * math.pi * t / 6.5)
        ias = 120.0 + 22.0 * math.sin(2 * math.pi * t / 32.0)

        # 标准转弯率（度/秒）≈ 1091 * tan(roll) / V_kt
        yaw_rate = (1091.0 * math.tan(math.radians(roll))) / max(ias, 60.0)
        self._yaw = (self._yaw + yaw_rate * dt) % 360

        # 升降速度随俯仰：10° 约 1800 fpm
        vs = pitch * 180.0
        self._alt += vs / 60.0 * dt
        # 弱恢复力，把高度拉回 3000ft 附近，避免飞出带外
        self._alt += (3000.0 - self._alt) * 0.002 * dt

        s = self._s
        s["pitch"] = pitch
        s["roll"] = roll
        s["yaw"] = self._yaw
        s["hdg"] = self._yaw
        s["alt_ft"] = self._alt
        s["ias_kt"] = ias
        s["vs_fpm"] = vs
        s["ax"] = 0.0
        s["ay"] = math.sin(math.radians(roll)) * 0.5
        s["az"] = math.cos(math.radians(pitch))
        s["valid"] = True
        return s

    def stop(self):
        pass

    def status(self):
        return "ok (sim maneuver)"
