"""Cockpit PFD 入口：组装状态/数据源/滤波/按键/应用，进入主循环。

调试期通过 `mpremote connect COM35 run main.py` 运行（soft reset 保证干净环境，
避免重复创建 display 导致崩溃，见 PIT-0031）。
"""
import config as C  # noqa: F401  触发数据源默认配置
import machine
from core.app import App
from core.filter import AttitudeFilter
from core.environment import Environment
from core.state import FlightState
from drivers.buttons import Buttons
from drivers.sensor_bus import SensorBus
from sources.bno_i2c_source import BnoI2cSource
from sources.bno_source import BnoSource
from sources.sim_source import SimSource


def main():
    # CPU 主频拉到 240MHz（ESP32-S3 官方上限）：viper 填充与 SoftI2C 位翻转线性受益。
    # 直推 SPI 走 APB 80MHz 分频，与主频无关，刷屏耗时不会变化。
    f0 = machine.freq()
    if f0 < 240_000_000:
        try:
            machine.freq(240_000_000)
        except ValueError:
            pass
    print("CPU %dMHz -> %dMHz" % (f0 // 1000000, machine.freq() // 1000000))
    state = FlightState()
    sim = SimSource()
    bus = SensorBus()
    environment = Environment(bus)
    bno = BnoI2cSource(bus) if C.BNO_IFACE == "I2C" else BnoSource()
    # 冷启动沿用 config.SOURCE，BNO 的初始化由主循环推进。
    if C.SOURCE == "BNO":
        bno.start()
    else:
        sim.start()
    flt = AttitudeFilter()
    btns = Buttons()
    app = App(state, sim, bno, flt, btns, environment)
    app.start()
    app.run()


if __name__ == "__main__":
    # 调试期默认不自启：崩溃会触发复位→自启→再崩溃的 boot loop。
    # 创建标记文件 _autostart 后上电才自启；否则在 REPL 手动 main.main()。
    import os
    try:
        os.stat("_autostart")
    except OSError:
        print("main.py: _autostart absent -> manual mode. Call main.main() to run.")
    else:
        main()
