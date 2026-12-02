"""姿态球 ADI：LVGL canvas + @micropython.viper 原生像素填充。

已实测的性能边界（COM35，40MHz SPI ≈ 4.77MB/s，见 CON-0023）：
- transform_rotation ≈ 80~106ms/帧，任何旋转方案都过慢；
- bytearray 切片赋值在 PSRAM 大堆下 3.4ms/次（与长度无关），Python 逐行画布不可行；
- 但本固件支持 @micropython.viper（ptr16 直写）：整幅 236x200 填充 ≈ 7ms。
因此：一个 canvas 对象每帧整幅重绘（天空/地面/白地平线/俯仰梯/滚转刻度/飞机符号），
只产生 1 次 94KB 的 flush ≈ 20ms，20Hz 下有余量，画面无阶梯、无旋转糊化。

几何约定（与真实 PFD 一致）：
- 抬头(+pitch) → 世界下移 → 地平线下移（hy 增大）；
- 右滚(+roll) → 地平线右端抬高（视觉逆时针），地面在右侧抬升；
- 滚转指针随飞机同向偏转（右滚指右）。
"""
import math

import lvgl as lv
import micropython

import config as C


def _c565(c):
    """0xRRGGBB -> canvas 像素值。canvas 用 RGB565_SWAPPED（与屏幕同字节序），
    这样 LVGL 渲染时是原样拷贝，避免逐像素换序（实测慢 5 倍）。"""
    v = (((c >> 19) & 0x1F) << 11) | (((c >> 10) & 0x3F) << 5) | \
        ((c >> 3) & 0x1F)
    return ((v >> 8) & 0xFF) | ((v & 0xFF) << 8)


# 使用配置中的天空和地面颜色，面板驱动负责显示反相设置。
_SKY = _c565(C.C_SKY)
_GND = _c565(C.C_GROUND)
_WHITE = 0xFFFF
_YEL = _c565(C.C_AIRCRAFT)
_FRAME = _c565(C.C_ACCENT)
_BG = _c565(C.C_BG)
_ARCH_CX = C.ADI_W // 2
_ARCH_ROWS = bytes(2 + (x - _ARCH_CX) ** 2 * 42 // (_ARCH_CX ** 2)
                   for x in range(C.ADI_W))
PX = int(C.ADI_PX_PER_DEG)  # 像素/度，整数（viper 只吃整数）

# 滚转刻度（相对窗口中心的极角，0=正上），预计算 sin/cos 与刻度长度
_SCALE_R = 93
_SCALE = []
for _a in (-60, -45, -30, -20, -10, 10, 20, 30, 45, 60):
    _r = _a * 0.0174532925
    _SCALE.append((math.sin(_r), math.cos(_r),
                   12 if abs(_a) >= 30 else 7))

# 3x5 点阵字模（按 2 倍放大 → 6x10 像素）。只含数字、正负号、点、空格。
_GLYPHS = {
    "0": (7, 5, 5, 5, 7), "1": (2, 6, 2, 2, 7), "2": (7, 1, 7, 4, 7),
    "3": (7, 1, 7, 1, 7), "4": (5, 5, 7, 1, 1), "5": (7, 4, 7, 1, 7),
    "6": (7, 4, 7, 5, 7), "7": (7, 1, 1, 1, 1), "8": (7, 5, 7, 5, 7),
    "9": (7, 5, 7, 1, 7), "+": (0, 2, 7, 2, 0), "-": (0, 0, 7, 0, 0),
    ".": (0, 0, 0, 0, 2), " ": (0, 0, 0, 0, 0),
}
_ORDER = "0123456789+-. "
_FONTB = bytes(_v for _ch in _ORDER for _v in _GLYPHS[_ch])
_IDX = {_ch: _i for _i, _ch in enumerate(_ORDER)}
TXT_SCALE = 2


@micropython.viper
def _text(b, w: int, h: int, x: int, y: int, idx, n: int, fontb,
          scale: int, c: int):
    """点阵文字：idx 为字模索引数组（调用方预编码），scale 为放大倍数。"""
    p = ptr16(b)
    f = ptr8(fontb)
    cx = x
    for k in range(n):
        g = int(idx[k]) * 5
        for r in range(5):
            bits = int(f[g + r])
            yy = y + r * scale
            if yy >= 0 and yy + scale <= h:
                for col in range(3):
                    if bits & (4 >> col):
                        xx = cx + col * scale
                        if xx >= 0 and xx + scale <= w:
                            for j in range(scale):
                                o = (yy + j) * w
                                for i in range(scale):
                                    p[o + xx + i] = c
        cx += 4 * scale


def _enc(txt):
    a = bytearray()
    for ch in txt:
        a.append(_IDX.get(ch, 13))
    return a


def _tw(n):
    return 4 * TXT_SCALE * n - TXT_SCALE



