"""GY-BNO08x I2C 自检（不依赖 LVGL，不影响 UI）。

接线：VCC->3V3, GND->GND, SDA->GPIO13, SCL->GPIO14（独立总线，不占触摸）
用法：mpremote connect COM35 run _bno_check.py

说明：不先做 scan（scan 的裸地址写会让 BNO 的 SHTP 引擎进入异常状态），
而是直接按 0x4B/0x4A 读 4 字节头；优先硬件 I2C0（支持时钟拉伸），
失败再退 SoftI2C。跑完请硬复位再跑 main.py（PIT-0041）。
"""
import math
import time

from machine import I2C, Pin, SoftI2C

import config as C

Q14 = 1.0 / 16384.0
DEG = 57.29578
ADDRS = (0x4B, 0x4A)
DUMP = False  # True=只做一次干净转储（排查帧结构时用）


def _s16(buf, i):
    v = buf[i] | (buf[i + 1] << 8)
    return v - 65536 if v >= 32768 else v


class Shtp:
    def __init__(self, i2c, addr):
        self.i2c = i2c
        self.addr = addr
        self.seq = {}
        self.errs = 0
        self.nread = 0
        self.nwrite = 0

    def _rd(self, n):
        """SHTP-I2C 关键点：先写 0x00 并以 STOP 结束，再单独读。
        本模块不接受 repeated START（readfrom_mem 会 NACK）。"""
        for _ in range(3):
            try:
                self.i2c.writeto(self.addr, b"\x00")
                time.sleep_us(100)
                return self.i2c.readfrom(self.addr, n)
            except OSError:
                time.sleep_ms(3)
        self.errs += 1
        raise OSError(19)

    def read(self):
        hdr = None
        try:
            hdr = self._rd(4)
        except OSError:
            return -1, b""
        n = hdr[0] | ((hdr[1] & 0x7F) << 8)   # bit15=续传标志，须屏蔽
        if n <= 4 or n > 1024:
            return -1, b""
        try:
            d = self._rd(n)                    # 整包：4 字节头 + 包体
        except OSError:
            return -1, b""
        if self.nread < 4:
            self.nread += 1
            print("[dbg] ch=%d len=%d got=%d first=%s" %
                  (hdr[2], n, len(d), [hex(x) for x in d[:10]]))
        return hdr[2], d[4:]

    def write(self, ch, body):
        n = len(body) + 4
        s = self.seq.get(ch, 0)
        hdr = bytes((n & 0xFF, (n >> 8) & 0xFF, ch, s))
        self.seq[ch] = (s + 1) & 0xFF
        try:
            self.i2c.writeto(self.addr, hdr + body)
            if self.nwrite < 6:
                self.nwrite += 1
                print("[wr] ch=%d seq=%d %s" %
                      (ch, s, " ".join("%02x" % b for b in hdr + body)))
            return True
        except OSError:
            self.errs += 1
            return False

    def wait_adv(self, ms=2000):
        t0 = time.ticks_ms()
        while time.ticks_diff(time.ticks_ms(), t0) < ms:
            ch, body = self.read()
            if ch == 0 and len(body) > 100:
                return body
            time.sleep_us(800)
        return None

    def enable(self, feat, interval_us):
        """Set Feature 必须发到 control 通道(2)，不是 executable(1)。"""
        body = bytes((0xFD, feat, 0x00, 0x00,
                      interval_us & 0xFF, (interval_us >> 8) & 0xFF,
                      (interval_us >> 16) & 0xFF, (interval_us >> 24) & 0xFF,
                      0, 0, 0, 0))
        return self.write(2, body)


def _open(kind, freq, sda_pin=None, scl_pin=None):
    sda_pin = C.PIN_BNO_SDA if sda_pin is None else sda_pin
    scl_pin = C.PIN_BNO_SCL if scl_pin is None else scl_pin
    sda = Pin(sda_pin)
    scl = Pin(scl_pin)
    if kind == "hw":
        return I2C(0, sda=sda, scl=scl, freq=freq)
    return SoftI2C(sda=sda, scl=scl, freq=freq)


def _probe_read(bus, addr):
    """用"写0x00 + STOP + 读"的可用时序探测 SHTP 头。"""
    for _ in range(3):
        try:
            bus.writeto(addr, b"\x00")
            time.sleep_us(100)
            return bus.readfrom(addr, 4)
        except OSError:
            time.sleep_ms(3)
    return None


