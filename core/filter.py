"""姿态滤波：低通 + 死区 + 升降速度微分。

零分配：feed() 就地写 FlightState，不创建新对象。
模拟数据干净时直通；接 BNO085 后低通抑制噪声。
"""
import config as C


class AttitudeFilter:
    def __init__(self, alpha=0.6, deadzone_deg=0.3):
        self.alpha = alpha          # 0=不更新 1=无滤波
        self.deadzone = deadzone_deg
        self._pitch = 0.0
        self._roll = 0.0
        self._yaw = 0.0
        self._alt = 0.0
        self._last_alt_t = 0
        self._vs = 0.0

    def reset(self):
        self._pitch = 0.0
        self._roll = 0.0
        self._yaw = 0.0
        self._alt = 0.0
        self._last_alt_t = 0
        self._vs = 0.0

    def feed(self, sample, state, now=0):
        if sample is None:
            return
        a = self.alpha
        # 低通
        p = sample.get("pitch", 0.0)
        r = sample.get("roll", 0.0)
        y = sample.get("yaw", 0.0)
        self._pitch += a * (p - self._pitch)
        self._roll += a * (r - self._roll)
        # yaw 环绕处理（避免 359->1 时滤波穿越）
        dy = y - self._yaw
        if dy > 180:
            dy -= 360
        elif dy < -180:
            dy += 360
        self._yaw = (self._yaw + a * dy) % 360

        # 死区：极小变化不动，减少无意义重绘
        if abs(self._pitch - p) < self.deadzone:
            self._pitch = p
        if abs(self._roll - r) < self.deadzone:
            self._roll = r

        # 高度与升降速度
        alt = sample.get("alt_ft", 0.0)
        if self._last_alt_t:
            dt = (now - self._last_alt_t) / 1000.0
            if dt > 0.02:
                vs = (alt - self._alt) / dt * 60.0  # ft/min
                self._vs += 0.3 * (vs - self._vs)
        self._alt = alt
        self._last_alt_t = now

        state.pitch = self._pitch
        state.roll = self._roll
        state.yaw = self._yaw
        state.hdg = sample.get("hdg", self._yaw)
        state.alt_ft = alt
        state.ias_kt = sample.get("ias_kt", 0.0)
        state.vs_fpm = self._vs
        state.ax = sample.get("ax", 0.0)
        state.ay = sample.get("ay", 0.0)
        state.az = sample.get("az", 1.0)
        state.valid = sample.get("valid", True)
        if "drop_cnt" in sample:
            state.drop_cnt = sample["drop_cnt"]
