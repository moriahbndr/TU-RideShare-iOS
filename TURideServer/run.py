#!/usr/bin/env python3
"""
Bootstrapper for the TURServer control panel with a simple loading splash.

Responsibilities:
- Verify/install Python dependencies required by the control panel (osmnx and friends).
- Ensure the Baltimore road graph is cached locally for road-following simulations.
- Launch the PyQt control panel once setup completes.
"""

import importlib.util
import subprocess
import sys
import time
from pathlib import Path
from typing import Optional

from PyQt5 import QtCore, QtGui, QtWidgets

# Ensure Qt WebEngine shares GL context early (pre-QApplication)
QtCore.QCoreApplication.setAttribute(QtCore.Qt.AA_ShareOpenGLContexts, True)

ROOT = Path(__file__).resolve().parent
TOOLS_DIR = ROOT / "tools"
GRAPH_PATH = TOOLS_DIR / "data" / "baltimore_drive.graphml"


def _status(splash: QtWidgets.QSplashScreen, message: str) -> None:
    splash.showMessage(message, QtCore.Qt.AlignLeft | QtCore.Qt.AlignBottom, QtCore.Qt.white)
    QtWidgets.QApplication.processEvents()


def ensure_package(module: str, splash: Optional[QtWidgets.QSplashScreen] = None, pip_name: Optional[str] = None) -> None:
    """Install pip_name if module cannot be imported."""
    if importlib.util.find_spec(module) is not None:
        return
    name = pip_name or module
    if splash is not None:
        _status(splash, f"Installing {name}…")
    subprocess.check_call([sys.executable, "-m", "pip", "install", name])


def reinstall_package(name: str, splash: Optional[QtWidgets.QSplashScreen] = None) -> None:
    if splash is not None:
        _status(splash, f"Repairing {name}…")
    subprocess.check_call([sys.executable, "-m", "pip", "install", "--upgrade", "--force-reinstall", name])


class SetupWorker(QtCore.QObject):
    status = QtCore.pyqtSignal(str)
    progress = QtCore.pyqtSignal(int, int, float)  # done, total, elapsed seconds
    finished = QtCore.pyqtSignal(bool, str)

    def __init__(self) -> None:
        super().__init__()
        self.steps = [
            ("pandas_config", {"pip_name": "pandas-config"}),
            ("pandas", {}),
            ("requests", {}),
            ("sklearn", {"pip_name": "scikit-learn"}),
            ("PyQtWebEngine", {"pip_name": "PyQtWebEngine"}),
            ("osmnx", {}),
            ("geopandas", {}),
            ("pyproj", {}),
            ("pyogrio", {}),
            ("shapely", {}),
        ]

    def run(self) -> None:
        start = time.monotonic()
        try:
            for idx, (mod, opts) in enumerate(self.steps, start=1):
                self.progress.emit(idx - 1, len(self.steps) + 1, time.monotonic() - start)
                self.status.emit(f"Checking {opts.get('pip_name', mod)}...")
                ensure_package(mod, None, pip_name=opts.get("pip_name"))
            self.progress.emit(len(self.steps), len(self.steps) + 1, time.monotonic() - start)
            self.status.emit("Preparing road graph...")
            self.ensure_graph()
            self.progress.emit(len(self.steps) + 1, len(self.steps) + 1, time.monotonic() - start)
            self.finished.emit(True, "")
        except Exception as exc:  # pylint: disable=broad-except
            self.finished.emit(False, str(exc))

    def ensure_graph(self) -> None:
        try:
            import osmnx as ox  # type: ignore
        except ModuleNotFoundError as exc:
            if exc.name and exc.name.startswith("pandas"):
                reinstall_package("pandas", None)
                import importlib

                importlib.invalidate_caches()
                import osmnx as ox  # type: ignore
            else:
                raise

        GRAPH_PATH.parent.mkdir(parents=True, exist_ok=True)
        if GRAPH_PATH.exists():
            self.status.emit(f"Loading road graph from {GRAPH_PATH.name}...")
            ox.load_graphml(GRAPH_PATH)
            return
        self.status.emit("Downloading Baltimore County road graph (this may take a minute)...")
        graph = ox.graph_from_place("Baltimore County, Maryland, USA", network_type="drive")
        ox.save_graphml(graph, GRAPH_PATH)
        self.status.emit(f"Saved road graph to {GRAPH_PATH.name}")


