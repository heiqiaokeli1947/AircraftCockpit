"""三按键消抖扫描（Pin.IN PULL_UP，按下接地）。

scan(now) 非阻塞，返回事件名：'prev' / 'next' / 'ok' / 'ok_long' / None。
软件消抖 20ms，不用中断，避免与 LVGL 争抢。
"""
from machine import Pin

import config as C


class Buttons:
    def __init__(self):
        self._pins = {
            "prev": Pin(C.PIN_BTN_PREV, Pin.IN, Pin.PULL_UP),
            "next": Pin(C.PIN_BTN_NEXT, Pin.IN, Pin.PULL_UP),
            "ok": Pin(C.PIN_BTN_OK, Pin.IN, Pin.PULL_UP),
        }
        self._last = dict((k, 1) for k in self._pins)      # 上一次稳定电平
        self._candidate = dict((k, 1) for k in self._pins) # 候选电平
        self._count = dict((k, 0) for k in self._pins)
        self._press_at = dict((k, 0) for k in self._pins)
        self._long_fired = dict((k, False) for k in self._pins)
        self._debounce = C.BTN_DEBOUNCE_MS

    def scan(self, now):
        for name, pin in self._pins.items():
            raw = pin.value()
            if raw == self._candidate[name]:
                self._count[name] = min(5, self._count[name] + 1)
            else:
                self._candidate[name] = raw
                self._count[name] = 1
            if self._count[name] >= 3 and raw != self._last[name]:
                self._last[name] = raw
                if raw == 0:                 # 按下
                    self._press_at[name] = now
                    self._long_fired[name] = False
                    return name
                else:                        # 释放
                    pass
            # 长按检测（OK）
            if name == "ok" and self._last[name] == 0 and not self._long_fired[name]:
                if now - self._press_at[name] >= C.BTN_LONG_PRESS_MS:
                    self._long_fired[name] = True
                    return "ok_long"
        return None
