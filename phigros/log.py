"""统一的日志初始化。

移植自 YFY0109/Phigros-Resource-Extractor 的 src/log.py(GPL-3.0)。
"""
import logging
import sys

LOGGER_NAME = "phigros"


def init_console_logger(level=logging.INFO):
    """返回带控制台 handler 的 logger;窄编码控制台下用 errors=replace 兜底。"""
    logger = logging.getLogger(LOGGER_NAME)
    logger.setLevel(level)
    logger.handlers.clear()
    handler = logging.StreamHandler(sys.stdout)
    try:
        handler.stream.reconfigure(errors="replace")
    except (AttributeError, ValueError):
        pass
    handler.setFormatter(logging.Formatter("%(levelname)s %(message)s"))
    logger.addHandler(handler)
    logger.propagate = False
    return logger


def get_logger():
    """返回已初始化的 logger;未初始化时先初始化一次。"""
    logger = logging.getLogger(LOGGER_NAME)
    if not logger.handlers:
        init_console_logger()
    return logger
