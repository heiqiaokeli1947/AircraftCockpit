"""Cockpit PFD 入口：组装状态/数据源/滤波/按键/应用，进入主循环。

调试期通过 `mpremote connect COM35 run main.py` 运行（soft reset 保证干净环境，
避免重复创建 display 导致崩溃，见 PIT-0031）。
"""
import config as C  # noqa: F401  触发数据源默认配置
from core.app import App
from core.filter import AttitudeFilter
from core.state import FlightState
from drivers.buttons import Buttons
from sources.bno_i2c_source import BnoI2cSource
from sources.bno_source import BnoSource
from sources.sim_source import SimSource


def main():
    state = FlightState()
    sim = SimSource()
    bno = BnoI2cSource() if C.BNO_IFACE == "I2C" else BnoSource()
    # 冷启动数据源由 config.SOURCE 决定（BNO 初始化约 3s，期间屏未起，不影响使用）
    if C.SOURCE == "BNO":
        bno.start()
    else:
        sim.start()
    flt = AttitudeFilter()
    btns = Buttons()
    app = App(state, sim, bno, flt, btns)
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
