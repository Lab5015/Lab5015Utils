"""Compatibility module: old write()/readline() ZMQ client.

New code should use :class:`lab5015utils.transport.ZmqClient` and its query().
"""
from lab5015utils.transport import ZmqClient


class serialClient:
    def __init__(self, port, timeout=5.0):
        self.port = port
        self._client = ZmqClient(port, timeout=timeout)
        self._reply = ""

    def write(self, msg):
        self._reply = self._client.query(msg)

    def readline(self):
        return self._reply
