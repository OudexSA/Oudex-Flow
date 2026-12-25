"""Size of the interface, in percent, for small screens.

Qt reads the size once, when the application starts: a change needs a new start of the program.
"""
from __future__ import annotations

import ctypes
import os
import subprocess
import sys

from PySide6.QtCore import QSettings

from .constants import APP_ORG, APP_TITLE

SIZES = (125, 110, 100, 90, 80, 75, 70, 60)
AUTOMATIC = 0
SETTING = "display_percent"
COMFORTABLE = (1366, 768)   # the smallest screen where everything fits at 100 %
SMALLEST_AUTOMATIC = 70
VARIABLE = "QT_SCALE_FACTOR"


def chosen_size(settings: QSettings) -> int:
    """One of SIZES, or AUTOMATIC."""
    try:
        size = int(str(settings.value(SETTING, AUTOMATIC)))
    except ValueError:
        return AUTOMATIC
    return size if size in SIZES else AUTOMATIC


def automatic_size(width: int, height: int) -> int:
    """100, or less (in steps of 5) when the screen is too small for the main window."""
    if width <= 0 or height <= 0:
        return 100
    fitting = int(100 * min(width / COMFORTABLE[0], height / COMFORTABLE[1])) // 5 * 5
    return max(SMALLEST_AUTOMATIC, min(100, fitting))


def screen_size() -> tuple[int, int]:
    """Main screen in the units of Windows, its own scaling included; (0, 0) when unknown."""
    try:
        user, graphics = ctypes.WinDLL("user32"), ctypes.WinDLL("gdi32")
        user.GetDC.restype = ctypes.c_void_p
        user.ReleaseDC.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        graphics.GetDeviceCaps.argtypes = [ctypes.c_void_p, ctypes.c_int]
        context = user.GetDC(None)
        try:
            # HORZRES, VERTRES and LOGPIXELSX agree with each other, whether or not Windows scales this process.
            width, height, dots = (graphics.GetDeviceCaps(context, index) for index in (8, 10, 88))
        finally:
            user.ReleaseDC(None, context)
        return round(width * 96 / dots), round(height * 96 / dots)
    except (AttributeError, OSError, ZeroDivisionError):
        return 0, 0


def prepare() -> int:
    """To call before QApplication is made. Returns the size in use."""
    if os.environ.get(VARIABLE):
        return 100   # decided from outside
    size = chosen_size(QSettings(APP_ORG, APP_TITLE)) or automatic_size(*screen_size())
    if size != 100:
        os.environ[VARIABLE] = str(size / 100)
    return size


def forget() -> None:
    """To call after QApplication is made: programs started from here, the installer too, keep their own size."""
    os.environ.pop(VARIABLE, None)


def start_again() -> None:
    """Start a second copy of the program; the caller closes this one."""
    command = [sys.executable] if getattr(sys, "frozen", False) else [sys.executable, os.path.abspath(sys.argv[0])]
    # Without this variable, a PyInstaller program takes the new copy for a part of itself.
    subprocess.Popen(command, close_fds=True, env={**os.environ, "PYINSTALLER_RESET_ENVIRONMENT": "1"})
