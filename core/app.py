"""应用核心：显示/触摸初始化、页面路由、主循环。

显示与 tick 初始化严格沿用 SmartAquariumController 在同型硬件上的验证序列
（machine.Timer 5ms 推进 lv.tick_inc → 否则整屏黑/触摸无响应，见 PIT-0035）。
"""
import gc
import os
import time

import lvgl as lv
from lv_utils import event_loop
from machine import I2C, Pin, Timer

import config as C
from drivers.backlight import Backlight
from drivers.nmea_gps import NmeaGps
from drivers.st7796 import ST7796
from drivers.touch import Touch
# 注意：ui.* 模块在 display 创建之后再导入（_build_ui 内），避免开机导入阶段的
# 堆分配污染 LVGL 全局状态导致 display_create 读到垃圾（本固件 lv 与 GC 堆共用）。

BUFFER_LINES = 320  # 整屏缓冲（PSRAM 充足），脏区只 flush 1 次
TAB_H = 30
TAB_Y = C.DISP_H - TAB_H


class App:
    def __init__(self, state, sim, bno, flt, btns, environment):
        self.state = state
        self.sim = sim
        self.bno = bno
        self.flt = flt
        self.btns = btns
        self.environment = environment
        self.gps = NmeaGps()
        self.current = bno if C.SOURCE == "BNO" else sim
        self.state.source = self.current.name

        self.panel = None
        self.touch = None
        self.bl = None
        self.i2c = None
        self.display = None
        self.indev = None
        self.buffer = None
        self.screen = None
        self._tick_timer = None

        self.statusbar = None
        self.pages = []
        self.page_index = 0
        self.tabs = []
        self._started = False
        self._flush_count = 0
        self._fps = 0
        self._fps_count = 0
        self._fps_t = 0
        # 性能统计累加器（DEBUG_STATS）
        self._st_iters = 0
        self._st_upd = 0
        self._st_th_us = 0
        self._st_fl_us = 0
        self._st_fl_n = 0
        self._st_fl_bytes = 0
        self._st_fl_max = 0
        self._st_upd_us = 0
        self._st_per_us = 0
        self._st_prev = 0
        self._st_t0 = 0
        self._sb_t = 0

    # ---------------- 启动 ----------------
    def start(self):
        if self._started:
            return
        # lvgl 导入即自动初始化。必须在导入重 UI 模块之前创建 display：本固件
        # LV_USE_STDLIB_MALLOC=LV_STDLIB_MICROPYTHON，lv 与 Python 共用 GC 堆，开机
        # 阶段的堆分配会污染 lv 全局，使 display_create 读到垃圾尺寸而崩。display
        # 一旦创建并被 self.display 持有，后续重导入只影响 lv 全局（screen_active/
        # display_get_default 不可再用），实例方法 self.display.* 仍可靠。
        # 软复位不清 LVGL C 状态，重跑前须硬复位；不要调 lv.deinit()（会破坏堆）。
        self.i2c = I2C(1, sda=Pin(C.PIN_TP_SDA), scl=Pin(C.PIN_TP_SCL),
                       freq=C.I2C_FREQ)
        self.panel = ST7796()
        self.touch = Touch(self.i2c)
        self.bl = Backlight(100)
        if C.DEBUG_STATS:
            self._spi_probe()

        self.display = lv.display_create(C.DISP_W, C.DISP_H)
        self.display.set_color_format(lv.COLOR_FORMAT.RGB565_SWAPPED)
        self.display.set_flush_cb(self._flush)
        self.buffer = bytearray(C.DISP_W * BUFFER_LINES * 2)
        self.display.set_buffers(self.buffer, None, len(self.buffer),
                                 lv.DISPLAY_RENDER_MODE.PARTIAL)
        # PIT-0035：仅 event_loop 不够，必须显式 5ms tick，否则整屏黑/触摸无响应。
        self._tick_timer = Timer(1)
        self._tick_timer.init(period=5, mode=Timer.PERIODIC,
                              callback=lambda t: lv.tick_inc(5))
        if C.USE_EVENT_LOOP:
            event_loop.current_instance() or event_loop()

        self.indev = lv.indev_create()
        self.indev.set_type(lv.INDEV_TYPE.POINTER)
        self.indev.set_display(self.display)
        self.indev.set_read_cb(self._read_touch)

        # display 创建之后再导入主题与页面（重模块），并用实例方法取屏。
        from ui.theme import HEX
        self.HEX = HEX
        self.screen = self.display.get_screen_active()
        self.screen.set_style_bg_color(self.HEX(C.C_BG), 0)
        self.screen.set_style_bg_opa(lv.OPA.COVER, 0)
        self.screen.set_style_text_font(lv.font_song_16, 0)
        self.screen.remove_flag(lv.obj.FLAG.SCROLLABLE)

        self._build_ui()
        self.set_page(C.START_PAGE if 0 <= C.START_PAGE <= 2 else 0)
        self._fps_t = time.ticks_ms()
        self._started = True
        print("Cockpit app started: SOURCE=%s TP=%s free=%d" %
              (self.current.name, self.touch.available, gc.mem_free()))

    def _spi_probe(self):
        """裸写 60KB 测 SPI 实测带宽（CS 未选中，面板忽略）。用于判断是
        波特率被整数分频降档，还是软件渲染才是瓶颈。"""
        buf = bytes(61440)
        t0 = time.ticks_us()
        self.panel.spi.write(buf)
        dt = time.ticks_diff(time.ticks_us(), t0)
        if dt > 0:
            print("#SPI 60KB in %dus -> %.1fMbit/s (%.1fMB/s)" %
                  (dt, 491520.0 / dt, 61440.0 / dt))

    def _flush(self, disp, area, color_p):
        self._flush_count += 1
        if C.DEBUG_STATS:
            t0 = time.ticks_us()
            self.panel.flush(disp, area, color_p)
            dt = time.ticks_diff(time.ticks_us(), t0)
            self._st_fl_us += dt
            self._st_fl_n += 1
            self._st_fl_bytes += (area.x2 - area.x1 + 1) * (area.y2 - area.y1 + 1) * 2
            if dt > self._st_fl_max:
                self._st_fl_max = dt
        else:
            self.panel.flush(disp, area, color_p)

    def _read_touch(self, indev, data):
        self.touch.read(indev, data)

    def _blit_adi(self, buf, w, h):
        """姿态球自绘缓冲直接写屏。只在 PFD 可见时写，避免覆盖其它页。"""
        if self.page_index == 0:
            self.panel.blit(buf, w, h, C.ADI_X, C.ADI_Y)

    # ---------------- UI 构建 ----------------
    def _build_ui(self):
        # display 已创建，此处导入重 UI 模块安全（只用 self.screen 实例构建控件）。
        from ui.widgets.statusbar import StatusBar
        from ui.pages.pfd import PfdPage
        from ui.pages.nd import NdPage
        from ui.pages.sys import SysPage
        self.statusbar = StatusBar(self.screen)
        pfd = PfdPage(self.screen, self.environment, on_adi_frame=self._blit_adi)
        nd = NdPage(self.screen)
        sysp = SysPage(self.screen, self.environment, on_source=self.switch_source,
                       on_calibrate=self.calibrate)
        self.pages = [pfd, nd, sysp]
        self._build_tabs()

    def _build_tabs(self):
        names = [p.NAME for p in self.pages]
        n = len(names)
        w = C.DISP_W // n
        for i, name in enumerate(names):
            btn = lv.button(self.screen)
            btn.set_size(w - 2, TAB_H - 2)
            btn.set_pos(i * w + 1, TAB_Y + 1)
            btn.set_style_radius(4, 0)
            btn.set_style_bg_color(self.HEX(C.C_TAB_BG), 0)
            btn.set_style_bg_opa(lv.OPA.COVER, 0)
            btn.set_style_border_width(1, 0)
            btn.set_style_border_color(self.HEX(C.C_TAB_BORDER), 0)
            btn.add_event_cb(lambda e, idx=i: self.set_page(idx),
                             lv.EVENT.CLICKED, None)
            lab = lv.label(btn)
            lab.set_text(name)
            lab.set_style_text_font(lv.font_montserrat_16, 0)
            lab.set_style_text_color(self.HEX(C.C_INK), 0)
            lab.set_align(lv.ALIGN.CENTER)
            self.tabs.append(btn)

    def set_page(self, idx):
        self.page_index = idx % len(self.pages)
        for i, p in enumerate(self.pages):
            p.set_visible(i == self.page_index)
        # 标签高亮
        for i, btn in enumerate(self.tabs):
            if i == self.page_index:
                btn.set_style_bg_color(self.HEX(C.C_TAB_ACTIVE), 0)
                btn.set_style_border_color(self.HEX(C.C_TAB_HIGHLIGHT), 0)
            else:
                btn.set_style_bg_color(self.HEX(C.C_TAB_BG), 0)
                btn.set_style_border_color(self.HEX(C.C_TAB_BORDER), 0)
        # 立即同步状态栏页名，避免切换后最多 STATUS_PERIOD_MS 仍显示旧页
        if self.statusbar is not None and self.touch is not None:
            self.statusbar.update(self.state, self.pages[self.page_index].NAME,
                                  self.touch.available,
                                  self.current.status())

    # ---------------- 数据源 ----------------
    def switch_source(self, name):
        if name not in ("SIM", "BNO"):
            return
        if name == self.current.name:
            return
        try:
            self.current.stop()
        except Exception:
            pass
        self.current = self.bno if name == "BNO" else self.sim
        try:
            self.current.start()
        except Exception as exc:
            print("source start:", exc)
        self.state.source = self.current.name
        self.flt.reset()
        print("SOURCE ->", self.current.name)

    def calibrate(self):
        src = self.current
        if hasattr(src, "calibrate_zero"):
            ok = src.calibrate_zero()
            print("calibrate:", ok)
        else:
            self.flt.reset()

    # ---------------- 每帧更新 ----------------
    def update(self, now):
        self.environment.poll(now)
        # 数据源 -> 滤波 -> state
        s = self.current.poll()
        self.flt.feed(s, self.state, now)
        self.gps.poll(now)
        if self.current is self.sim:
            self.state.ground_kmh = self.state.ias_kt * 1.852
            self.state.elevation_m = self.state.alt_ft * 0.3048
            self.state.gps_status = "SIM"
        else:
            self.state.ground_kmh = self.gps.speed
            self.state.elevation_m = self.gps.altitude
            self.state.gps_status = self.gps.status(now)

        # 只刷新可见页（PAT-0018）。SYS 页签名与其它页不同，分支调用，
        # 否则 page.update(self.state) 单参调用 SysPage.update 会 TypeError。
        # 状态栏与 SYS 页按 2Hz 节流：每帧刷它们会白白吃掉 SPI 带宽。
        if time.ticks_diff(now, self._sb_t) >= C.STATUS_PERIOD_MS:
            self._sb_t = now
            if self.page_index == 2:
                self.pages[2].update(self.state, self.touch.available,
                                     self.current.status(), self.bno.status(),
                                     gc.mem_free())
            self.statusbar.update(self.state, self.pages[self.page_index].NAME,
                                  self.touch.available, self.current.status())
            if self.page_index != 2:
                self.pages[self.page_index].update(self.state)
        elif self.page_index != 2:
            self.pages[self.page_index].update(self.state)

        self._fps_count += 1
        dt = time.ticks_diff(now, self._fps_t)
        if dt >= 1000:
            self._fps = self._fps_count * 1000 // max(1, dt)
            self.state.fps = self._fps
            self._fps_count = 0
            self._fps_t = now
        self.state.uptime_s = (now - self._start_ms) / 1000.0 if self._start_ms else 0

    def handle_btn(self, event):
        if event == "prev":
            self.set_page(self.page_index - 1)
        elif event == "next":
            self.set_page(self.page_index + 1)
        elif event == "ok_long":
            self.calibrate()

    # ---------------- 截图（调试用，snapshot_take 离屏重绘当前屏） ----------------
    def _maybe_shot(self, now):
        """检测 _shot 标记文件（内容 '0'/'1'/'2' 可指定页，空=当前页）。
        触发：主机 _shot.py 上传标记后硬复位，冷启动满 2s 自动截图一次。
        结果：/shot.rgb565 原始像素 + 串口 #SHOT 元信息，随后删除标记。"""
        try:
            os.stat("_shot")
        except OSError:
            return
        if self._start_ms and time.ticks_diff(now, self._start_ms) < 4000:
            return  # 等 UI 稳定、mock 姿态展开；fps 统计窗口避开启动与构建期
        try:
            with open("_shot") as f:
                txt = f.read().strip()
            if txt in ("0", "1", "2"):
                self.set_page(int(txt))
            self.update(now)
            lv.task_handler()
            time.sleep_ms(120)
            lv.task_handler()
            # 本绑定为 2 参版本 snapshot_take(obj, cf)；显式要标准 RGB565，
            # 主机端无需字节交换（sw 标志仍按实际 cf 上报）。
            dsc = lv.snapshot_take(self.screen, lv.COLOR_FORMAT.RGB565)
            w, h, cf = dsc.header.w, dsc.header.h, dsc.header.cf
            size = dsc.data_size
            data = dsc.data
            if not isinstance(data, (bytes, bytearray)):
                data = data.__dereference__(size)
            with open("/shot.rgb565", "wb") as f:
                f.write(data)
            # 9.3 snapshot_take 返回 lv_draw_buf_t（header/data/data_size 同构），
            # snapshot_free 要求 image_dsc_t 会报类型错；改用 draw_buf_destroy。
            try:
                lv.draw_buf_destroy(dsc)
            except Exception:
                pass  # 一次性调试截图，释放失败不阻塞；硬复位即清理
            os.remove("_shot")
            print("#SHOT saved /shot.rgb565 %d bytes %dx%d cf=%d sw=%d" %
                  (size, w, h, cf,
                   1 if cf == lv.COLOR_FORMAT.RGB565_SWAPPED else 0))
        except Exception as exc:
            import sys
            sys.print_exception(exc)
            try:
                os.remove("_shot")
            except OSError:
                pass

    def _print_stats(self, now):
        dt = time.ticks_diff(now, self._st_t0)
        if dt <= 0:
            dt = 1
        print("#STAT %dms it=%d(%.1f/s) per=%.1fms upd=%d(%.1f/s) up=%.0fms "
              "th=%.0fms/s fl=%d(%.1f/s) flKB=%.0f flms=%.0f/s flmax=%.1fms "
              "free=%dKB" % (
                  dt,
                  self._st_iters, self._st_iters * 1000.0 / dt,
                  self._st_per_us / max(1, self._st_iters),
                  self._st_upd, self._st_upd * 1000.0 / dt,
                  self._st_upd_us / 1000.0,
                  self._st_th_us / 1000.0,
                  self._st_fl_n, self._st_fl_n * 1000.0 / dt,
                  self._st_fl_bytes / 1024.0,
                  self._st_fl_us / 1000.0,
                  self._st_fl_max / 1000.0,
                  gc.mem_free() // 1024))
        self._st_t0 = now
        self._st_iters = self._st_upd = 0
        self._st_th_us = self._st_fl_us = 0
        self._st_fl_n = self._st_fl_bytes = self._st_fl_max = 0
        self._st_upd_us = 0
        self._st_per_us = 0

    # ---------------- 主循环 ----------------
    def run(self):
        if not self._started:
            self.start()
        self._start_ms = time.ticks_ms()
        self._shot_chk = 0
        self._st_t0 = time.ticks_ms()
        next_ui = time.ticks_ms()
        try:
            while True:
                now = time.ticks_ms()
                ev = self.btns.scan(now)
                if ev:
                    self.handle_btn(ev)
                if time.ticks_diff(now, next_ui) < 0:
                    # sleep_ms 在本固件按 10ms 粒度取整，会把 50ms 周期拖成 ~57ms；
                    # sleep_us 是微秒级忙等，既精确又不阻塞 Ctrl-C/REPL。
                    time.sleep_us(1000)
                    continue
                self._st_iters += 1
                if self._st_prev:
                    self._st_per_us += time.ticks_diff(now, self._st_prev)
                self._st_prev = now
                next_ui = time.ticks_add(next_ui, C.UI_PERIOD_MS)
                if time.ticks_diff(now, next_ui) >= C.UI_PERIOD_MS:
                    next_ui = time.ticks_add(now, C.UI_PERIOD_MS)
                t_u = time.ticks_us()
                self.update(now)
                self._st_upd_us += time.ticks_diff(time.ticks_us(), t_u)
                self._st_upd += 1
                # 渲染只在 UI tick 内做一次：每 10ms 空转 task_handler 实测吃掉
                # 一半主循环时间，触摸 50ms 延迟可接受。
                if C.MANUAL_TASK:
                    t0 = time.ticks_us()
                    lv.task_handler()
                    self._st_th_us += time.ticks_diff(time.ticks_us(), t0)
                # 截图标记只在开机前 30s 内轮询：os.stat 在根目录文件多时耗时
                # 数毫秒~十几毫秒，常驻轮询会白白吃掉 20Hz 周期。
                if time.ticks_diff(now, self._start_ms) < 30000 and \
                        time.ticks_diff(now, self._shot_chk) >= 400:
                    self._shot_chk = now
                    self._maybe_shot(now)
                if C.DEBUG_STATS and time.ticks_diff(now, self._st_t0) >= 2000:
                    self._print_stats(now)
        except KeyboardInterrupt:
            print("Cockpit stopped by user")
            raise
        except Exception as exc:
            import sys
            sys.print_exception(exc)
            raise