def main() -> None:
    app = QtWidgets.QApplication(sys.argv)
    icon_path = ROOT / "images" / "TURServer_ICON.png"
    if icon_path.exists():
        app.setWindowIcon(QtGui.QIcon(str(icon_path)))
    base_pix = QtGui.QPixmap(520, 240)
    base_pix.fill(QtGui.QColor("#111"))
    logo_path = ROOT / "images" / "TURServer_LOGO2k.png"
    if logo_path.exists():
        logo = QtGui.QPixmap(str(logo_path)).scaled(
            base_pix.width() - 40,
            base_pix.height() - 40,
            QtCore.Qt.KeepAspectRatio,
            QtCore.Qt.SmoothTransformation,
        )
        painter = QtGui.QPainter(base_pix)
        painter.setCompositionMode(QtGui.QPainter.CompositionMode_SourceOver)
        x = (base_pix.width() - logo.width()) // 2
        y = (base_pix.height() - logo.height()) // 2
        painter.drawPixmap(x, y, logo)
        painter.end()
    splash = QtWidgets.QSplashScreen(base_pix)
    splash.setAttribute(QtCore.Qt.WA_TranslucentBackground, True)
    splash.setFont(QtGui.QFont("Menlo", 12))
    splash.show()

    # Progress bar overlay on splash
    status_log = QtWidgets.QTextEdit(splash)
    status_log.setReadOnly(True)
    status_log.setLineWrapMode(QtWidgets.QTextEdit.NoWrap)
    status_log.setStyleSheet(
        """
        QTextEdit {
            background: rgba(0,0,0,0.25);
            color: #f5c542;
            border: 1px solid #3a2d14;
        }
        """
    )
    status_log.setGeometry(10, base_pix.height() - 92, base_pix.width() - 20, 64)

    # Worker thread for setup so UI does not block.
    worker = SetupWorker()
    thread = QtCore.QThread()
    worker.moveToThread(thread)

    progress_bar = QtWidgets.QProgressBar(splash)
    progress_bar.setGeometry(0, base_pix.height() - 22, base_pix.width(), 22)
    progress_bar.setRange(0, len(worker.steps) + 1)
    progress_bar.setStyleSheet(
        """
        QProgressBar {
            border: 0px;
            background: transparent;
            color: #f5c542;
            text-align: center;
        }
        QProgressBar::chunk {
            background-color: #f5c542;
            margin: 0px;
        }
        """
    )
    glow = QtWidgets.QGraphicsDropShadowEffect()
    glow.setBlurRadius(18)
    glow.setColor(QtGui.QColor("#f5c542"))
    glow.setOffset(0, 0)
    progress_bar.setGraphicsEffect(glow)
    progress_bar.show()

    last_status = {"msg": "Checking dependencies…"}

    def on_status(msg: str) -> None:
        last_status["msg"] = msg
        progress_bar.setFormat(msg)
        _status(splash, msg)
        # append to log (keep last ~6 lines)
        status_log.append(msg)
        doc = status_log.document()
        if doc.blockCount() > 6:
            cursor = status_log.textCursor()
            cursor.movePosition(QtGui.QTextCursor.Start)
            cursor.movePosition(QtGui.QTextCursor.NextBlock)
            cursor.select(QtGui.QTextCursor.LineUnderCursor)
            cursor.removeSelectedText()
            cursor.deleteChar()

    def fmt_eta(seconds: float) -> str:
        minutes = int(seconds // 60)
        secs = int(seconds % 60)
        return f"{minutes:02d}:{secs:02d}"

    def on_progress(done: int, total: int, elapsed: float) -> None:
        if total <= 0:
            progress_bar.setRange(0, 0)
            return
        progress_bar.setRange(0, total)
        progress_bar.setValue(done)
        if done > 0:
            remaining = max(0, total - done)
            eta = fmt_eta(elapsed * remaining / max(done, 1))
            progress_bar.setFormat(f"{last_status['msg']} • ETA {eta}")
        else:
            progress_bar.setFormat(f"{last_status['msg']} • estimating…")

    success = {"ok": False}

    def on_finished(ok: bool, err: str) -> None:
        success["ok"] = ok
        thread.quit()
        if not ok:
            QtWidgets.QMessageBox.critical(None, "Setup failed", f"Dependency setup failed:\n{err}")
            QtWidgets.QApplication.quit()

    worker.status.connect(on_status)
    worker.progress.connect(on_progress)
    worker.finished.connect(on_finished)
    thread.started.connect(worker.run)
    progress_bar.setRange(0, len(worker.steps) + 1)
    progress_bar.setValue(0)
    thread.start()

    # Wait for worker to finish while keeping UI responsive.
    loop = QtCore.QEventLoop()

    def stop_loop() -> None:
        loop.quit()

    worker.finished.connect(stop_loop)
    thread.finished.connect(stop_loop)
    loop.exec_()
    thread.wait()

    if thread.isRunning():
        QtWidgets.QApplication.quit()
        sys.exit(1)

    if not success["ok"]:
        sys.exit(1)

    from tools import tur_control_panel

    _status(splash, "Launching control panel…")
    args = tur_control_panel.parse_args()
    panel = tur_control_panel.ControlPanel(args)
    splash.finish(panel)
    panel.show()
    sys.exit(app.exec_())


if __name__ == "__main__":
    main()
