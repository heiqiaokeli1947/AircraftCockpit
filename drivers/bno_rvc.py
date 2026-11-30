"""BNO085 UART-RVC 帧对齐与解析（code-only：未在本机硬件验证）。

帧格式（19 字节，0 基索引，来源 SFU/CEVA 手册）：
  [0..1]  Header = 0xAA 0xAA
  [2]     Index（自增，用于丢帧检测）
  [3..4]  Yaw   LSB,MSB   (int16, /100 = 度)
  [5..6]  Pitch LSB,MSB
  [7..8]  Roll  LSB,MSB
  [9..10] X Accel LSB,MSB (int16, /100 = m/s^2，待实测确认)
  [11..12] Y Accel
  [13..14] Z Accel
  [15]   Motion Intent
  [16]   Motion Request
  [17]   Reserved
  [18]   Checksum（算法待实测：默认按 sum&0xFF 校验，失败也解析以避免丢数据）

接 BNO085 后需实测：① checksum 算法 ② 加速度标度 ③ 轴向映射符号。
"""
import struct

HEADER = b"\xAA\xAA"
FRAME_LEN = 19
ANGLE_SCALE = 100.0
ACCEL_SCALE = 100.0
_CHECKSUM_STRICT = False  # 实测确认校验算法后再置 True


class RvcParser:
    def __init__(self):
        self._buf = bytearray()
        self.last_index = -1
        self.cs_errors = 0

    def feed(self, data):
        """喂入新到的串口字节，返回解析出的样本列表（可能为空）。"""
        if data:
            self._buf.extend(data)
        out = []
        while True:
            i = self._buf.find(HEADER)
            if i < 0:
                # 保留最后一字节，防止包头被切分到两次读取
                if len(self._buf) > 1:
                    self._buf = self._buf[-1:]
                break
            if i > 0:
                del self._buf[:i]
            if len(self._buf) < FRAME_LEN:
                break
            frame = bytes(self._buf[:FRAME_LEN])
            del self._buf[:FRAME_LEN]
            sample = self._parse(frame)
            if sample is not None:
                out.append(sample)
        return out

    def _parse(self, f):
        cs_calc = sum(f[0:18]) & 0xFF
        cs_got = f[18]
        if _CHECKSUM_STRICT and cs_calc != cs_got:
            self.cs_errors += 1
            return None
        idx = f[2]
        yaw, pitch, roll, ax, ay, az = struct.unpack("<hhhhhh", f[3:15])
        drop = 0
        if self.last_index >= 0:
            d = (idx - self.last_index) & 0xFF
            if d > 1:
                drop = d - 1
        self.last_index = idx
        return {
            "yaw": yaw / ANGLE_SCALE,
            "pitch": pitch / ANGLE_SCALE,
            "roll": roll / ANGLE_SCALE,
            "ax": ax / ACCEL_SCALE,
            "ay": ay / ACCEL_SCALE,
            "az": az / ACCEL_SCALE,
            "index": idx,
            "drop": drop,
            "valid": True,
        }
