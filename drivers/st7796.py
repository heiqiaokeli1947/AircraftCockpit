"""ST7796S 480x320 横屏 SPI 驱动（LVGL flush 回调）。

面板初始化参数参考 SmartAquariumController，显示方向和反相设置以 Cockpit 实机为准：
MADCTL=0x28（MV|BGR，横屏不镜像）；反相由 C.LCD_INVERT 决定（3.5" 需 INVON）。
像素格式 RGB565_SWAPPED 在 LVGL 侧设置，本驱动只负责按窗口推送字节。
"""
import time
from machine import Pin, SPI

import config as C


class ST7796:
    WIDTH = C.DISP_W
    HEIGHT = C.DISP_H

    def __init__(self):
        self.cs = Pin(C.PIN_LCD_CS, Pin.OUT, value=1)
        self.dc = Pin(C.PIN_LCD_DC, Pin.OUT, value=1)
        self.rst = Pin(C.PIN_LCD_RST, Pin.OUT, value=1)
        # SPI2：MISO=16 仅用于读屏 ID/自检，日常刷屏走 MOSI 单向写入。
        self.spi = SPI(C.SPI_HOST, baudrate=C.SPI_BAUD, polarity=0, phase=0,
                       sck=Pin(C.PIN_LCD_SCK), mosi=Pin(C.PIN_LCD_MOSI),
                       miso=Pin(C.PIN_LCD_MISO))
        self._init_panel()

    def _write(self, command, data=None):
        self.cs.value(0)
        self.dc.value(0)
        self.spi.write(bytes((command,)))
        if data:
            self.dc.value(1)
            self.spi.write(data if isinstance(data, bytes) else bytes(data))
        self.cs.value(1)

    def _init_panel(self):
        self.rst.value(0)
        time.sleep_ms(20)
        self.rst.value(1)
        time.sleep_ms(120)
        self._write(0x01)                 # 软件复位
        time.sleep_ms(120)
        self._write(0x11)                 # 退出休眠
        time.sleep_ms(120)
        self._write(0x3A, b"\x55")        # RGB565
        # 同型模组参考的电源、帧率与 gamma 参数
        self._write(0xF0, b"\xC3")
        self._write(0xF0, b"\x96")
        self._write(0xB4, b"\x01")
        self._write(0xB7, b"\xC6")
        self._write(0xB9, b"\x02\xE0")
        self._write(0xC0, b"\x80\x16")
        self._write(0xC1, b"\x15")
        self._write(0xC2, b"\xA7")
        self._write(0xC5, b"\x23")
        self._write(0xE8, b"\x40\x8A\x00\x00\x29\x19\xA5\x33")
        self._write(0xE0, b"\xF0\x09\x0B\x06\x04\x15\x2F\x54\x42\x3C\x17\x14\x18\x1B")
        self._write(0xE1, b"\xE0\x09\x0B\x06\x04\x03\x2B\x43\x42\x3B\x16\x14\x17\x1B")
        self._write(0xF0, b"\x3C")
        self._write(0xF0, b"\x69")
        self._write(0x3A, b"\x55")        # 扩展命令后再次确认 RGB565
        self._write(0x36, b"\x28")        # MV|BGR，480x320 横屏且不左右镜像
        # 3.5" 与 4" 面板的默认反相位相反：由 C.LCD_INVERT 选择 INVON(0x21)/INVOFF(0x20)
        self._write(0x21 if C.LCD_INVERT else 0x20)
        self._write(0x13)
        time.sleep_ms(10)
        self._write(0x29)
        time.sleep_ms(120)

    def _window(self, x1, y1, x2, y2):
        self._write(0x2A, bytes((x1 >> 8, x1 & 0xFF, x2 >> 8, x2 & 0xFF)))
        self._write(0x2B, bytes((y1 >> 8, y1 & 0xFF, y2 >> 8, y2 & 0xFF)))
        self._write(0x2C)

    def flush(self, display, area, color_p):
        """LVGL 9 局部刷新回调；像素缓冲不复制，直接交给 SPI。"""
        try:
            x1, y1 = area.x1, area.y1
            x2, y2 = area.x2, area.y2
            size = (x2 - x1 + 1) * (y2 - y1 + 1) * 2
            self._window(x1, y1, x2, y2)
            self.cs.value(0)
            self.dc.value(1)
            self.spi.write(color_p.__dereference__(size))
            self.cs.value(1)
        except Exception as exc:
            print("LCD flush:", exc)
        finally:
            display.flush_ready()

    def blit(self, buf, w, h, x, y):
        """绕过 LVGL 直推一块已排好字节序的 RGB565 像素（用于自绘姿态球）。
        省掉 LVGL 逐像素拷贝（实测 ≈15ms/帧），只花 SPI 时间。"""
        self._window(x, y, x + w - 1, y + h - 1)
        self.cs.value(0)
        self.dc.value(1)
        self.spi.write(buf)
        self.cs.value(1)

    def clear(self, color=0):
        self._window(0, 0, self.WIDTH - 1, self.HEIGHT - 1)
        pixel = bytes((color >> 8, color & 0xFF))
        block = pixel * (self.WIDTH * 2)
        self.cs.value(0)
        self.dc.value(1)
        for _ in range(self.HEIGHT):
            self.spi.write(block)
        self.cs.value(1)

    def read_id(self):
        """走 MISO=16 读屏 ID（0x04 命令），用于 SPI 读链路自检。"""
        self.cs.value(0)
        self.dc.value(0)
        self.spi.write(b"\x04")
        self.dc.value(1)
        data = self.spi.read(5)
        self.cs.value(1)
        return data
