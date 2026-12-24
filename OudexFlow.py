from __future__ import annotations

import sys
import traceback

from PySide6.QtWidgets import QApplication, QMessageBox

from oudex_dossierflow.ui import run


if __name__ == "__main__":
    try:
        run()
    except Exception:
        app = QApplication.instance() or QApplication(sys.argv)
        QMessageBox.critical(None, "Fatal error", traceback.format_exc())
