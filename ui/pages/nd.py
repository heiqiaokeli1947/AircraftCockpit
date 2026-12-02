"""ND 导航页：罗盘玫瑰 + 航向/航迹/地速读数。

性能与美观：初版把 36 个文本放进旋转容器整树旋转 —— 既慢（4fps 帮凶）又让
数字跟着倾斜。罗盘玫瑰的数字本应始终正立，故改为「位置法」：每帧只按
(角度-航向) 重算各刻度文本的圆周六位置 set_pos，文本自身不旋转；
LVGL 只需重绘小文本区域，无大面积变换。整型航向不变时整环不更新。
正上方固定黄色标线（lubber line）。
"""
import math

import lvgl as lv

import config as C
import ui.theme as T


class NdPage:
    NAME = "ND"
    CX = C.DISP_W // 2
    CY = 156
    R = 96

    def __init__(self, parent):
        self.root = lv.obj(parent)
        self.root.set_size(C.DISP_W, C.DISP_H)
        self.root.set_pos(0, 0)
        self.root.set_style_bg_opa(T.OPA_TRANSP, 0)
        self.root.set_style_border_width(0, 0)
        self.root.set_style_pad_all(0, 0)
        self.root.remove_flag(lv.obj.FLAG.SCROLLABLE)

        # 外圈（静止）
        ring = lv.obj(self.root)
        ring.set_size(2 * self.R + 24, 2 * self.R + 24)
        ring.set_pos(self.CX - self.R - 12, self.CY - self.R - 12)
        ring.set_style_radius(self.R + 12, 0)
        ring.set_style_bg_opa(T.OPA_TRANSP, 0)
        ring.set_style_border_width(1, 0)
        ring.set_style_border_color(T.HEX(C.C_BORDER), 0)
        ring.set_style_pad_all(0, 0)
        ring.remove_flag(lv.obj.FLAG.SCROLLABLE)

        # 刻度文本（位置法，正立）：(obj, base_deg, off_x, off_y, radius)
        # 每 30° 一个标签：10° 密度在 96px 半径上会互相压字，且 36 个对象每帧
        # set_pos 会产生几十次小 flush。罗盘玫瑰惯例也是 3/6/9...33。
        self._items = []
        cardinals = {0: "N", 90: "E", 180: "S", 270: "W"}
        lr = self.R - 18
        for deg in range(0, 360, 30):
            if deg in cardinals:
                lab = T.label(self.root, cardinals[deg], font=T.F_SONG_20,
                              color=C.C_AIRCRAFT)
                self._items.append((lab, deg, -8, -10, lr))
            else:
                lab = T.label(self.root, str(deg // 10), font=T.F_MONO_16,
                              color=C.C_DIM)
                self._items.append((lab, deg, -8, -8, lr))
        # 30° 整数位的圆点刻度（贴在环上）
        for deg in range(0, 360, 30):
            dot = T.plain(self.root, 4, 4, bg=C.C_MUTE)
            self._items.append((dot, deg, -2, -2, self.R + 3))

        # 上方 lubber line（静止）
        lub = T.plain(self.root, 4, 16, bg=C.C_AIRCRAFT)
        lub.set_pos(self.CX - 2, self.CY - self.R - 20)

        # 中心读数
        self.hdg_lab = T.label(self.root, "000", font=T.F_MONO_24, color=C.C_INK)
        self.hdg_lab.set_pos(self.CX - 26, self.CY - 24)
        self.hdg_tag = T.label(self.root, "HDG", font=T.F_MONO_14, color=C.C_DIM)
        self.hdg_tag.set_pos(self.CX - 13, self.CY + 6)
        self.trk_lab = T.label(self.root, "TRK ---", font=T.F_MONO_16,
                               color=C.C_INFO)
        self.trk_lab.set_pos(self.CX - 170, 38)
        self.gs_lab = T.label(self.root, "GS -- km/h", font=T.F_MONO_16,
                              color=C.C_INFO)
        self.gs_lab.set_pos(self.CX + 90, 38)
        self.wp_lab = T.label(self.root, "SIMULATION", font=T.F_MONO_14,
                              color=C.C_MUTE)
        self.wp_lab.set_pos(self.CX - 45, self.CY + self.R + 18)

        self._last = {}
        self._last_hdg = -1

    def set_visible(self, vis):
        if vis:
            self.root.remove_flag(lv.obj.FLAG.HIDDEN)
        else:
            self.root.add_flag(lv.obj.FLAG.HIDDEN)

    def update(self, state):
        hdg = int(state.hdg) % 360
        if hdg != self._last_hdg:
            self._last_hdg = hdg
            for obj, base, ox, oy, r in self._items:
                ang = math.radians(base - hdg)
                x = self.CX + int(r * math.sin(ang))
                y = self.CY - int(r * math.cos(ang))
                obj.set_pos(x + ox, y + oy)
        t = "%03d" % hdg
        if self._last.get("hdg") != t:
            self._last["hdg"] = t
            self.hdg_lab.set_text(t)
        trk = "TRK %03d" % (int(state.yaw) % 360)
        if self._last.get("trk") != trk:
            self._last["trk"] = trk
            self.trk_lab.set_text(trk)
        gs = "GS -- km/h" if state.ground_kmh is None else "GS %.0f km/h" % state.ground_kmh
        if self._last.get("gs") != gs:
            self._last["gs"] = gs
            self.gs_lab.set_text(gs)
