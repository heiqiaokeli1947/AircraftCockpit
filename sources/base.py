"""数据源接口：所有姿态源必须实现 start/poll/stop，poll 非阻塞。"""


class AttitudeSource:
    name = "base"

    def start(self):
        pass

    def poll(self):
        """返回最新样本 dict（无新数据返回 None），不阻塞、不抛异常。"""
        return None

    def stop(self):
        pass

    def status(self):
        """返回供 SYS 页显示的状态字符串。"""
        return "ok"
