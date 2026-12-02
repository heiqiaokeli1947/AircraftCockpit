"""Low-rate acquisition and recovery for the devices sharing the attitude bus."""

import time
from machine import RTC

import config as C
from drivers.ds3231 import DS3231
from drivers.hdc1080 import HDC1080


class Environment:
    def __init__(self, owner):
        self.owner = owner
        self.generation = 0
        self.sample = None
        self.sample_at = None
        self.clock_status = "OFFLINE"
        now = time.ticks_ms()
        self.hdc_due = self.rtc_due = now
        self.pending = False

    def poll(self, now):
        if self.generation != self.owner.generation:
            self.generation = self.owner.generation
            self.hdc = HDC1080(self.owner.bus)
            self.rtc = DS3231(self.owner.bus)
            self.ready = self.pending = False
        if self.sample_at is not None and time.ticks_diff(now, self.sample_at) >= 10000:
            self.sample = self.sample_at = None
        if time.ticks_diff(now, self.hdc_due) >= 0:
            try:
                if self.pending:
                    self.sample = self.hdc.read()
                    self.sample_at = now
                    self.pending = False
                    self.hdc_due = time.ticks_add(now, 2000)
                else:
                    if not self.ready:
                        self.hdc.configure()
                        self.ready = True
                    self.hdc.trigger()
                    self.pending = True
                    self.hdc_due = time.ticks_add(time.ticks_ms(), 20)
            except OSError:
                self.ready = self.pending = False
                self.hdc_due = time.ticks_add(now, 3000)
                self.owner.recover()
                return
        if time.ticks_diff(now, self.rtc_due) >= 0:
            self.rtc_due = time.ticks_add(now, 3000)
            try:
                epoch = self.rtc.read()
                self.clock_status = "SET CLOCK" if epoch is None else "DS3231 OK"
                if epoch is not None and abs(time.time() - epoch) > 1:
                    self._sync(epoch)
            except OSError:
                self.clock_status = "RTC OFFLINE"
                self.owner.recover()

    def local_time(self):
        return time.localtime(time.time() + C.CLOCK_UTC_OFFSET_S)

    def set_local(self, fields):
        epoch = time.mktime(tuple(fields) + (0, 0, 0)) - C.CLOCK_UTC_OFFSET_S
        saved = False
        try:
            DS3231(self.owner.bus).write(epoch)
            self.clock_status = "DS3231 OK"
            saved = True
        except (OSError, ValueError):
            self.clock_status = "RTC OFFLINE"
        self._sync(epoch)
        return saved

    @staticmethod
    def _sync(epoch):
        year, month, day, hour, minute, second, weekday, _ = time.localtime(epoch)
        RTC().datetime((year, month, day, weekday, hour, minute, second, 0))
