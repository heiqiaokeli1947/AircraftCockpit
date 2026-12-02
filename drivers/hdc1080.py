# SPDX-FileCopyrightText: 2024 Mike Causer <https://github.com/mcauser>
# SPDX-License-Identifier: MIT
"""Adapted from the HDC1080 driver referenced by knowledge-base REC-0005."""

from struct import unpack


class HDC1080:
    ADDRESS = 0x40

    def __init__(self, i2c):
        self.i2c = i2c

    def configure(self):
        self.i2c.writeto(self.ADDRESS, b"\xff")
        if self.i2c.readfrom(self.ADDRESS, 2) != b"\x10\x50":
            raise OSError("HDC1080 ID mismatch")
        self.i2c.writeto(self.ADDRESS, b"\x02\x10\x00")

    def trigger(self):
        self.i2c.writeto(self.ADDRESS, b"\x00")

    def read(self):
        temp, humidity = unpack(">HH", self.i2c.readfrom(self.ADDRESS, 4))
        return temp * (165.0 / 65536) - 40, humidity * (100.0 / 65536)
