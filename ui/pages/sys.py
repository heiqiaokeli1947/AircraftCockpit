"""SYS 系统自检页：组件状态两列布局、数据源切换、姿态校准、FPS/堆/运行时长。

布局约束：内容区 = 状态栏(26) 到底部 tabs(y=290) 之间。初版 8 行单列 +
按钮 y=280 撞上 tabs(290)，现改两列 4 行 + 按钮行 y=206，底部留提示行。
"""
import lvgl as lv

import config as C
import ui.theme as T
from drivers.ds3231 import days_in_month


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

    def __init__(self, parent, environment, on_source=None, on_calibrate=None):
        self.environment = environment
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

        buttons = (
            ("SIM", lambda: self._emit_source("SIM")),
            ("BNO", lambda: self._emit_source("BNO")),
            ("ZERO ATT", self._emit_cal),
            ("SET CLOCK", self._open_clock),
        )
        for i, (text, callback) in enumerate(buttons):
            _button(self.root, 24 + 110 * i, 206, 102, 40, text, callback)

        self.clock_status = T.label(self.root, "", font=T.F_MONO_14, color=C.C_DIM)
        self.clock_status.set_pos(24, 258)

        self.editor = T.panel(self.root, 444, 246, bg=C.C_BG)
        self.editor.set_pos(18, 35)
        title = T.label(self.editor, "SET LOCAL TIME", font=T.F_MONO_16, color=C.C_ACCENT)
        title.set_pos(20, 14)
        self.clock_fields = []
        self._month_days = 0
        ranges = (("YEAR", 2024, 2100), ("MONTH", 1, 13), ("DAY", 1, 32),
                  ("HOUR", 0, 24), ("MIN", 0, 60))
        for i, (caption, start, end) in enumerate(ranges):
            x = 17 + i * 83
            label = T.label(self.editor, caption, font=T.F_MONO_14, color=C.C_DIM)
            label.set_pos(x + 5, 47)
            wheel = lv.roller(self.editor)
            wheel.set_style_text_font(T.F_MONO_24, lv.PART.MAIN)
            wheel.set_style_text_font(T.F_MONO_24, lv.PART.SELECTED)
            wheel.set_style_text_color(T.HEX(C.C_DIM), lv.PART.MAIN)
            wheel.set_style_text_color(T.HEX(C.C_ACCENT), lv.PART.SELECTED)
            wheel.set_style_bg_color(T.HEX(C.C_TAB_BG), lv.PART.MAIN)
            wheel.set_style_bg_color(T.HEX(C.C_TAB_ACTIVE), lv.PART.SELECTED)
            wheel.set_style_border_color(T.HEX(C.C_TAB_BORDER), lv.PART.MAIN)
            wheel.set_style_radius(5, lv.PART.MAIN)
            wheel.set_width(78)
            wheel.set_pos(x, 69)
            mode = lv.roller.MODE.NORMAL if i == 0 else lv.roller.MODE.INFINITE
            self._wheel_options(wheel, start, end, mode)
            if i < 2:
                wheel.add_event_cb(self._calendar_changed, lv.EVENT.VALUE_CHANGED, None)
            self.clock_fields.append(wheel)
        _button(self.editor, 20, 205, 160, 36, "CANCEL", self._close_clock)
        _button(self.editor, 263, 205, 160, 36, "SAVE", self._save_clock)
        self._close_clock()
        self._last = {}
        self._clock_notice = None

    @staticmethod
    def _wheel_options(wheel, start, end, mode):
        wheel.set_options("\n".join("%02d" % n for n in range(start, end)), mode)
        wheel.set_visible_row_count(3)

    def _open_clock(self):
        year, month, day, hour, minute = self.environment.local_time()[:5]
        if not 2024 <= year <= 2099:
            year, month, day, hour, minute = 2026, 1, 1, 0, 0
        wheels = self.clock_fields
        wheels[0].set_selected(year - 2024, False)
        wheels[1].set_selected(month - 1, False)
        self._set_day_range(day)
        wheels[3].set_selected(hour, False)
        wheels[4].set_selected(minute, False)
        self.editor.remove_flag(lv.obj.FLAG.HIDDEN)

    def _close_clock(self):
        self.editor.add_flag(lv.obj.FLAG.HIDDEN)

    def _calendar_changed(self, event):
        self._set_day_range(self.clock_fields[2].get_selected() + 1)

    def _set_day_range(self, day):
        year, month, wheel, _, _ = self.clock_fields
        limit = days_in_month(year.get_selected() + 2024, month.get_selected() + 1)
        if limit != self._month_days:
            self._month_days = limit
            self._wheel_options(wheel, 1, limit + 1, lv.roller.MODE.INFINITE)
        wheel.set_selected(min(day, limit) - 1, False)

    def _save_clock(self):
        self._calendar_changed(None)
        year, month, day, hour, minute = (wheel.get_selected() for wheel in self.clock_fields)
        fields = (year + 2024, month + 1, day + 1, hour, minute)
        saved = self.environment.set_local(fields)
        self._clock_notice = ("DS3231 SAVED" if saved else "ESP32 ONLY", self.environment.clock_status)
        self._close_clock()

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
            self._close_clock()
            self.root.add_flag(lv.obj.FLAG.HIDDEN)

    def _set(self, key, text, color=C.C_INK):
        if self._last.get(key) == (text, color):
            return
        self._last[key] = (text, color)
        lab = self.rows[key]
        lab.set_text(text)
        lab.set_style_text_color(T.HEX(color), 0)

    def update(self, state, tp_available, src_status, bno_status, heap):
        status = self.environment.clock_status
        if self._clock_notice is not None:
            notice, previous = self._clock_notice
            if status == previous:
                status = notice
            else:
                self._clock_notice = None
        if self._last.get("clock") != status:
            self._last["clock"] = status
            self.clock_status.set_text(status)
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
