"""Error log and last-resort handler: a windowed EXE has no console to print to."""
from __future__ import annotations

import logging
import sys
import threading
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Callable

LOG_FILENAME = "oudex_flow.log"
logger = logging.getLogger("oudex_flow")


def setup_logging(folder: Path) -> Path:
    path = folder / LOG_FILENAME
    if not logger.handlers:
        handler = RotatingFileHandler(path, maxBytes=512 * 1024, backupCount=2, encoding="utf-8")
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
        logger.addHandler(handler)
        logger.setLevel(logging.INFO)
    return path


def install_exception_hooks(notify: Callable[[BaseException], None]) -> None:
    """Log every unhandled error; notify() runs for those raised on the main thread."""
    showing = False

    def _hook(exc_type, exc, tb) -> None:
        nonlocal showing
        logger.error("Unhandled error", exc_info=(exc_type, exc, tb))
        if showing or issubclass(exc_type, KeyboardInterrupt):
            return
        showing = True
        try:
            notify(exc)
        finally:
            showing = False

    def _thread_hook(args) -> None:
        logger.error("Unhandled error in %s", args.thread, exc_info=(args.exc_type, args.exc_value, args.exc_traceback))

    sys.excepthook = _hook
    threading.excepthook = _thread_hook
