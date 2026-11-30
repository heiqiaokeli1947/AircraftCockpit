"""Cockpit 启动脚本。

调试阶段 AUTO_START=False：不会自动运行 main.py，便于通过
`mpremote run main.py` 或 REPL 反复重跑，避免烧录/上传冲突。
验证通过后改回 True 即可上电自启。
"""
import machine
import sys

# 调试：不超频，观察默认频率
AUTO_START = False
print("#DBG boot default_freq=%d AUTO_START=%s SOURCE env -> SIM default" % (machine.freq(), AUTO_START))

if AUTO_START:
    try:
        import main  # noqa: F401
    except Exception as exc:
        sys.print_exception(exc)
