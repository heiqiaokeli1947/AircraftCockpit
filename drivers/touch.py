"""FT6336U 电容触摸驱动（I2C 轮询 + LVGL pointer indev 回调）。

坐标映射做成可调标志，首次上板若触摸方向不对，改下面四个常量即可，
不用动解析逻辑。默认与 SmartAquariumController 实测一致。
"""
from machine import I2C, Pin
import time

import config as C

RETRY_MS = 1000   # 不可用时的重连间隔（单地址探测，成本 <0.3ms）

# 坐标映射（横屏 480x320）。首次校准时按实际现象翻转：
#   点左上却落在右上 -> 开 INV_X
#   点左上却落在左下 -> 开 INV_Y
#   点横向移动却纵向变化 -> 翻转 SWAP_XY
MAP_SWAP_XY = True
MAP_INV_X = False
MAP_INV_Y = True


class Touch:
    ADDRESS = C.TP_ADDR

    def __init__(self, i2c, width=C.DISP_W, height=C.DISP_H):
        self.i2c = i2c
        self.width = width
        self.height = height
        self.available = False
        self.errors = 0
        self._retry_t = 0
        try:
            self.available = self.ADDRESS in self.i2c.scan()
        except OSError:
            pass
        print("TP scan: available=%s addr=0x%02X" % (self.available, self.ADDRESS))

    def retry(self):
        """单地址探测（比全总线 scan 便宜得多），用于故障后自愈。"""
        try:
            self.i2c.readfrom_mem(self.ADDRESS, 0x02, 1)
            self.available = True
        except OSError:
            self.available = False
        return self.available

    def read(self, indev, data):
        """LVGL 指针输入回调；失败不抛异常，标记不可用并定期重连。"""
        data.state = 0
        data.continue_reading = False
        if not self.available:
            now = time.ticks_ms()
            if time.ticks_diff(now, self._retry_t) >= RETRY_MS:
                self._retry_t = now
                self.retry()
            return
        try:
            raw = self.i2c.readfrom_mem(self.ADDRESS, 0x02, 5)
            touches = raw[0] & 0x0F
            if touches:
                raw_x = ((raw[1] & 0x0F) << 8) | raw[2]
                raw_y = ((raw[3] & 0x0F) << 8) | raw[4]
                if MAP_SWAP_XY:
                    x, y = raw_y, raw_x
                else:
                    x, y = raw_x, raw_y
                if MAP_INV_X:
                    x = self.width - 1 - x
                if MAP_INV_Y:
                    y = self.height - 1 - y
                data.point.x = max(0, min(self.width - 1, x))
                data.point.y = max(0, min(self.height - 1, y))
                data.state = 1
        except OSError:
            self.errors += 1
            self.available = False
            self._retry_t = time.ticks_ms()
        data.continue_reading = False
