"""SYS 系统自检页：组件状态两列布局、数据源切换、姿态校准、FPS/堆/运行时长。

布局约束：内容区 = 状态栏(26) 到底部 tabs(y=290) 之间。初版 8 行单列 +
按钮 y=280 撞上 tabs(290)，现改两列 4 行 + 按钮行 y=206，底部留提示行。
"""
import lvgl as lv

import config as C
import ui.theme as T


def _button(parent, x, y, w, h, text, cb):
    btn = lv.button(parent)
    btn.set_size(w, h)
    btn.set_pos(x, y)
    btn.set_style_radius(8, 0)
    btn.set_style_bg_color(T.HEX(0x1A2230), 0)
    btn.set_style_bg_opa(T.OPA_COVER, 0)
    btn.set_style_border_width(1, 0)
    btn.set_style_border_color(T.HEX(C.C_BORDER), 0)
    lab = T.label(btn, text, font=T.F_MONO_16, color=C.C_INK)
    lab.set_align(lv.ALIGN.CENTER)
    btn.add_event_cb(lambda e: cb(), lv.EVENT.CLICKED, None)
    return btn


class SysPage:
    NAME = "SYS"
    # (key, 列) 列0=左 列1=右
    L_ROWS = ("DISP", "TOUCH", "SOURCE", "ATT")
    R_ROWS = ("BNO", "FPS", "HEAP", "UPTIME")

    def __init__(self, parent, on_source=None, on_calibrate=None):
        self.on_source = on_source
        self.on_calibrate = on_calibrate
        self.root = lv.obj(parent)
        self.root.set_size(C.DISP_W, C.DISP_H)
        self.root.set_pos(0, 0)
        self.root.set_style_bg_opa(T.OPA_TRANSP, 0)
        self.root.set_style_border_width(0, 0)
        self.root.set_style_pad_all(0, 0)
        self.root.remove_flag(lv.obj.FLAG.SCROLLABLE)

        title = T.label(self.root, "SYSTEM", font=T.F_SONG_20, color=C.C_INK)
        title.set_pos(20, 34)

        self.rows = {}
        for col, names in ((0, self.L_ROWS), (1, self.R_ROWS)):
            kx = 24 if col == 0 else 264
            vx = 122 if col == 0 else 362
            y = 78
            for name in names:
                k_lab = T.label(self.root, name, font=T.F_MONO_16, color=C.C_DIM)
                k_lab.set_pos(kx, y)
                v_lab = T.label(self.root, "-", font=T.F_MONO_16, color=C.C_INK)
                v_lab.set_pos(vx, y)
                self.rows[name] = v_lab
                y += 28

        sep = T.plain(self.root, C.DISP_W - 48, 1, bg=C.C_BORDER)
        sep.set_pos(24, 192)

        _button(self.root, 24, 206, 128, 40, "SIM",
                lambda: self._emit_source("SIM"))
        _button(self.root, 168, 206, 128, 40, "BNO",
                lambda: self._emit_source("BNO"))
        _button(self.root, 312, 206, 144, 40, "ZERO ATT",
                lambda: self._emit_cal())

        tip = T.label(self.root, "ZERO: or hold OK button 2s on any page",
                      font=T.F_MONO_14, color=C.C_MUTE)
        tip.set_pos(24, 256)

        self._last = {}

    def _emit_source(self, src):
        if self.on_source:
            self.on_source(src)

    def _emit_cal(self):
        if self.on_calibrate:
            self.on_calibrate()

    def set_visible(self, vis):
        if vis:
            self.root.remove_flag(lv.obj.FLAG.HIDDEN)
        else:
            self.root.add_flag(lv.obj.FLAG.HIDDEN)

    def _set(self, key, text, color=C.C_INK):
        if self._last.get(key) == (text, color):
            return
        self._last[key] = (text, color)
        lab = self.rows[key]
        lab.set_text(text)
        lab.set_style_text_color(T.HEX(color), 0)

    def update(self, state, tp_available, src_status, bno_status, heap):
        self._set("DISP", "OK", C.C_OK)
        self._set("TOUCH", "OK" if tp_available else "FAIL",
                  C.C_OK if tp_available else C.C_DANGER)
        self._set("SOURCE", state.source,
                  C.C_INFO if state.source == "SIM" else C.C_WARN)
        self._set("ATT", "OK" if state.valid else "FAIL",
                  C.C_OK if state.valid else C.C_DANGER)
        self._set("BNO", bno_status,
                  C.C_OK if bno_status.startswith("ok") else C.C_DANGER)
        self._set("FPS", "%d" % int(state.fps),
                  C.C_OK if state.fps >= 15 else C.C_WARN)
        self._set("HEAP", "%dKB" % (heap // 1024), C.C_INK)
        self._set("UPTIME", "%ds" % int(state.uptime_s), C.C_INK)
