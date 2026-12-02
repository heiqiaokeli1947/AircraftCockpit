import time
from machine import I2C, Pin, SoftI2C

import config as C


class SensorBus:
    """Single owner of GPIO13/14. Clients reacquire the bus after recovery."""

    def __init__(self):
        self.bus = None
        self.generation = 0
        self.retry_at = time.ticks_ms()
        self.sda = Pin(C.PIN_BNO_SDA, Pin.OPEN_DRAIN, value=1)
        self.scl = Pin(C.PIN_BNO_SCL, Pin.OPEN_DRAIN, value=1)
        self._open()

    def _open(self):
        args = dict(sda=self.sda, scl=self.scl, freq=C.BNO_I2C_FREQ)
        if C.BNO_SOFT_I2C:
            self.bus = SoftI2C(timeout=2000, **args)
        else:
            self.bus = I2C(0, timeout=2000, **args)
        self.generation += 1

    def recover(self):
        # An absent device NACKs without holding either line low.
        now = time.ticks_ms()
        if time.ticks_diff(now, self.retry_at) < 0 or (self.sda.value() and self.scl.value()):
            return
        self.retry_at = time.ticks_add(now, 3000)
        if hasattr(self.bus, "deinit"):
            self.bus.deinit()
        self.sda.init(Pin.OPEN_DRAIN, value=1)
        self.scl.init(Pin.OPEN_DRAIN, value=1)
        for _ in range(9):
            if self.sda.value() or not self.scl.value():
                break
            self.scl.value(0)
            time.sleep_us(5)
            self.scl.value(1)
            time.sleep_us(5)
        if self.scl.value():
            self.scl.value(0)
            self.sda.value(0)
            time.sleep_us(5)
            self.scl.value(1)
            time.sleep_us(5)
            self.sda.value(1)
        self._open()
