"""PFD 主飞行显示页：姿态球 + 空速带 + 高度带 + 航向带 + 读数。

布局（480x320）：
  状态栏 0..26
  ADI 122..358 x 34..234（canvas，单对象整幅重绘，1 次 flush）
  左右带各 104x200（x=6 / x=370）
  读数框 76x34 贴带内侧；VS 小框在高度读数下方
  航向带 122..358 x 240..270，中心读数框压在带上（G1000 lubber 框）
  标签页 290..320

性能：姿态每次 UI tick（默认 20Hz）整幅重绘；带按 TAPE_PERIOD_MS(5Hz) 节流。
"""
import time

import lvgl as lv

import config as C
import ui.theme as T
from ui.widgets.adi import ADI
from ui.widgets.tape import Tape


def _box(parent, x, y, w, h, font, fg=C.C_INK, bg=0x05080C,
         border=C.C_TAPE_BOX):
    box = lv.obj(parent)
    box.set_size(w, h)
    box.set_pos(x, y)
    box.set_style_radius(3, 0)
    box.set_style_bg_color(T.HEX(bg), 0)
    box.set_style_bg_opa(T.OPA_COVER, 0)
    box.set_style_border_width(1, 0)
    box.set_style_border_color(T.HEX(border), 0)
    box.set_style_pad_all(0, 0)
    box.remove_flag(lv.obj.FLAG.SCROLLABLE)
    lab = T.label(box, "", font=font, color=fg)
    lab.set_align(lv.ALIGN.CENTER)
    return box, lab


class PfdPage:
    NAME = "PFD"

    def __init__(self, parent, on_adi_frame=None):
        self.root = lv.obj(parent)
        self.root.set_size(C.DISP_W, C.DISP_H)
        self.root.set_pos(0, 0)
        self.root.set_style_bg_opa(T.OPA_TRANSP, 0)
        self.root.set_style_border_width(0, 0)
        self.root.set_style_pad_all(0, 0)
        self.root.remove_flag(lv.obj.FLAG.SCROLLABLE)

        self.adi = ADI(self.root, on_frame=on_adi_frame)

        # 空速带（左）：0..200kt，高值在上
        self.ias_tape = Tape(self.root, 6, 34, 104, 200, orient="vertical",
                             vmin=0, vmax=200, step=10, ppu=C.TAPE_PX_PER_KT,
                             major_every=2, label_every=2)
        # 高度带（右）：单位 100ft
        self.alt_tape = Tape(self.root, C.DISP_W - 110, 34, 104, 200,
                             orient="vertical", vmin=0, vmax=12000, step=200,
                             ppu=C.TAPE_PX_PER_100FT / 100.0,
                             major_every=5, label_every=5,
                             label_fn=lambda v: str(v // 100))
        # 航向带（底部，环绕）；数字在上、刻度在下，中心读数框压在上面
        self.hdg_tape = Tape(self.root, 122, 240, 236, 30, orient="horizontal",
                             vmin=0, vmax=360, step=10, ppu=C.HDG_PX_PER_DEG,
                             wrap=True, major_every=3, label_every=3,
                             show_center=False,
                             labels={0: "N", 90: "E", 180: "S", 270: "W"})

        # 读数框：黑底白框等宽数字
        self.ias_box, self.ias_lab = _box(self.root, 34, 117, 76, 34,
                                          T.F_MONO_24)
        self.alt_box, self.alt_lab = _box(self.root, C.DISP_W - 110, 117,
                                          76, 34, T.F_MONO_24)
        self.vs_box, self.vs_lab = _box(self.root, C.DISP_W - 110, 157,
                                        76, 22, T.F_MONO_14)
        # 航向读数（压在航向带正中）
        self.hdg_box, self.hdg_lab = _box(self.root, 122 + 118 - 28, 244,
                                          56, 22, T.F_MONO_16)

        self._last = {}
        self._tape_t = 0

    def set_visible(self, vis):
        if vis:
            self.root.remove_flag(lv.obj.FLAG.HIDDEN)
        else:
            self.root.add_flag(lv.obj.FLAG.HIDDEN)

    def _set(self, key, value):
        if self._last.get(key) == value:
            return False
        self._last[key] = value
        return True

    def update(self, state):
        # 姿态：每次 UI tick 重绘（canvas 整幅 ≈ 7ms 绘制 + 20ms flush）
        self.adi.update(state.pitch, state.roll)

        now = time.ticks_ms()
        if time.ticks_diff(now, self._tape_t) < C.TAPE_PERIOD_MS:
            return
        self._tape_t = now
        self.ias_tape.set_value(state.ias_kt)
        self.alt_tape.set_value(state.alt_ft)
        self.hdg_tape.set_value(state.hdg)

        ias = "%d" % int(state.ias_kt)
        if self._set("ias", ias):
            self.ias_lab.set_text(ias)
        alt = "%05d" % int(state.alt_ft)
        if self._set("alt", alt):
            self.alt_lab.set_text(alt)
        vs = int(state.vs_fpm)
        vstxt = "VS %s%d" % ("+" if vs >= 0 else "", vs)
        if self._set("vs", vstxt):
            self.vs_lab.set_text(vstxt)
        hdgtxt = "%03d" % (int(state.hdg) % 360)
        if self._set("hdg", hdgtxt):
            self.hdg_lab.set_text(hdgtxt)
