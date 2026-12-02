"""顶部状态栏：数据源徽章 / 源状态 / ATT / 页名 / 触摸 / 帧率。

固定槽位 + 文本截断，杜绝长文本覆盖相邻标签（初版 "SIM ok (sim maneuver)"
从 x=6 一直画到 ATT 标签上）。所有 set_text/set_style 带值缓存（PAT-0018）。
"""
import lvgl as lv

import config as C
import ui.theme as T


class StatusBar:
    H = 26

    def __init__(self, parent):
        self.bar = lv.obj(parent)
        self.bar.set_size(C.DISP_W, self.H)
        self.bar.set_pos(0, 0)
        self.bar.set_style_radius(0, 0)
        self.bar.set_style_bg_color(T.HEX(C.C_BG), 0)
        self.bar.set_style_bg_opa(T.OPA_COVER, 0)
        self.bar.set_style_border_side(lv.BORDER_SIDE.BOTTOM, 0)
        self.bar.set_style_border_width(1, 0)
        self.bar.set_style_border_color(T.HEX(C.C_TAB_BORDER), 0)
        self.bar.set_style_pad_all(0, 0)
        self.bar.remove_flag(lv.obj.FLAG.SCROLLABLE)

        # 数据源徽章（色块 + SIM/BNO）
        self.badge = lv.obj(self.bar)
        self.badge.set_size(42, 18)
        self.badge.set_pos(6, 4)
        self.badge.set_style_radius(4, 0)
        self.badge.set_style_bg_color(T.HEX(C.C_INFO), 0)
        self.badge.set_style_bg_opa(T.OPA_COVER, 0)
        self.badge.set_style_border_width(0, 0)
        self.badge.set_style_pad_all(0, 0)
        self.badge.remove_flag(lv.obj.FLAG.SCROLLABLE)
        self.l_src = T.label(self.badge, "SIM", font=T.F_MONO_16, color=C.C_INK)
        self.l_src.set_align(lv.ALIGN.CENTER)

        # 源状态短文本（去掉括号备注，如 "ok (sim maneuver)" -> "ok"）
        self.l_st = T.label(self.bar, "", font=T.F_MONO_14, color=C.C_DIM)
        self.l_st.set_pos(54, 6)
        self.l_att = T.label(self.bar, "ATT", font=T.F_MONO_16, color=C.C_DIM)
        self.l_att.set_pos(140, 4)
        self.l_page = T.label(self.bar, "PFD", font=T.F_MONO_16, color=C.C_INK)
        self.l_page.set_pos(C.DISP_W // 2 - 17, 4)
        self.l_tp = T.label(self.bar, "TP", font=T.F_MONO_16, color=C.C_DIM)
        self.l_tp.set_pos(C.DISP_W - 140, 4)
        self.l_fps = T.label(self.bar, "0fps", font=T.F_MONO_16, color=C.C_DIM)
        self.l_fps.set_pos(C.DISP_W - 64, 4)

        self._last = {}

    def _text(self, key, lab, text, color=None):
        """文本与颜色分别缓存：颜色变了即使文本相同也要刷新
        （启动时先按 valid=False 画红字，之后 valid 变 True 若不刷色会一直红）。"""
        prev = self._last.get(key)
        if prev == (text, color):
            return
        self._last[key] = (text, color)
        if prev is None or prev[0] != text:
            lab.set_text(text)
        if color is not None and (prev is None or prev[1] != color):
            lab.set_style_text_color(T.HEX(color), 0)

    def update(self, state, page_name, tp_available, src_status):
        self._text("page", self.l_page, page_name)
        self._text("src", self.l_src, state.source,
                   C.C_ACCENT if state.valid else C.C_INK)
        short = src_status.split("(")[0].strip()
        self._text("st", self.l_st, short,
                   C.C_ACCENT if state.valid else C.C_DANGER)
        bc = C.C_OK if state.valid else C.C_DANGER
        if self._last.get("bc") != bc:
            self._last["bc"] = bc
            self.badge.set_style_bg_color(T.HEX(C.C_TAB_BG if state.valid else bc), 0)
        self._text("att", self.l_att, "ATT OK" if state.valid else "ATT FAIL",
                   C.C_ACCENT if state.valid else C.C_DANGER)
        self._text("tp", self.l_tp, "TP OK" if tp_available else "TP FAIL",
                   C.C_ACCENT if tp_available else C.C_DANGER)
        self._text("fps", self.l_fps, "%dfps" % int(state.fps),
                   C.C_DIM if state.fps >= 15 else C.C_WARN)