@micropython.viper
def _fill_level(b, w: int, h: int, yl: int, sky: int, gnd: int, white: int):
    p = ptr16(b)
    for y in range(h):
        o = y * w
        if y < yl:
            for i in range(w):
                p[o + i] = sky
        elif y <= yl + 1:
            for i in range(w):
                p[o + i] = white
        else:
            for i in range(w):
                p[o + i] = gnd


@micropython.viper
def _fill_roll(b, w: int, h: int, cx: int, hy: int, dxdy: int,
               sky: int, gnd: int, white: int):
    """按行求地平线交点：xh(y) = cx + (y - hy) * dxdy（Q8）。

    关键：天空在哪一侧由 dxdy 的符号决定——
      dxdy < 0（正滚转）→ 天空在左；
      dxdy > 0（负滚转）→ 天空在右。
    两个分支都必须实现；只写一侧会让天地随滚转方向互换（历史 bug：
    俯仰变化时画面在"天/地"与"地/天"之间来回跳）。
    """
    p = ptr16(b)
    base = (cx << 8) - hy * dxdy
    if dxdy > 0:
        # 天空在右：左地面、右天空
        for y in range(h):
            n = (base + y * dxdy) >> 8
            o = y * w
            if n <= 0:
                for i in range(w):
                    p[o + i] = sky
            elif n >= w:
                for i in range(w):
                    p[o + i] = gnd
            else:
                for i in range(n):
                    p[o + i] = gnd
                for i in range(n, w):
                    p[o + i] = sky
    else:
        # 天空在左：左天空、右地面
        for y in range(h):
            n = (base + y * dxdy) >> 8
            o = y * w
            if n <= 0:
                for i in range(w):
                    p[o + i] = gnd
            elif n >= w:
                for i in range(w):
                    p[o + i] = sky
            else:
                for i in range(n):
                    p[o + i] = sky
                for i in range(n, w):
                    p[o + i] = gnd
    # 浅滚转时相邻两行的交点可相隔多个像素。按斜率扩展每行的白线。
    slope = dxdy if dxdy > 0 else -dxdy
    half = 1 + (slope >> 9)
    for y in range(h):
        n = (base + y * dxdy) >> 8
        lo = n - half
        hi = n + half
        if lo < 0:
            lo = 0
        if hi > w:
            hi = w
        for x in range(lo, hi):
            p[y * w + x] = white


@micropython.viper
def _arch(b, w: int, rows, bg: int, edge: int):
    p = ptr16(b)
    profile = ptr8(rows)
    for x in range(w):
        y = profile[x]
        for row in range(y):
            p[row * w + x] = bg
        p[y * w + x] = edge


@micropython.viper
def _line(b, w: int, h: int, x0: int, y0: int, x1: int, y1: int,
          c: int, th: int):
    """Bresenham 直线，线宽 th（左上方对齐的 th x th 方块）。"""
    p = ptr16(b)
    dx = x1 - x0
    if dx < 0:
        dx = -dx
    dy = y1 - y0
    if dy < 0:
        dy = -dy
    sx = 1
    if x1 < x0:
        sx = -1
    sy = 1
    if y1 < y0:
        sy = -1
    err = dx - dy
    x = x0
    y = y0
    while True:
        for j in range(th):
            yy = y + j
            if yy >= 0 and yy < h:
                o = yy * w
                for i in range(th):
                    xx = x + i
                    if xx >= 0 and xx < w:
                        p[o + xx] = c
        if x == x1 and y == y1:
            break
        e2 = err << 1
        if e2 > -dy:
            err -= dy
            x += sx
        if e2 < dx:
            err += dx
            y += sy


@micropython.viper
def _rect(b, w: int, h: int, x: int, y: int, rw: int, rh: int, c: int):
    p = ptr16(b)
    for j in range(rh):
        yy = y + j
        if yy >= 0 and yy < h:
            o = yy * w
            for i in range(rw):
                xx = x + i
                if xx >= 0 and xx < w:
                    p[o + xx] = c


