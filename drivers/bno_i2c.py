"""BNO085 I2C 驱动（SHTP over I2C），GY-BNO08x 实机验证（COM35，2026-12）。

协议要点（全部实机验证，改动前请先看清）：
1. 读：必须先 writeto(addr, b"\x00") 并以 STOP 结束，再单独 readfrom；
   用 repeated START（readfrom_mem）会被从机 NACK。
2. 包头 4 字节 = [len_lo, len_hi, ch, seq]，len_hi 的 bit7 是续传标志，须屏蔽。
3. 读完头后按 len 再读一整包（含 4 字节头），包体 = data[4:]。
4. 命令（Set Feature 0xFD）发 control 通道 2，序号按通道各自从 0 递增。
5. 报告在通道 3，是批量包：5 字节 0xFB 时间戳 + 每条 26 字节记录（0x08 + 0x05）。
6. 0x05 报告：4 字节头 + 8 字节四元数(Q14)，四元数从报告起始 +4 开始。
"""
import time

# SHTP 通道：0=SHTP控制 1=executable 2=control(命令) 3=reports(报告)
CH_CTRL = 2
CH_REPORT = 3

Q14 = 1.0 / 16384.0


def _s16(buf, i):
    v = buf[i] | (buf[i + 1] << 8)
    return v - 65536 if v >= 32768 else v


class BnoI2c:
    def __init__(self, i2c, addr):
        self.i2c = i2c
        self.addr = addr
        self.seq = {}
        self.errs = 0
        self.err_streak = 0
        self.dead = False
        self.frames = 0
        self._last_poll = 0

    # ---------------- 底层收发 ----------------
    def _rd(self, n):
        """写 0x00 + STOP，再单独读；本模块不支持 repeated START。"""
        for _ in range(2):
            try:
                self.i2c.writeto(self.addr, b"\x00")
                time.sleep_us(100)
                d = self.i2c.readfrom(self.addr, n)
                self.err_streak = 0
                return d
            except OSError:
                time.sleep_ms(2)
        self.errs += 1
        self.err_streak += 1
        raise OSError(19)

    def read(self):
        """返回 (通道, 包体)；失败返回 (-1, b'')。"""
        try:
            hdr = self._rd(4)
        except OSError:
            return -1, b""
        n = hdr[0] | ((hdr[1] & 0x7F) << 8)
        if n <= 4 or n > 1024:
            return hdr[2], b""
        try:
            d = self._rd(n)
        except OSError:
            return -1, b""
        return hdr[2], d[4:]

    def write(self, ch, body):
        n = len(body) + 4
        s = self.seq.get(ch, 0)
        hdr = bytes((n & 0xFF, (n >> 8) & 0xFF, ch, s))
        self.seq[ch] = (s + 1) & 0xFF
        try:
            self.i2c.writeto(self.addr, hdr + body)
            return True
        except OSError:
            self.errs += 1
            return False

    # ---------------- 初始化 ----------------
    def wait_adv(self, ms=2000):
        t0 = time.ticks_ms()
        while time.ticks_diff(time.ticks_ms(), t0) < ms:
            ch, body = self.read()
            if ch == 0 and len(body) > 100:
                return body
            time.sleep_us(500)
        return None

    def present(self):
        """单次读包头探测设备是否在线。失败立即返回，不等待广告（热插拔用）。"""
        try:
            self._rd(4)
            return True
        except OSError:
            return False

    def init(self, feat=0x05, interval_us=50000):
        """初始化顺序与实测可用的探针一致：广告 -> 软复位 -> 广告 -> 使能。
        只开 0x05（20Hz）：批量包小、总线负载低，长时间运行更稳。
        先做一次在线探测：模块没插时立即失败，避免每次重连卡 3 秒广告等待。"""
        if not self.present():
            return False
        self.wait_adv(800)
        self.write(1, b"\x01")          # SHTP 软复位，触发重新广告
        time.sleep_ms(300)
        if self.wait_adv(2500) is None:
            return False
        self.write(0, b"\xf9")          # 产品 ID 请求（实测先发它更稳）
        time.sleep_ms(50)
        self._set_feature(feat, interval_us)
        return True

    def begin_init(self, now):
        if not self.present():
            return False
        self._phase = 0
        self._deadline = time.ticks_add(now, 800)
        return True

    def advance_init(self, now):
        """Return None while waiting, or the terminal success/failure result."""
        due = time.ticks_diff(now, self._deadline) >= 0
        if self._phase == 1:
            if due:
                self._phase = 2
                self._deadline = time.ticks_add(now, 2500)
            return None
        if self._phase == 3:
            return self._set_feature(0x05, 50000) if due else None
        ch, body = self.read()
        advertised = ch == 0 and len(body) > 100
        if self._phase == 0 and (advertised or due):
            if not self.write(1, b"\x01"):
                return False
            self._phase = 1
            self._deadline = time.ticks_add(now, 300)
        elif self._phase == 2 and advertised:
            if not self.write(0, b"\xf9"):
                return False
            self._phase = 3
            self._deadline = time.ticks_add(now, 50)
        elif self._phase == 2 and due:
            return False
        return None

    def _set_feature(self, feat, interval_us):
        body = bytes((0xFD, feat, 0x00, 0x00,
                      interval_us & 0xFF, (interval_us >> 8) & 0xFF,
                      (interval_us >> 16) & 0xFF, (interval_us >> 24) & 0xFF,
                      0, 0, 0, 0))
        return self.write(CH_CTRL, body)

    # ---------------- 取数 ----------------
    def poll(self):
        """读少量包，返回四元数 (i, j, k, w)；无新数据返回 None。

        限流 + 限时：本函数在 UI 循环里调用。历史故障是每秒上百次 I2C 事务
        把模块总线拖死、整机卡住，因此这里限制 25ms 一次、每次最多 3 包、
        总耗时 10ms；连续失败 10 次即判死，停止访问，避免拖死 UI。
        """
        if self.dead:
            return None
        now = time.ticks_ms()
        if time.ticks_diff(now, self._last_poll) < 25:
            return None
        self._last_poll = now
        for _ in range(3):
            ch, body = self.read()
            if ch < 0:
                if self.err_streak >= 10:
                    self.dead = True
                return None
            if body and ch == CH_REPORT:
                q = self._scan(body)
                if q:
                    self.frames += 1
                    return q
            if time.ticks_diff(time.ticks_ms(), now) > 10:
                break
        return None

    @staticmethod
    def _scan(body):
        n = len(body)
        i = 0
        while i + 12 <= n:
            if body[i] == 0x05:      # 旋转矢量报告
                qi = _s16(body, i + 4) * Q14
                qj = _s16(body, i + 6) * Q14
                qk = _s16(body, i + 8) * Q14
                qw = _s16(body, i + 10) * Q14
                n2 = qi * qi + qj * qj + qk * qk + qw * qw
                if 0.64 < n2 < 1.44:     # 四元数模长≈1 才算真报告
                    return (qi, qj, qk, qw)
            i += 1
        return None
