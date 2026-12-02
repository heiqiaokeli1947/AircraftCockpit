"""可复用滚动带：垂直（空速/高度）与水平环绕（航向）。

刻度在构建期一次性生成，update() 只改容器坐标，零分配。
垂直：内容高度 = (vmax-vmin)*ppu；水平环绕：内容复制两份实现无缝 0..360 衔接。
"""
import lvgl as lv

import config as C
import ui.theme as T


class Tape:
    def __init__(self, parent, x, y, w, h, *, orient="vertical",
                 vmin=0, vmax=100, step=1, ppu=1.0,
                 major_every=2, label_every=2, fmt="{:.0f}", label_fn=None,
                 wrap=False, labels=None,
                 tick_color=None, label_color=None, bg=None,
                 show_center=True, center_label_gap=0):
        self.orient = orient
        self.vmin = vmin
        self.vmax = vmax
        self.ppu = ppu
        self.wrap = wrap
        self.fmt = fmt
        self.labels = labels or {}
        self._label_fn = label_fn if label_fn is not None else (lambda v: fmt.format(v))
        self._tc = tick_color if tick_color is not None else C.C_TAPE_TICK
        self._lc = label_color if label_color is not None else C.C_INK
        self._bg = bg if bg is not None else C.C_TAPE_BG

        # 视口（裁剪）
        self.vp = lv.obj(parent)
        self.vp.set_size(w, h)
        self.vp.set_pos(x, y)
        self.vp.set_style_radius(0, 0)
        self.vp.set_style_bg_color(T.HEX(self._bg), 0)
        self.vp.set_style_bg_opa(T.OPA_COVER, 0)
        self.vp.set_style_border_width(0, 0)
        self.vp.set_style_pad_all(0, 0)
        self.vp.remove_flag(lv.obj.FLAG.SCROLLABLE)

        # 内容容器（透明，裁剪由视口负责）
        self.content = lv.obj(self.vp)
        self.content.set_style_radius(0, 0)
        self.content.set_style_bg_opa(T.OPA_TRANSP, 0)
        self.content.set_style_border_width(0, 0)
        self.content.set_style_pad_all(0, 0)
        self.content.remove_flag(lv.obj.FLAG.SCROLLABLE)

        self._center_label_gap = center_label_gap
        self._tick_labels = []
        self._hidden_labels = set()
        self._value_available = True
        self._label_span = h if orient == "vertical" else w
        self._label_margin = 9 if orient == "vertical" else 14
        self._build(w, h, step, major_every, label_every)

        if show_center:
            self._build_center_marker(w, h)

    def _add_tick(self, x, y, w, h):
        t = T.plain(self.content, w, h, bg=self._tc)
        t.set_pos(x, y)
        return t

    def _add_label(self, x, y, text):
        # 纯数字/英文刻度用 montserrat 等宽字体：比中文字体渲染快，读数不跳宽
        lab = T.label(self.content, text, font=T.F_MONO_14, color=self._lc)
        lab.set_pos(x, y)
        return lab

    def _build(self, w, h, step, major_every, label_every):
        if self.orient == "vertical":
            # 高值在上：内容从 vmax 向下排布，set_value 只平移容器
            span = self.vmax - self.vmin
            ch = int(span * self.ppu) + 40
            self.content.set_size(w, ch)
            self._content_off = 20
            n = int(round(span / step))
            for i in range(n + 1):
                v = self.vmax - i * step
                y = self._content_off + int(i * step * self.ppu)
                major = (i % major_every == 0)
                length = 16 if major else 9
                self._add_tick(0, y, length, 1)
                if i % label_every == 0:
                    txt = self.labels.get(v, self._label_fn(v))
                    label = self._add_label(length + 4, y - 8, txt)
                    self._tick_labels.append((y, label))
            self._cx = 0
            self._cy = h // 2
        else:  # horizontal (wrap for heading)
            # 数字在上、刻度在下：22~30px 高的小带也能同时容纳两者
            rng = self.vmax - self.vmin
            copies = 2 if self.wrap else 1
            unit = int(rng * self.ppu)
            self.content.set_size(unit * copies + 40, h)
            self._content_off = 20
            n = int(round(rng / step))
            for copy in range(copies):
                base = self._content_off + copy * unit
                for i in range(n):
                    v = self.vmin + i * step
                    x = base + int(i * step * self.ppu)
                    major = (i % major_every == 0)
                    length = 12 if major else 7
                    self._add_tick(x, 0, 1, length)
                    if i % label_every == 0:
                        txt = self.labels.get(v, self._label_fn(v))
                        label = self._add_label(x - (12 if len(txt) >= 3 else 6), 12, txt)
                        self._tick_labels.append((x, label))
            self._cx = w // 2
            self._cy = 0

    def _build_center_marker(self, w, h):
        if self.orient == "vertical":
            # 右侧短指示线 + 中心横线
            m = T.plain(self.vp, 14, 2, bg=C.C_AIRCRAFT)
            m.set_pos(w - 14, h // 2 - 1)
            c = T.plain(self.vp, 4, 2, bg=C.C_AIRCRAFT)
            c.set_pos(0, h // 2 - 1)
        else:
            m = T.plain(self.vp, 2, 12, bg=C.C_AIRCRAFT)
            m.set_pos(w // 2 - 1, 0)

    def set_value(self, v):
        available = v is not None
        if available != self._value_available:
            self._value_available = available
            if available:
                self.content.remove_flag(lv.obj.FLAG.HIDDEN)
            else:
                self.content.add_flag(lv.obj.FLAG.HIDDEN)
        if v is None:
            return
        if self.orient == "vertical":
            v = min(self.vmax, max(self.vmin, v))
            y = self._cy - self._content_off - int((self.vmax - v) * self.ppu)
            self.content.set_pos(0, y)
            self._sync_labels(y)
        else:
            if self.wrap:
                span = self.vmax - self.vmin
                v = v % span
                if v * self.ppu < self._cx:
                    v += span
            x = int(self._cx - v * self.ppu - self._content_off)
            self.content.set_pos(x, 0)
            self._sync_labels(x)

    def _sync_labels(self, offset):
        if not self._center_label_gap:
            return
        center = self._label_span // 2
        lo, hi = self._label_margin, self._label_span - self._label_margin
        hidden = set()
        for i, (tick, _) in enumerate(self._tick_labels):
            pos = tick + offset
            if -self._label_margin <= pos <= self._label_span + self._label_margin and (
                    pos < lo or pos > hi or abs(pos - center) < self._center_label_gap):
                hidden.add(i)
        for i in hidden - self._hidden_labels:
            self._tick_labels[i][1].add_flag(lv.obj.FLAG.HIDDEN)
        for i in self._hidden_labels - hidden:
            self._tick_labels[i][1].remove_flag(lv.obj.FLAG.HIDDEN)
        self._hidden_labels = hidden
