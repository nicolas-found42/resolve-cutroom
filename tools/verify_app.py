"""Drive the normal Qt ingest, inspect, filter, grade, and export flow offscreen."""

import os

os.environ["QT_QPA_PLATFORM"] = "offscreen"
from pathlib import Path
import sys
import tempfile
import time
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from PySide6.QtWidgets import QApplication
from cutroom.gui import Window, STYLE


def wait(app, condition):
    end = time.monotonic() + 180
    while not condition():
        app.processEvents()
        time.sleep(0.02)
        if time.monotonic() > end:
            raise TimeoutError("The desktop workflow timed out")


def main():
    if len(sys.argv) < 2:
        raise SystemExit(
            "Pass one or more short source videos. CUTROOM_SCREENSHOT can point to a PNG."
        )
    app = QApplication([])
    app.setStyle("Fusion")
    app.setStyleSheet(STYLE)
    w = Window()
    w.show()
    app.processEvents()
    w.ingest(sys.argv[1:])
    wait(app, lambda: w.worker is None)
    assert w.table.rowCount() > 0, w.status.text()
    w.table.setCurrentCell(0, 0)
    w.sdr.setChecked(True)
    w.look.setCurrentText("Warm print")
    w.strength.setValue(85)
    w.scrub.setValue(w.scrub.maximum())
    w.seek()
    assert w.screen.pixmap() is not None and not w.screen.pixmap().isNull()
    app.processEvents()
    if os.getenv("CUTROOM_SCREENSHOT"):
        assert w.grab().save(os.environ["CUTROOM_SCREENSHOT"])
    w.role.setCurrentText("B-roll")
    w.energy.setChecked(True)
    w.override_motion()
    w.cutoff.setCurrentIndex(2)
    assert w.shots[0].action
    w.cutoff.setCurrentIndex(1)
    w.filter.setCurrentText("High energy")
    assert w.table.rowCount() > 0
    w.filter.setCurrentText("All shots")
    app.processEvents()
    out = Path(tempfile.mkdtemp(prefix="cutroom-gui-export-"))
    w.write_to(out)
    wait(app, lambda: w.writer is None)
    assert w.exported, w.status.text()
    xmls = sorted(w.exported.glob("*.fcpxml"))
    assert xmls and all(ET.parse(p).find(".//asset-clip") is not None for p in xmls)
    print(
        f"{len(w.shots)} ranges; {len(xmls)} editable timelines; {len(list((w.exported / 'LUTs').glob('*.cube')))} LUTs"
    )
    print(w.exported)
    w.close()


if __name__ == "__main__":
    main()
