"""DS3231 clock storage in UTC."""

import time


def _bcd(value):
    return ((value // 10) << 4) | (value % 10)


def _decimal(value):
    return (value >> 4) * 10 + (value & 15)


def days_in_month(year, month):
    if month == 2:
        return 28 + (year % 4 == 0 and (year % 100 != 0 or year % 400 == 0))
    return 30 if month in (4, 6, 9, 11) else 31


class DS3231:
    ADDRESS = 0x68

    def __init__(self, i2c):
        self.i2c = i2c

    def read(self):
        if self.i2c.readfrom_mem(self.ADDRESS, 0x0F, 1)[0] & 0x80:
            return None
        sec, minute, hour, _, day, month, year = self.i2c.readfrom_mem(
            self.ADDRESS, 0, 7)
        if hour & 0x40:
            hour = _decimal(hour & 0x1F) % 12 + (12 if hour & 0x20 else 0)
        else:
            hour = _decimal(hour & 0x3F)
        year = 2000 + _decimal(year) + (100 if month & 0x80 else 0)
        month, day = _decimal(month & 0x1F), _decimal(day & 0x3F)
        minute, sec = _decimal(minute & 0x7F), _decimal(sec & 0x7F)
        if not (1 <= month <= 12 and 1 <= day <= days_in_month(year, month)
                and hour < 24 and minute < 60 and sec < 60):
            return None
        return time.mktime((year, month, day, hour, minute, sec, 0, 0))

    def write(self, epoch):
        year, month, day, hour, minute, sec, weekday, _ = time.localtime(epoch)
        if not 2000 <= year <= 2099:
            raise ValueError("DS3231 year out of range")
        data = bytes(_bcd(x) for x in (sec, minute, hour, weekday + 1,
                                       day, month, year - 2000))
        self.i2c.writeto_mem(self.ADDRESS, 0, data)
        control, status = self.i2c.readfrom_mem(self.ADDRESS, 0x0E, 2)
        if control & 0x80:
            self.i2c.writeto_mem(self.ADDRESS, 0x0E, bytes((control & 0x7F,)))
        self.i2c.writeto_mem(self.ADDRESS, 0x0F, bytes((status & 0x7F,)))
