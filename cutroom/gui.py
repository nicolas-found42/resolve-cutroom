"""Cutroom desktop workbench. Runs without a network connection or a Resolve license."""

import sys
from pathlib import Path

import av
import numpy as np
from PySide6.QtCore import Qt, QThread, Signal, QSignalBlocker
from PySide6.QtGui import QColor, QImage, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMainWindow,
    QPushButton,
    QSlider,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from .analysis import analyze
from .grade import LOOKS, transform
from .handoff import export, hdr, install_bridge, install_luts
from .semantic import Classifier

EXTENSIONS = {
    ".mp4",
    ".mov",
    ".mxf",
    ".mkv",
    ".avi",
    ".webm",
    ".m4v",
    ".mts",
    ".m2ts",
    ".mpg",
    ".mpeg",
    ".y4m",
    ".ts",
}
STYLE = """
QWidget { background: #171b20; color: #e8edee; font-family: 'Helvetica Neue','Segoe UI',sans-serif; font-size: 13px; }
QLabel#brand {font-size: 28px; font-weight: 700; letter-spacing: -1px;}
QLabel#section {font-size: 17px; font-weight: 650;}
QLabel#muted {color: #abb8ba;}
QPushButton,QComboBox {background:#303940; border:1px solid #4a555a; border-radius:5px; padding:7px 11px;}
QPushButton:hover,QComboBox:hover {background:#3b484e;}
QPushButton#primary {background:#a7edc6; border:1px solid #a7edc6; color:#10251c; font-weight:650;}
QPushButton:disabled {color:#85938f; background:#343b39; border-color:#424c47;}
QTableWidget {background:#1b2126; alternate-background-color:#20272c; border:1px solid #364047; gridline-color:#364047; selection-background-color:#365347; selection-color:#fff;}
QHeaderView::section {background:#252d32; color:#bbc7c6; border:0; padding:8px; text-align:left;}
QLabel#screen {background:#0c0f12; border-radius:5px; color:#aab9b6;}
QSlider::groove:horizontal {height:4px;background:#39464a;border-radius:2px;}
QSlider::handle:horizontal {width:14px;margin:-5px 0;background:#a7edc6;border-radius:7px;}
QCheckBox {spacing:7px;}
QSplitter::handle {background:#313a40;width:2px;}
"""


def clock(frame, rate):
    t = frame / float(rate)
    return f"{int(t) // 60:02}:{int(t) % 60:02}.{int(t * 10) % 10}"


class Worker(QThread):
    update = Signal(str)
    result = Signal(object, object)

    def __init__(self, paths):
        super().__init__()
        self.paths = paths

    def run(self):
        out, errors = [], []
        try:
            classifier = Classifier()
            for i, path in enumerate(self.paths, 1):
                if self.isInterruptionRequested():
                    break
                self.update.emit(f"Reading {i}/{len(self.paths)}  ·  {path.name}")
                try:
                    out.extend(
                        analyze(
                            path,
                            classifier,
                            self.update.emit,
                            self.isInterruptionRequested,
                        )
                    )
                except InterruptedError:
                    break
                except Exception as exc:
                    errors.append(f"{path.name}: {exc}")
        except Exception as exc:
            errors.append(str(exc))
        self.result.emit(out, errors)


class Exporter(QThread):
    result = Signal(str, str)

    def __init__(self, args):
        super().__init__()
        self.args = args

    def run(self):
        try:
            self.result.emit(str(export(*self.args)), "")
        except Exception as exc:
            self.result.emit("", str(exc))


