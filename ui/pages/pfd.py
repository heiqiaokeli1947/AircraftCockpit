"""Primary flight display: attitude, airspeed, altitude and heading."""
import time

import lvgl as lv

import config as C
import ui.theme as T
from ui.widgets.adi import ADI
from ui.widgets.tape import Tape


def _line(parent, x, y, w, h, color=C.C_ACCENT):
    line = T.plain(parent, w, h, bg=color)
    line.set_pos(x, y)


def _caption(parent, x, y, text):
    label = T.label(parent, text, font=T.F_MONO_14, color=C.C_ACCENT)
    label.set_pos(x, y)


def _readout(parent, x, y, w, h, font, *, unit=None):
    box = T.plain(parent, w, h, bg=C.C_BG)
    box.set_pos(x, y)
    label = T.label(box, "", font=font)
    if unit is None:
        for edge in (0, h - 1):
            _line(box, 0, edge, 10, 1)
            _line(box, w - 10, edge, 10, 1)
        _line(box, 0, 0, 1, h)
        _line(box, w - 1, 0, 1, h)
        label.set_align(lv.ALIGN.CENTER)
    else:
        _line(box, 0, 0, 1, h)
        for step in range(5):
            _line(box, 1 + step, h // 2 - 5 + step, 1, 11 - 2 * step)
        label.set_pos(9, 3)
        _line(box, w - 40, 6, 1, h - 12)
        caption = T.label(box, unit, font=T.F_MONO_14, color=C.C_ACCENT)
        caption.set_pos(w - 37, 0)
    return label


class PfdPage:
    NAME = "PFD"

    def __init__(self, parent, environment, on_adi_frame=None):
        self.environment = environment
        self.root = lv.obj(parent)
        self.root.set_size(C.DISP_W, C.DISP_H)
        self.root.set_pos(0, 0)
        self.root.set_style_bg_opa(T.OPA_TRANSP, 0)
        self.root.set_style_border_width(0, 0)
        self.root.set_style_pad_all(0, 0)
        self.root.remove_flag(lv.obj.FLAG.SCROLLABLE)

        self.adi = ADI(self.root, on_frame=on_adi_frame)

        self.ias_tape = Tape(self.root, 9, 42, 103, 184, orient="vertical",
                             vmin=0, vmax=C.PFD_SPEED_MAX_KMH, step=10,
                             ppu=C.PFD_SPEED_PX_PER_KMH,
                             major_every=2, label_every=1, show_center=False,
                             center_label_gap=25)
        self.alt_tape = Tape(self.root, 369, 42, 103, 184, orient="vertical",
                             vmin=C.PFD_ALT_MIN_M, vmax=C.PFD_ALT_MAX_M, step=100,
                             ppu=C.PFD_ALT_PX_PER_M,
                             major_every=2, label_every=2, show_center=False,
                             center_label_gap=25)
        self.hdg_tape = Tape(self.root, 98, 242, 284, 29, orient="horizontal",
                             vmin=0, vmax=360, step=10, ppu=C.HDG_PX_PER_DEG,
                             wrap=True, major_every=2, label_every=2,
                             fmt="{:03d}", show_center=False, center_label_gap=47,
                             labels={0: "N", 90: "E", 180: "S", 270: "W"})

        _caption(self.root, 48, 243, "HDG")
        for x in (8, 368):
            _line(self.root, x, 42, 1, 184)
            _line(self.root, x, 42, 8, 1)
            _line(self.root, x, 225, 8, 1)

        self.ias_lab = _readout(self.root, 8, 117, 110, 34, T.F_MONO_24,
                                unit="GS\nKM/H")
        self.alt_lab = _readout(self.root, 368, 117, 112, 34, T.F_MONO_24,
                                unit="ALT\nM")
        self.gps_lab = _readout(self.root, 389, 240, 83, 24, T.F_MONO_14)
        _line(self.root, 98, 242, 284, 1, C.C_TAPE_TICK)
        self.hdg_lab = _readout(self.root, 207, 239, 66, 31, T.F_MONO_24)
        for step in range(4):
            _line(self.root, 235 + step, 234 + step, 10 - 2 * step, 1,
                  C.C_AIRCRAFT)

        _line(self.root, 8, 271, 464, 1, C.C_TAB_BORDER)
        for x in (160, 320):
            _line(self.root, x, 276, 1, 10, C.C_TAB_BORDER)
        for x, title in ((29, "TIME"), (188, "TEMP"), (349, "RH")):
            _caption(self.root, x, 273, title)
        self.clock_lab = T.label(self.root, "--:--", font=T.F_MONO_14)
        self.clock_lab.set_pos(79, 273)
        self.temperature = T.label(self.root, "-- °C", font=T.F_MONO_14)
        self.temperature.set_pos(243, 273)
        self.humidity = T.label(self.root, "-- %", font=T.F_MONO_14)
        self.humidity.set_pos(381, 273)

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
        local = self.environment.local_time()
        clock = "%02d:%02d" % (local[3], local[4]) if local[0] >= 2024 else "--:--"
        if self._set("clock", clock):
            self.clock_lab.set_text(clock)
        sample = self.environment.sample
        if self._set("environment", sample):
            self.temperature.set_text("-- °C" if sample is None else "%.1f °C" % sample[0])
            self.humidity.set_text("-- %" if sample is None else "%.0f %%" % sample[1])
        self.ias_tape.set_value(state.ground_kmh)
        self.alt_tape.set_value(state.elevation_m)
        self.hdg_tape.set_value(state.hdg)

        ias = "--" if state.ground_kmh is None else "%.0f" % state.ground_kmh
        if self._set("ias", ias):
            self.ias_lab.set_text(ias)
        alt = "--" if state.elevation_m is None else "%.0f" % state.elevation_m
        if self._set("alt", alt):
            self.alt_lab.set_text(alt)
        if self._set("gps", state.gps_status):
            self.gps_lab.set_text(state.gps_status)
        hdgtxt = "%03d°" % (int(state.hdg) % 360)
        if self._set("hdg", hdgtxt):
            self.hdg_lab.set_text(hdgtxt)
