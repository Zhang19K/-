from __future__ import annotations

import traceback
from pathlib import Path

from financial_report_system.gui import launch_gui


LOG_PATH = Path(__file__).with_name("gui_launcher_error.log")


if __name__ == "__main__":
    try:
        launch_gui()
    except Exception:  # noqa: BLE001
        LOG_PATH.write_text(traceback.format_exc(), encoding="utf-8")
        raise