def _discover():
    """两种接线方向 x 三种总线配置，找到能读 SHTP 头的组合。"""
    for rev in (False, True):
        sda_pin = C.PIN_BNO_SCL if rev else C.PIN_BNO_SDA
        scl_pin = C.PIN_BNO_SDA if rev else C.PIN_BNO_SCL
        for kind, freq in (("soft", 10_000), ("soft", 100_000),
                           ("hw", 100_000)):
            tag = "%s%d%s" % (kind, freq // 1000, "R" if rev else "")
            try:
                bus = _open(kind, freq, sda_pin, scl_pin)
            except Exception as exc:
                print("[dis] %-9s open err %r" % (tag, exc))
                continue
            for addr in ADDRS:
                hdr = _probe_read(bus, addr)
                if hdr is None:
                    print("[dis] %-9s %s 无应答" % (tag, hex(addr)))
                    continue
                n = hdr[0] | (hdr[1] << 8)
                print("[dis] %-9s %s hdr=%s len=%d" %
                      (tag, hex(addr), [hex(b) for b in hdr], n))
                if 0 < n <= 1024:
                    return bus, addr, hdr
            try:
                bus.deinit()
            except Exception:
                pass
    return None, None, None


def _deep_diag():
    """scan 能 ACK 但读全 NACK 时用：两种接线方向各测一次写后停再读。"""
    for rev in (False, True):
        sda_pin = C.PIN_BNO_SCL if rev else C.PIN_BNO_SDA
        scl_pin = C.PIN_BNO_SDA if rev else C.PIN_BNO_SCL
        bus = SoftI2C(sda=Pin(sda_pin), scl=Pin(scl_pin), freq=10_000)
        print("[deep] %s sda=%d scl=%d" %
              ("R" if rev else "N", sda_pin, scl_pin))
        for addr in ADDRS:
            try:
                bus.writeto(addr, b"\x00")
                time.sleep_ms(2)
                r = bus.readfrom(addr, 4)
                print("[deep] %s 写后停再读=%s" %
                      (hex(addr), [hex(b) for b in r]))
            except Exception as exc:
                print("[deep] %s 读失败 %r" % (hex(addr), exc))
            try:
                bus.writeto(addr, b"\x05\x00\x01\x00\x01")  # 盲发 SHTP 软复位
                time.sleep_ms(600)
                r = bus.readfrom_mem(addr, 0, 4)
                print("[deep] %s 复位后读=%s" % (hex(addr), [hex(b) for b in r]))
            except Exception as exc:
                print("[deep] %s 复位后失败 %r" % (hex(addr), exc))
    sda = Pin(C.PIN_BNO_SDA, Pin.IN, Pin.PULL_UP)
    scl = Pin(C.PIN_BNO_SCL, Pin.IN, Pin.PULL_UP)
    time.sleep_ms(2)
    print("[deep] 结束电平 sda=%d scl=%d（0=被拉死）" %
          (sda.value(), scl.value()))


def _hexdump(tag, d):
    print("[dump] %s n=%d: %s" % (tag, len(d), " ".join("%02x" % b for b in d[:64])))
    txt = "".join(chr(b) if 32 <= b < 127 else "." for b in d)
    print("[dump] %s ascii: %s" % (tag, txt[:120]))


def _dump_mode():
    """干净起点转储：软复位 -> 读 4 字节头 -> 再读整包，看读指针是否连续。"""
    bus = SoftI2C(sda=Pin(C.PIN_BNO_SDA), scl=Pin(C.PIN_BNO_SCL), freq=10_000)
    s = bus.scan()
    print("[dump] scan=%s" % [hex(a) for a in s])
    addr = 0x4B if 0x4B in s else (0x4A if 0x4A in s else None)
    if addr is None:
        print("[dump] 无设备，先查线")
        return
    try:
        bus.writeto(addr, b"\x05\x00\x01\x00\x01")   # SHTP 软复位
        print("[dump] reset sent")
    except Exception as exc:
        print("[dump] reset err %r" % (exc,))
    time.sleep_ms(900)
    for n in (4, 276, 64):
        try:
            bus.writeto(addr, b"\x00")
            time.sleep_us(100)
            _hexdump("read%d" % n, bus.readfrom(addr, n))
        except Exception as exc:
            print("[dump] n=%d err %r" % (n, exc))
        time.sleep_ms(30)


def main():
    if DUMP:
        _dump_mode()
        return
    print("[pins] sda=%d scl=%d" % (C.PIN_BNO_SDA, C.PIN_BNO_SCL))
    bus, addr, hdr = _discover()
    if bus is None:
        print("[ERR] 三种总线配置都读不到 SHTP 头，进入深度诊断")
        _deep_diag()
        return

    print("[ok] addr=%s boot_len=%d" % (hex(addr), hdr[0] | (hdr[1] << 8)))
    dev = Shtp(bus, addr)

    # 软复位让 FIFO 回到干净起点，再一次性转储原始帧结构
    print("[reset]", dev.write(1, b"\x01"))
    time.sleep_ms(800)
    try:
        bus.writeto(addr, b"\x00")
        time.sleep_us(100)
        d = bus.readfrom(addr, 276)
        print("[raw] n=%d %s" % (len(d), " ".join("%02x" % b for b in d[:40])))
    except Exception as exc:
        print("[raw] err %r" % (exc,))

    # 先把启动广告读完（头里 length 指示还有多少），再软复位拿干净状态
    adv = dev.wait_adv(1500)
    print("[adv-boot]", ("ok %dB" % len(adv)) if adv else "none")
    if adv is None:
        dev.write(1, b"\x01")
        time.sleep_ms(100)
        adv = dev.wait_adv(2500)
        print("[adv-reset]", ("ok %dB" % len(adv)) if adv else "none")
    if adv is None:
        print("[ERR] 收不到广告包 errs=%d" % dev.errs)
        return

    print("[pid-req]", dev.write(0, b"\xf9"))   # SHTP 产品 ID 请求，验证写通道
    time.sleep_ms(200)
    print("[feat05]", dev.enable(0x05, 10000))  # 旋转矢量
    time.sleep_ms(200)
    print("[feat08]", dev.enable(0x08, 10000))  # 游戏旋转矢量（无磁）
    time.sleep_ms(200)

    t0 = time.ticks_ms()
    last_print = 0
    n_rep = 0
    other = 0
    n05dbg = 0
    dumps = 0
    while time.ticks_diff(time.ticks_ms(), t0) < 6000:
        ch, body = dev.read()
        if ch < 0 or not body:
            continue
        if ch == 3:
            if dumps < 1:
                dumps += 1
                print("[body] len=%d %s" %
                      (len(body), " ".join("%02x" % x for x in body[:120])))
            # 通道 3 是批量包：0xFB 基准时间戳 + 多条报告，逐条扫描 0x05
            i = 0
            hit = False
            while i + 14 <= len(body):
                if body[i] == 0x05:
                    qi = _s16(body, i + 4) * Q14
                    qj = _s16(body, i + 6) * Q14
                    qk = _s16(body, i + 8) * Q14
                    qw = _s16(body, i + 10) * Q14
                    nrm = math.sqrt(qi * qi + qj * qj + qk * qk + qw * qw)
                    if nrm < 0.8 or nrm > 1.2:
                        if n05dbg < 6:
                            n05dbg += 1
                            print("[n05] i=%d nrm=%.3f q=(%.3f %.3f %.3f %.3f)" %
                                  (i, nrm, qi, qj, qk, qw))
                    if 0.8 < nrm < 1.2:      # 四元数模长≈1 才算真报告
                        yaw = math.atan2(2 * (qw * qk + qi * qj),
                                         1 - 2 * (qj * qj + qk * qk)) * DEG
                        s = 2 * (qw * qj - qk * qi)
                        if s > 1.0:
                            s = 1.0
                        elif s < -1.0:
                            s = -1.0
                        pitch = math.asin(s) * DEG
                        roll = math.atan2(2 * (qw * qi + qj * qk),
                                          1 - 2 * (qi * qi + qj * qj)) * DEG
                        n_rep += 1
                        hit = True
                        now = time.ticks_ms()
                        if time.ticks_diff(now, last_print) >= 250:
                            last_print = now
                            print("[euler] yaw=%7.2f pitch=%6.2f roll=%6.2f "
                                  "q=(%.3f %.3f %.3f %.3f) n=%.2f" %
                                  (yaw, pitch, roll, qi, qj, qk, qw, nrm))
                        i += 14
                        continue
                i += 1
            if not hit:
                other += 1
                if other <= 4:
                    print("[pkt] ch=3 len=%d body=%s" %
                          (len(body), " ".join("%02x" % x for x in body[:24])))
            continue
        other += 1
        if body[0] == 0xF1 or other <= 8:
            print("[pkt] ch=%d id=0x%02X len=%d body=%s" %
                  (ch, body[0], len(body),
                   " ".join("%02x" % x for x in body[:40])))

    dt = time.ticks_diff(time.ticks_ms(), t0) / 1000.0
    print("[done] 0x05 reports=%d in %.1fs -> %.0fHz, other=%d, errs=%d" %
          (n_rep, dt, n_rep / dt, other, dev.errs))


main()
