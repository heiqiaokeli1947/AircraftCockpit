"""Bounded, read-only NMEA 0183 ingestion for motorcycle speed and altitude."""

import time
from machine import Pin, UART

import config as C

STALE_MS = 3000
MAX_LINE = 128


class NmeaGps:
    def __init__(self):
        self.uart = None
        self.retry_at = time.ticks_ms()
        self.line = bytearray(MAX_LINE)
        self.line_len = 0
        self.active = False
        self.buffer = bytearray(192)
        self.speed = self.altitude = None
        self.speed_at = self.alt_at = self.last_sentence = None

    def poll(self, now):
        if self.speed_at is not None and time.ticks_diff(now, self.speed_at) >= STALE_MS:
            self.speed = None
        if self.alt_at is not None and time.ticks_diff(now, self.alt_at) >= STALE_MS:
            self.altitude = None
        try:
            if self.uart is None:
                if time.ticks_diff(now, self.retry_at) < 0:
                    return
                self.uart = UART(C.GPS_UART, baudrate=C.GPS_BAUD, bits=8, parity=None,
                                 stop=1, rx=Pin(C.PIN_GPS_RX), tx=Pin(C.PIN_GPS_TX),
                                 timeout=0, timeout_char=0, rxbuf=1024)
            count = min(self.uart.any(), len(self.buffer))
            if count:
                size = self.uart.readinto(self.buffer, count) or 0
                for i in range(size):
                    self._byte(self.buffer[i], now)
        except (OSError, ValueError):
            if self.uart is not None:
                self.uart.deinit()
            self.uart = None
            self.retry_at = time.ticks_add(now, STALE_MS)
            self.speed = self.altitude = None
            self.last_sentence = None
            self.active = False

    def _byte(self, byte, now):
        if byte == 36:  # $
            self.line_len = 0
            self.active = True
        elif self.active:
            if byte == 10:  # LF
                self.active = False
                self._sentence(now)
            elif byte != 13:
                if self.line_len < MAX_LINE:
                    self.line[self.line_len] = byte
                    self.line_len += 1
                else:
                    self.active = False

    def _sentence(self, now):
        body, sep, expected = bytes(memoryview(self.line)[:self.line_len]).partition(b"*")
        if not sep or len(expected) != 2:
            return
        checksum = 0
        for byte in body:
            checksum ^= byte
        try:
            if checksum != int(expected, 16):
                return
            fields = body.split(b",")
            name = fields[0]
            if len(name) != 5:
                return
            self.last_sentence = now
            if name[2:] == b"RMC" and len(fields) > 7:
                self.speed = None
                self.speed_at = now
                if fields[2] == b"A":
                    speed = float(fields[7]) * 1.852
                    if 0 <= speed <= 999:
                        self.speed = speed
            elif name[2:] == b"GGA" and len(fields) > 10:
                self.altitude = None
                self.alt_at = now
                if int(fields[6]) in (1, 2, 3, 4, 5) and fields[10] == b"M":
                    altitude = float(fields[9])
                    if -1000 <= altitude <= 10000:
                        self.altitude = altitude
        except ValueError:
            # Invalid fields leave just the affected value unavailable.
            return

    def status(self, now):
        if self.last_sentence is None or time.ticks_diff(now, self.last_sentence) >= STALE_MS:
            return "GPS OFF"
        if self.speed is not None and self.altitude is not None:
            return "GPS OK"
        if self.speed is not None or self.altitude is not None:
            return "GPS PART"
        return "GPS NO FIX"