class Window(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Cutroom — Resolve selects")
        self.resize(1180, 740)
        self.setAcceptDrops(True)
        self.shots = []
        self.worker = None
        self.writer = None
        self.picture = None
        self.exported = None
        self.closing = False
        self.manual_motion = set()
        self.current_frame = None
        body = QWidget()
        self.setCentralWidget(body)
        layout = QVBoxLayout(body)
        layout.setContentsMargins(22, 18, 22, 16)
        layout.setSpacing(12)
        bar = QHBoxLayout()
        layout.addLayout(bar)
        bar.addWidget(self.label("Cutroom", "brand"))
        bar.addSpacing(10)
        bar.addWidget(self.label("Resolve selects", "muted"))
        bar.addStretch()
        self.add = self.button("Add footage", self.pick, bar)
        self.folder = self.button("Add folder", self.pick_folder, bar)
        self.publish = self.button("Export to Resolve", self.write, bar, "primary")
        splitter = QSplitter()
        layout.addWidget(splitter, 1)
        left = QWidget()
        lv = QVBoxLayout(left)
        lv.setContentsMargins(0, 0, 12, 0)
        controls = QHBoxLayout()
        lv.addLayout(controls)
        controls.addWidget(self.label("Shot list", "section"))
        controls.addStretch()
        self.filter = QComboBox()
        self.filter.addItems(
            [
                "All shots",
                "B-roll",
                "High energy",
                "Subject movement",
                "Camera movement",
                "Presentation",
                "Review",
            ]
        )
        self.filter.currentTextChanged.connect(self.show_rows)
        controls.addWidget(self.filter)
        thresholds = QHBoxLayout()
        lv.addLayout(thresholds)
        thresholds.addWidget(self.label("Motion cutoff", "muted"))
        self.cutoff = QComboBox()
        for name, value in [
            ("Broad · 20", 20),
            ("Balanced · 48", 48),
            ("Strong · 72", 72),
        ]:
            self.cutoff.addItem(name, value)
        self.cutoff.setCurrentIndex(1)
        self.cutoff.currentIndexChanged.connect(self.change_cutoff)
        thresholds.addWidget(self.cutoff)
        thresholds.addStretch()
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(
            ["Source / range", "Role", "Motion", "Use"]
        )
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        self.table.setShowGrid(False)
        self.table.verticalHeader().hide()
        self.table.horizontalHeader().setSectionResizeMode(
            0, QHeaderView.ResizeMode.Stretch
        )
        for col in (1, 2, 3):
            self.table.horizontalHeader().setSectionResizeMode(
                col, QHeaderView.ResizeMode.ResizeToContents
            )
        self.table.currentCellChanged.connect(self.row_changed)
        lv.addWidget(self.table)
        splitter.addWidget(left)
        right = QWidget()
        rv = QVBoxLayout(right)
        rv.setContentsMargins(14, 0, 0, 0)
        self.caption = self.label("Shot preview", "section")
        rv.addWidget(self.caption)
        self.screen = self.label("Drop footage here to find your selects.", "screen")
        self.screen.setMinimumSize(240, 150)
        self.screen.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.screen.setSizePolicy(
            self.screen.sizePolicy().Policy.Ignored,
            self.screen.sizePolicy().Policy.Expanding,
        )
        rv.addWidget(self.screen, 1)
        scrub = QHBoxLayout()
        rv.addLayout(scrub)
        scrub.addWidget(self.label("Frame", "muted"))
        self.scrub = QSlider(Qt.Orientation.Horizontal)
        self.scrub.sliderReleased.connect(self.seek)
        self.scrub.actionTriggered.connect(
            lambda _: self.scrub.setToolTip("Release to view frame")
        )
        scrub.addWidget(self.scrub)
        self.timestamp = self.label("—", "muted")
        scrub.addWidget(self.timestamp)
        self.details = self.label("", "muted")
        self.details.setWordWrap(True)
        rv.addWidget(self.details)
        editorial = QHBoxLayout()
        rv.addLayout(editorial)
        self.role = QComboBox()
        self.role.addItems(["B-roll", "Presentation", "Review"])
        self.role.activated.connect(self.edit_role)
        editorial.addWidget(self.role)
        self.energy = QCheckBox("High energy")
        self.include = QCheckBox("Include")
        self.energy.clicked.connect(self.override_motion)
        self.include.clicked.connect(self.edit_role)
        editorial.addWidget(self.energy)
        editorial.addWidget(self.include)
        editorial.addStretch()
        rv.addSpacing(7)
        rv.addWidget(self.label("Grade preview", "section"))
        self.sdr = QCheckBox("My footage is display-ready SDR · export shot LUTs")
        self.sdr.toggled.connect(self.draw)
        rv.addWidget(self.sdr)
        grade = QHBoxLayout()
        rv.addLayout(grade)
        self.look = QComboBox()
        self.look.addItems(LOOKS)
        self.look.currentIndexChanged.connect(self.draw)
        grade.addWidget(self.look)
        self.strength = QSlider(Qt.Orientation.Horizontal)
        self.strength.setRange(0, 100)
        self.strength.setValue(80)
        self.strength.valueChanged.connect(self.draw)
        grade.addWidget(self.strength)
        self.mix = self.label("80%", "muted")
        grade.addWidget(self.mix)
        self.grade_note = self.label("", "muted")
        rv.addWidget(self.grade_note)
        splitter.addWidget(right)
        splitter.setSizes([520, 610])
        foot = QHBoxLayout()
        layout.addLayout(foot)
        self.status = self.label("Add camera files or drop a folder to begin.", "muted")
        self.status.setWordWrap(True)
        foot.addWidget(self.status, 1)
        self.cancel = self.button("Cancel analysis", self.stop, foot)
        self.lut_button = self.button("Install shot LUTs", self.luts, foot)
        self.lut_button.hide()
        self.bridge = self.button("Install import menu", self.install, foot)
        self.bridge.hide()
        self.cancel.hide()
        self.sync()

    def label(self, text, name):
        v = QLabel(text)
        v.setObjectName(name)
        return v

    def button(self, text, slot, layout, name=""):
        b = QPushButton(text)
        b.setObjectName(name)
        b.clicked.connect(slot)
        layout.addWidget(b)
        return b

    def pick(self):
        paths, _ = QFileDialog.getOpenFileNames(
            self,
            "Add footage",
            "",
            "Video ("
            + " ".join("*" + s for s in sorted(EXTENSIONS))
            + ");;All files (*)",
        )
        self.ingest(paths)

    def pick_folder(self):
        folder = QFileDialog.getExistingDirectory(self, "Choose a footage folder")
        if folder:
            self.ingest([folder])

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        self.ingest(
            [url.toLocalFile() for url in e.mimeData().urls() if url.isLocalFile()]
        )

    def ingest(self, paths):
        if self.worker or self.writer:
            return
        existing = {s.source.path for s in self.shots}
        files = []
        for raw in paths:
            p = Path(raw)
            candidates = sorted(p.rglob("*")) if p.is_dir() else [p]
            for f in candidates:
                if (
                    f.is_file()
                    and f.suffix.lower() in EXTENSIONS
                    and f.resolve() not in existing
                ):
                    files.append(f)
                    existing.add(f.resolve())
        if not files:
            return
        self.worker = Worker(files)
        self.worker.update.connect(self.status.setText)
        self.worker.result.connect(self.received)
        self.worker.finished.connect(self.read_done)
        self.worker.start()
        self.sync()

    def received(self, shots, errors):
        for shot in shots:
            shot.action = shot.energy >= self.cutoff.currentData()
        self.shots.extend(shots)
        self.show_rows()
        self.status.setText(
            f"{len(self.shots)} ranges from {len({s.source.path for s in self.shots})} source files."
        )
        if errors:
            self.status.setText(self.status.text() + "  Skipped: " + " | ".join(errors))
            self.status.setToolTip("\n".join(errors))

    def read_done(self):
        self.worker.deleteLater()
        self.worker = None
        self.sync()
        if self.closing:
            self.close()

    def stop(self):
        if self.worker:
            self.worker.requestInterruption()
            self.status.setText("Stopping after the current frame…")

    def sync(self):
        busy = bool(self.worker or self.writer)
        for b in (
            self.add,
            self.folder,
            self.table,
            self.role,
            self.energy,
            self.include,
            self.look,
            self.sdr,
            self.strength,
            self.filter,
            self.cutoff,
            self.bridge,
            self.lut_button,
        ):
            b.setEnabled(not busy)
        self.publish.setEnabled(bool(self.shots) and not busy)
        self.cancel.setVisible(bool(self.worker))

    def show_rows(self, *_):
        current = self.shot()
        label = self.filter.currentText()
        cutoff = self.cutoff.currentData()
        rows = [
            (i, s)
            for i, s in enumerate(self.shots)
            if label == "All shots"
            or s.role == label
            or (label == "High energy" and s.action)
            or (label == "Subject movement" and s.subject >= cutoff)
            or (label == "Camera movement" and s.camera >= cutoff)
        ]
        with QSignalBlocker(self.table):
            self.table.setRowCount(0)
            self.table.setRowCount(len(rows))
            selected = 0
            for r, (i, s) in enumerate(rows):
                name = f"{s.source.path.name}\n{clock(s.start, s.source.rate)} – {clock(s.end, s.source.rate)}"
                for col, value in enumerate(
                    (
                        name,
                        s.role,
                        str(s.energy) + (" ↑" if s.action else ""),
                        "Yes" if s.enabled else "—",
                    )
                ):
                    item = QTableWidgetItem(value)
                    item.setData(Qt.ItemDataRole.UserRole, i)
                    if col == 1 and s.role == "B-roll":
                        item.setForeground(QColor("#a7edc6"))
                    self.table.setItem(r, col, item)
                self.table.setRowHeight(r, 44)
                if current is s:
                    selected = r
            if rows:
                self.table.setCurrentCell(selected, 0)
        self.row_changed()

    def shot(self):
        item = self.table.item(self.table.currentRow(), 0)
        return self.shots[item.data(Qt.ItemDataRole.UserRole)] if item else None

    def row_changed(self, *_):
        s = self.shot()
        self.picture = s.image if s else None
        if s:
            self.role.setCurrentText(s.role)
            self.energy.setChecked(s.action)
            self.include.setChecked(s.enabled)
            self.caption.setText(s.source.path.name)
            self.scrub.setRange(s.start, s.end - 1)
            self.scrub.setValue(getattr(s, "preview_frame", (s.start + s.end) // 2))
            self.timestamp.setText(clock(self.scrub.value(), s.source.rate))
            self.details.setText(
                f"Visual cue  {s.motif}  ·  Motion {s.energy}/100  ·  Subject {s.subject}/100  ·  Camera {s.camera}/100"
                + ("  ·  VFR: check edit sync" if s.source.vfr else "")
            )
        else:
            self.caption.setText("Shot preview")
            self.details.clear()
        self.draw()

    def change_cutoff(self, *_):
        for s in self.shots:
            if id(s) not in self.manual_motion:
                s.action = s.energy >= self.cutoff.currentData()
        self.show_rows()

    def override_motion(self, *_):
        s = self.shot()
        if s:
            self.manual_motion.add(id(s))
            self.edit_role()

    def edit_role(self, *_):
        s = self.shot()
        if s:
            s.role = self.role.currentText()
            s.action = self.energy.isChecked()
            s.enabled = self.include.isChecked()
            self.show_rows()

    def seek(self):
        s = self.shot()
        if not s:
            return
        try:
            t = float(self.scrub.value() / s.source.rate)
            with av.open(str(s.source.path)) as c:
                v = next(v for v in c.streams.video if not int(v.disposition) & 1024)
                base = v.start_time or 0
                c.seek(base + int(t / float(v.time_base)), stream=v)
                for frame in c.decode(v):
                    if frame.pts is not None and float(
                        (frame.pts - base) * v.time_base
                    ) >= t - 0.5 / float(s.source.rate):
                        from .analysis import picture

                        self.picture = picture(frame)
                        self.timestamp.setText(clock(self.scrub.value(), s.source.rate))
                        self.draw()
                        break
        except Exception as exc:
            self.status.setText(f"Frame preview: {exc}")

    def draw(self, *_):
        if not hasattr(self, "mix"):
            return
        strength = self.strength.value() / 100
        self.mix.setText(f"{self.strength.value()}%")
        s = self.shot()
        if self.picture is None or s is None:
            self.screen.clear()
            self.screen.setText("Add footage or select another filter.")
            self.grade_note.setText("")
            return
        rgb = self.picture
        if self.sdr.isChecked() and not hdr(s.source):
            graded = (
                transform(rgb / 255.0, s.grade, self.look.currentText(), strength) * 255
                + 0.5
            ).astype(np.uint8)
            half = rgb.shape[1] // 2
            rgb = np.concatenate((rgb[:, :half], graded[:, half:]), axis=1)
            rgb[:, half : half + 1] = [169, 238, 200]
            self.grade_note.setText("Original on the left   /   Grade on the right")
        else:
            self.grade_note.setText(
                "HDR or wide gamut · grade skipped"
                if hdr(s.source)
                else "Original · enable SDR grading for a split preview"
            )
        rgb = np.ascontiguousarray(rgb)
        im = QImage(
            rgb.data,
            rgb.shape[1],
            rgb.shape[0],
            rgb.strides[0],
            QImage.Format.Format_RGB888,
        )
        self.screen.setPixmap(
            QPixmap.fromImage(im).scaled(
                self.screen.size(),
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
        )

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if hasattr(self, "screen"):
            self.draw()

    def write(self):
        folder = QFileDialog.getExistingDirectory(
            self, "Choose where to save the Resolve timelines and LUTs"
        )
        if folder:
            self.write_to(folder)

    def write_to(self, folder):
        self.writer = Exporter(
            (
                folder,
                list(self.shots),
                self.look.currentText(),
                self.strength.value() / 100,
                self.sdr.isChecked(),
            )
        )
        self.writer.result.connect(self.written)
        self.writer.finished.connect(self.write_done)
        self.status.setText("Writing timelines and grades…")
        self.writer.start()
        self.sync()

    def written(self, path, error):
        if error:
            self.status.setText(error)
            return
        self.exported = Path(path)
        self.bridge.show()
        self.lut_button.setVisible(any((self.exported / "LUTs").glob("*.cube")))
        self.status.setText(
            f"Saved to {path}. In Resolve choose File → Import → Timeline."
        )
        self.status.setToolTip(path)

    def write_done(self):
        self.writer.deleteLater()
        self.writer = None
        self.sync()
        if self.closing:
            self.close()

    def luts(self):
        folder = QFileDialog.getExistingDirectory(
            self,
            "Choose the folder shown by Resolve → Project Settings → Color Management → Open LUT Folder",
        )
        if folder:
            try:
                path = install_luts(self.exported, folder)
                self.status.setText(
                    f"Installed shot LUTs in {path}. Update Lists in Resolve, then import selects."
                )
            except (OSError, ValueError) as exc:
                self.status.setText(str(exc))

    def install(self):
        try:
            install_bridge(self.exported)
            self.status.setText(
                "Restart Resolve, open a project, then choose Workspace → Scripts → Cutroom - Import Latest."
            )
        except OSError as exc:
            self.status.setText(str(exc))

    def closeEvent(self, e):
        if self.worker or self.writer:
            self.closing = True
            self.stop()
            e.ignore()
        else:
            e.accept()


def main():
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setStyleSheet(STYLE)
    win = Window()
    win.show()
    if sys.argv[1:]:
        win.ingest(sys.argv[1:])
    return app.exec()
