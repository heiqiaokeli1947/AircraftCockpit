"""背光 PWM（GPIO17），高电平点亮。频率 >=2kHz 避免可见闪烁。"""
from machine import Pin, PWM

import config as C


class Backlight:
    def __init__(self, percent=100):
        self._pwm = PWM(Pin(C.PIN_LCD_BL), freq=2000, duty_u16=0)
        self._percent = 0
        self.set(percent)

    def set(self, percent):
        p = max(0, min(100, int(percent)))
        if p == self._percent:
            return
        self._pwm.duty_u16(int(p * 65535 / 100))
        self._percent = p

    def get(self):
        return self._percent