class ADI:
    def __init__(self, parent, on_frame=None):
        self.w, self.h = C.ADI_W, C.ADI_H
        self.cx, self.cy = self.w // 2, self.h // 2
        self.cbuf = bytearray(self.w * self.h * 2)
        self.on_frame = on_frame
        self.cv = lv.canvas(parent)
        self.cv.set_buffer(self.cbuf, self.w, self.h,
                           lv.COLOR_FORMAT.RGB565_SWAPPED)
        self.cv.set_pos(C.ADI_X, C.ADI_Y)
        self._last = None
        # 有直推回调时由主机直接写屏（省掉 LVGL 逐像素拷贝 ≈15ms/帧）；
        # canvas 仍保留，供页面切换/截图时 LVGL 完整重绘使用。
        self.update(0.0, 0.0)

    # ---------- 每帧（整幅重绘） ----------
    def update(self, pitch, roll):
        w, h, cx, cy = self.w, self.h, self.cx, self.cy
        hy = cy + int(pitch * PX * C.ADI_PITCH_SIGN)
        rad = roll * 0.0174532925 * C.ADI_ROLL_SIGN
        sq = int(math.sin(rad) * 256.0)
        cq = int(math.cos(rad) * 256.0)
        pt = int(pitch * 10.0)          # 0.1° 精度也进缓存键，保证读数会刷新
        key = (hy, sq, cq, pt)
        if key == self._last:
            return
        self._last = key

        buf = self.cbuf
        if abs(roll) < 0.7:
            _fill_level(buf, w, h, hy, _SKY, _GND, _WHITE)
        else:
            dxdy = int(-1.0 / math.tan(rad) * 256.0)
            if dxdy > 76800:
                dxdy = 76800
            elif dxdy < -76800:
                dxdy = -76800
            _fill_roll(buf, w, h, cx, hy, dxdy, _SKY, _GND, _WHITE)

        self._ladder(buf, w, h, cx, cy, hy, sq, cq, pitch)
        self._roll_scale(buf, w, h, cx, cy, sq, cq)
        self._aircraft(buf, w, h, cx, cy)
        _arch(buf, w, _ARCH_ROWS, _BG, _FRAME)
        if self.on_frame is not None:
            self.on_frame(buf, w, h)
        else:
            self.cv.invalidate()

    def _ladder(self, buf, w, h, cx, cy, hy, sq, cq, pitch):
        """俯仰梯：±75°、每 5° 一条（10° 长线带刻度数字，5° 短线），线宽 1px。
        随滚转转出；视口外的整条刻度直接跳过，避免 ±75° 时白画 20 多条。
        飞机右侧显示当前俯仰值（0.1°）。"""
        sc = TXT_SCALE
        for k in range(-15, 16):
            if k == 0:
                continue
            dy = -(k * 5) * PX
            if (k & 1) == 0:
                outer = 58
            else:
                outer = 36
            x0 = cx + ((-outer * cq + dy * sq) >> 8)
            y0 = hy + ((outer * sq + dy * cq) >> 8)
            x1 = cx + ((outer * cq + dy * sq) >> 8)
            y1 = hy + ((-outer * sq + dy * cq) >> 8)
            # 整条线段都在画布外就跳过（±75° 时大量刻度在视口外）
            if (y0 < -8 and y1 < -8) or (y0 > h + 8 and y1 > h + 8):
                continue
            _line(buf, w, h, x0, y0, x1, y1, _WHITE, 1)
            if (k & 1) == 0:
                txt = str(abs(k * 5))
                e = _enc(txt)
                n = len(e)
                tw = _tw(n)
                for x, y in ((x0 - 4 - tw, y0 - 6), (x1 + 4, y1 - 6)):
                    right = x + tw - 1
                    if (0 <= x <= right < w and y + 5 * sc <= h and
                            y > max(_ARCH_ROWS[x], _ARCH_ROWS[right])):
                        _text(buf, w, h, x, y, e, n, _FONTB, sc, _WHITE)
        # 当前俯仰值：贴在飞机符号右侧（固定屏幕位置，不随滚转旋转）
        txt = "%+.1f" % pitch
        e = _enc(txt)
        _text(buf, w, h, cx + 70, cy - 6, e, len(e), _FONTB, sc, _WHITE)

    def _roll_scale(self, buf, w, h, cx, cy, sq, cq):
        """固定滚转刻度 + 随飞机偏转的黄色指针。"""
        r = _SCALE_R
        for s, c, ln in _SCALE:
            x0 = cx + int(r * s)
            y0 = cy - int(r * c)
            x1 = cx + int((r - ln) * s)
            y1 = cy - int((r - ln) * c)
            _line(buf, w, h, x0, y0, x1, y1, _WHITE, 2)
        ix = cx + ((sq * (r + 3)) >> 8)
        iy = cy - ((cq * (r + 3)) >> 8)
        ox = cx + ((sq * (r + 17)) >> 8)
        oy = cy - ((cq * (r + 17)) >> 8)
        _line(buf, w, h, ix, iy, ox, oy, _YEL, 3)

    def _aircraft(self, buf, w, h, cx, cy):
        """固定黄色飞机符号：两翼 + 上翘翼尖 + 中心点。"""
        _rect(buf, w, h, cx - 45, cy - 2, 27, 3, _YEL)
        _rect(buf, w, h, cx + 18, cy - 2, 27, 3, _YEL)
        _line(buf, w, h, cx - 18, cy - 1, cx - 10, cy + 6, _YEL, 3)
        _line(buf, w, h, cx + 10, cy + 6, cx + 18, cy - 1, _YEL, 3)
        _rect(buf, w, h, cx - 1, cy - 9, 3, 10, _YEL)
