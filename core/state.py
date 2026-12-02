"""飞行状态容器（可变，零分配更新）。"""


class FlightState:
    __slots__ = (
        "pitch", "roll", "yaw", "hdg",
        "alt_ft", "ias_kt", "vs_fpm",
        "ground_kmh", "elevation_m", "gps_status",
        "ax", "ay", "az",
        "valid", "drop_cnt", "fps",
        "source", "uptime_s",
    )

    def __init__(self):
        self.pitch = 0.0
        self.roll = 0.0
        self.yaw = 0.0
        self.hdg = 0.0
        self.alt_ft = 0.0
        self.ias_kt = 0.0
        self.vs_fpm = 0.0
        self.ground_kmh = self.elevation_m = None
        self.gps_status = "GPS OFF"
        self.ax = 0.0
        self.ay = 0.0
        self.az = 1.0
        self.valid = False
        self.drop_cnt = 0
        self.fps = 0.0
        self.source = "SIM"
        self.uptime_s = 0.0

    def reset(self):
        for f in self.__slots__:
            if f == "valid":
                self.valid = False
            elif f in ("drop_cnt",):
                self.drop_cnt = 0
            elif f in ("fps", "uptime_s", "source"):
                pass
            else:
                setattr(self, f, 0.0)
