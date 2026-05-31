"""LangGraph智能旅行助手 - 后端应用"""

import sys


def _configure_utf8_stdio() -> None:
    """避免Windows GBK控制台在输出中文/状态符号时中断进程."""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is None:
            continue
        try:
            reconfigure(encoding="utf-8")
        except Exception:
            pass


_configure_utf8_stdio()

__version__ = "1.0.0"

