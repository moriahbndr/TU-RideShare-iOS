#!/usr/bin/env python3
"""
PyQt5 control panel for TURServer.

Features:
  * Start / stop `npm start` in the server directory.
  * Auto-refresh `/health` and `/users` every N seconds (default 30).
  * Manual health / user-health requests.
  * Live log pane that combines server stdout and panel actions.
"""

import argparse
import json
import queue
import subprocess
import threading
import time
from collections import deque
from pathlib import Path
from typing import Any, Dict, List, Optional
from urllib import error, request

from PyQt5 import QtCore, QtWidgets

DEFAULT_SERVER_DIR = Path(__file__).resolve().parent.parent


def fetch_json(base_url: str, path: str) -> Any:
    url = base_url.rstrip("/") + path
    req = request.Request(
        url,
        headers={"Accept": "application/json"},
        method="GET",
    )
    with request.urlopen(req, timeout=6) as resp:
        payload = resp.read()
    return json.loads(payload.decode("utf-8")) if payload else {}


def post_json(base_url: str, path: str, payload: Dict[str, Any]) -> Any:
    url = base_url.rstrip("/") + path
    data = json.dumps(payload).encode("utf-8")
    req = request.Request(
        url,
        data=data,
        headers={
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
        method="POST",
    )
    with request.urlopen(req, timeout=6) as resp:
        body = resp.read()
    return json.loads(body.decode("utf-8")) if body else {}


class ServerController:
    def __init__(self, server_dir: Path, log_callback):
        self.server_dir = server_dir
        self._proc: Optional[subprocess.Popen[str]] = None
        self._pump_thread: Optional[threading.Thread] = None
        self._lock = threading.Lock()
        self._log = log_callback

    def start(self) -> None:
        with self._lock:
            if self.is_running:
                self._log("Server already running.")
                return

            self._log("Starting server with `npm start`...")
            self._proc = subprocess.Popen(
                ["npm", "start"],
                cwd=str(self.server_dir),
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                bufsize=1,
            )
            self._pump_thread = threading.Thread(
                target=self._pump_output, daemon=True
            )
            self._pump_thread.start()
            self._log(f"Server launched (pid {self._proc.pid}).")

    def _pump_output(self) -> None:
        proc = self._proc
        if not proc or not proc.stdout:
            return
        for line in proc.stdout:
            self._log(f"[server] {line.rstrip()}")
        code = proc.wait()
        self._log(f"Server process exited with code {code}.")
        with self._lock:
            self._proc = None

    def stop(self) -> None:
        with self._lock:
            if not self.is_running:
                self._log("Server is not running.")
                self._proc = None
                return

            self._log("Stopping server...")
            assert self._proc
            self._proc.terminate()
            try:
                self._proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self._log("Graceful stop timed out; killing server.")
                self._proc.kill()
                self._proc.wait()
            finally:
                self._proc = None

    @property
    def is_running(self) -> bool:
        return self._proc is not None and self._proc.poll() is None

    def ensure_stopped(self) -> None:
        if self.is_running:
            self.stop()


class ControlPanel(QtWidgets.QMainWindow):
    def __init__(self, args):
        super().__init__()
        self.setWindowTitle("TURServer Control Panel")
        self.resize(1024, 700)

        self.base_url = args.base_url.rstrip("/")
        self.refresh_seconds = max(args.refresh, 1)
        self.server_dir = args.server_dir

        self.log_queue: "queue.Queue[str]" = queue.Queue()
        self.event_queue: "queue.Queue[tuple]" = queue.Queue()
        self.log_lines: "deque[str]" = deque(maxlen=400)
        self.health_payload: Optional[Dict[str, Any]] = None
        self.health_error: Optional[str] = None
        self.users_payload: List[Dict[str, Any]] = []
        self.users_error: Optional[str] = None
        self.validations_payload: List[Dict[str, Any]] = []
        self.validations_error: Optional[str] = None

        self.controller = ServerController(
            self.server_dir, log_callback=self.queue_log
        )

        self._build_ui()
        self._wire_timers()

    # UI BUILDING ---------------------------------------------------------

    def _build_ui(self) -> None:
        central = QtWidgets.QWidget(self)
        layout = QtWidgets.QVBoxLayout(central)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(10)

        # Config row
        config_row = QtWidgets.QHBoxLayout()
        config_row.addWidget(QtWidgets.QLabel("Base URL:"))
        self.base_edit = QtWidgets.QLineEdit(self.base_url)
        config_row.addWidget(self.base_edit, 2)

        config_row.addWidget(QtWidgets.QLabel("Refresh (s):"))
        self.refresh_spin = QtWidgets.QSpinBox()
        self.refresh_spin.setRange(1, 300)
        self.refresh_spin.setValue(self.refresh_seconds)
        config_row.addWidget(self.refresh_spin)

        self.start_btn = QtWidgets.QPushButton("Start Server")
        self.start_btn.clicked.connect(self._start_server)
        config_row.addWidget(self.start_btn)
        self.stop_btn = QtWidgets.QPushButton("Stop Server")
        self.stop_btn.clicked.connect(self._stop_server)
        self.stop_btn.setEnabled(False)
        config_row.addWidget(self.stop_btn)
        layout.addLayout(config_row)

        # Status labels
        self.server_status = QtWidgets.QLabel("Server: stopped")
        self.server_status.setStyleSheet("font-weight: bold;")
        self.health_status = QtWidgets.QLabel("Health: —")
        self.users_status = QtWidgets.QLabel("Users: —")
        layout.addWidget(self.server_status)
        layout.addWidget(self.health_status)
        layout.addWidget(self.users_status)

        # Action buttons
        action_row = QtWidgets.QHBoxLayout()
        self.health_btn = QtWidgets.QPushButton("Curl /health")
        self.health_btn.clicked.connect(lambda: self._refresh_health("manual"))
        action_row.addWidget(self.health_btn)
        self.users_btn = QtWidgets.QPushButton("Refresh /users")
        self.users_btn.clicked.connect(lambda: self._refresh_users("manual"))
        action_row.addWidget(self.users_btn)
        self.verified_checkbox = QtWidgets.QCheckBox("Only verified")
        self.sharing_checkbox = QtWidgets.QCheckBox("Only sharing")
        action_row.addWidget(self.verified_checkbox)
        action_row.addWidget(self.sharing_checkbox)
        action_row.addSpacing(10)
        action_row.addWidget(QtWidgets.QLabel("User id:"))
        self.user_id_edit = QtWidgets.QLineEdit()
        self.user_id_edit.setFixedWidth(80)
        action_row.addWidget(self.user_id_edit)
        self.user_health_btn = QtWidgets.QPushButton("Curl user health")
        self.user_health_btn.clicked.connect(self._user_health)
        action_row.addWidget(self.user_health_btn)
        action_row.addStretch()
        layout.addLayout(action_row)

        # Validation queue
        validation_group = QtWidgets.QGroupBox("Validation Queue")
        validation_layout = QtWidgets.QVBoxLayout(validation_group)
        controls_row = QtWidgets.QHBoxLayout()
        controls_row.addWidget(QtWidgets.QLabel("Status filter:"))
        self.validation_status_combo = QtWidgets.QComboBox()
        self.validation_status_combo.addItem("Pending", "pending")
        self.validation_status_combo.addItem("Approved", "approved")
        self.validation_status_combo.addItem("Rejected", "rejected")
        self.validation_status_combo.addItem("All", "all")
        self.validation_status_combo.setCurrentIndex(0)
        self.validation_status_combo.currentIndexChanged.connect(
            lambda _=None: self._refresh_validations("manual")
        )
        controls_row.addWidget(self.validation_status_combo)
        self.validation_refresh_btn = QtWidgets.QPushButton("Refresh validations")
        self.validation_refresh_btn.clicked.connect(
            lambda: self._refresh_validations("manual")
        )
        controls_row.addWidget(self.validation_refresh_btn)
        controls_row.addStretch()
        validation_layout.addLayout(controls_row)

        self.validation_status = QtWidgets.QLabel("Validations: —")
        validation_layout.addWidget(self.validation_status)

        self.validation_table = QtWidgets.QTableWidget()
        self.validation_table.setColumnCount(5)
        self.validation_table.setHorizontalHeaderLabels(
            ["TU Id", "Status", "Submitted", "Completed", "Image"]
        )
        v_header = self.validation_table.horizontalHeader()
        v_header.setSectionResizeMode(QtWidgets.QHeaderView.Stretch)
        self.validation_table.setMinimumHeight(160)
        validation_layout.addWidget(self.validation_table)

        decision_row = QtWidgets.QHBoxLayout()
        self.validation_approve_btn = QtWidgets.QPushButton("Approve")
        self.validation_approve_btn.clicked.connect(
            lambda: self._decide_validation(True)
        )
        decision_row.addWidget(self.validation_approve_btn)
        self.validation_reject_btn = QtWidgets.QPushButton("Reject")
        self.validation_reject_btn.clicked.connect(
            lambda: self._decide_validation(False)
        )
        decision_row.addWidget(self.validation_reject_btn)
        decision_row.addStretch()
        validation_layout.addLayout(decision_row)
        layout.addWidget(validation_group)

        # Users table
        self.user_table = QtWidgets.QTableWidget()
        self.user_table.setColumnCount(7)
        self.user_table.setHorizontalHeaderLabels(
            ["ID", "TU Id", "Name", "Sharing", "Verified", "Latitude", "Longitude"]
        )
        header = self.user_table.horizontalHeader()
        header.setSectionResizeMode(QtWidgets.QHeaderView.Stretch)
        self.user_table.setMinimumHeight(250)
        layout.addWidget(self.user_table, 4)

        # Logs
        log_label = QtWidgets.QLabel("Logs")
        log_label.setStyleSheet("font-weight: bold;")
        layout.addWidget(log_label)
        self.log_output = QtWidgets.QPlainTextEdit()
        self.log_output.setReadOnly(True)
        self.log_output.setMinimumHeight(180)
        layout.addWidget(self.log_output, 2)

        self.setCentralWidget(central)

    def _wire_timers(self) -> None:
        self.refresh_timer = QtCore.QTimer(self)
        self.refresh_timer.setInterval(self.refresh_seconds * 1000)
        self.refresh_timer.timeout.connect(lambda: self._refresh_health("auto"))
        self.refresh_timer.timeout.connect(lambda: self._refresh_users("auto"))
        self.refresh_timer.timeout.connect(lambda: self._refresh_validations("auto"))
        self.refresh_timer.start()

        self.queue_timer = QtCore.QTimer(self)
        self.queue_timer.setInterval(200)
        self.queue_timer.timeout.connect(self._process_queues)
        self.queue_timer.start()

        self.status_timer = QtCore.QTimer(self)
        self.status_timer.setInterval(1000)
        self.status_timer.timeout.connect(self._sync_server_status)
        self.status_timer.start()

        self.refresh_spin.valueChanged.connect(self._update_refresh_interval)

        # Kick off initial fetch
        QtCore.QTimer.singleShot(100, lambda: self._refresh_health("manual"))
        QtCore.QTimer.singleShot(100, lambda: self._refresh_users("manual"))
        QtCore.QTimer.singleShot(100, lambda: self._refresh_validations("manual"))

    # SERVER COMMANDS -----------------------------------------------------

    def _start_server(self) -> None:
        self.controller.start()

    def _stop_server(self) -> None:
        self.controller.stop()

    # REFRESH HANDLERS ----------------------------------------------------

    def _refresh_health(self, source: str) -> None:
        base = self._get_base_url()

        def task():
            try:
                payload = fetch_json(base, "/health")
                self.event_queue.put(("health", payload))
                if source != "auto":
                    self.queue_log(f"/health OK: {payload}")
            except error.URLError as exc:
                self.event_queue.put(("health_error", f"Connection error: {exc.reason}"))
                if source != "auto":
                    self.queue_log(f"/health failed: {exc}")
            except Exception as exc:  # pylint: disable=broad-except
                self.event_queue.put(("health_error", str(exc)))
                if source != "auto":
                    self.queue_log(f"/health failed: {exc}")

        threading.Thread(target=task, daemon=True).start()

    def _refresh_users(self, source: str) -> None:
        base = self._get_base_url()
        params = []
        if self.verified_checkbox.isChecked():
            params.append("verified=true")
        if self.sharing_checkbox.isChecked():
            params.append("isSharing=true")
        url_suffix = "/users"
        if params:
            url_suffix += "?" + "&".join(params)

        def task():
            try:
                data = fetch_json(base, url_suffix)
                if not isinstance(data, list):
                    raise ValueError("Expected a JSON array.")
                self.event_queue.put(("users", data))
                if source != "auto":
                    self.queue_log(f"/users returned {len(data)} entries.")
            except error.URLError as exc:
                self.event_queue.put(("users_error", f"Connection error: {exc.reason}"))
                if source != "auto":
                    self.queue_log(f"/users failed: {exc}")
            except Exception as exc:  # pylint: disable=broad-except
                self.event_queue.put(("users_error", str(exc)))
                if source != "auto":
                    self.queue_log(f"/users failed: {exc}")

        threading.Thread(target=task, daemon=True).start()

    def _refresh_validations(self, source: str) -> None:
        base = self._get_base_url()
        status = self.validation_status_combo.currentData()
        path = "/validations"
        if status and status != "all":
            path += f"?status={status}"

        def task():
            try:
                data = fetch_json(base, path)
                if not isinstance(data, list):
                    raise ValueError("Expected a JSON array.")
                self.event_queue.put(("validations", data))
                if source != "auto":
                    self.queue_log(f"/validations returned {len(data)} records.")
            except error.URLError as exc:
                self.event_queue.put(
                    ("validations_error", f"Connection error: {exc.reason}")
                )
                if source != "auto":
                    self.queue_log(f"/validations failed: {exc}")
            except Exception as exc:  # pylint: disable=broad-except
                self.event_queue.put(("validations_error", str(exc)))
                if source != "auto":
                    self.queue_log(f"/validations failed: {exc}")

        threading.Thread(target=task, daemon=True).start()

    def _user_health(self) -> None:
        user_id = self.user_id_edit.text().strip()
        if not user_id:
            QtWidgets.QMessageBox.warning(self, "User health", "Enter a user ID first.")
            return
        base = self._get_base_url()

        def task():
            try:
                payload = fetch_json(base, f"/users/{user_id}/health")
                self.queue_log(f"/users/{user_id}/health: {payload}")
            except Exception as exc:  # pylint: disable=broad-except
                self.queue_log(f"/users/{user_id}/health failed: {exc}")

        threading.Thread(target=task, daemon=True).start()

    def _selected_validation_tu_id(self) -> Optional[str]:
        row = self.validation_table.currentRow()
        if row < 0 or row >= len(self.validations_payload):
            return None
        return str(self.validations_payload[row].get("tuId") or "")

    def _decide_validation(self, verified: bool) -> None:
        tu_id = self._selected_validation_tu_id()
        if not tu_id:
            QtWidgets.QMessageBox.warning(
                self, "Validation", "Select a validation entry first."
            )
            return

        base = self._get_base_url()

        def task():
            try:
                post_json(base, f"/validations/{tu_id}/decision", {"verified": verified})
                self.queue_log(
                    f"Validation {tu_id} -> {'approved' if verified else 'rejected'}"
                )
                self.event_queue.put(("validation_refresh", None))
                self.event_queue.put(("users_refresh", None))
            except error.URLError as exc:
                self.queue_log(f"/validations/{tu_id}/decision failed: {exc}")
            except Exception as exc:  # pylint: disable=broad-except
                self.queue_log(f"/validations/{tu_id}/decision failed: {exc}")

        threading.Thread(target=task, daemon=True).start()

    # HELPERS -------------------------------------------------------------

    def _get_base_url(self) -> str:
        raw = self.base_edit.text().strip()
        if not raw:
            return "http://localhost:3000"
        if not raw.startswith("http://") and not raw.startswith("https://"):
            raw = "http://" + raw
        return raw.rstrip("/")

    def _update_refresh_interval(self, value: int) -> None:
        self.refresh_timer.setInterval(max(value, 1) * 1000)

    def queue_log(self, message: str) -> None:
        timestamp = time.strftime("%H:%M:%S")
        self.log_queue.put(f"[{timestamp}] {message}")

    def _sync_server_status(self) -> None:
        running = self.controller.is_running
        self.server_status.setText("Server: running" if running else "Server: stopped")
        self.start_btn.setEnabled(not running)
        self.stop_btn.setEnabled(running)

    def _process_queues(self) -> None:
        while True:
            try:
                line = self.log_queue.get_nowait()
            except queue.Empty:
                break
            self.log_lines.append(line)
        if self.log_lines:
            self.log_output.setPlainText("\n".join(self.log_lines))
            self.log_output.verticalScrollBar().setValue(
                self.log_output.verticalScrollBar().maximum()
            )

        update_health = False
        update_users = False
        update_validations = False
        while True:
            try:
                event = self.event_queue.get_nowait()
            except queue.Empty:
                break
            kind, payload = event
            if kind == "health":
                self.health_payload = payload
                self.health_error = None
                update_health = True
            elif kind == "health_error":
                self.health_payload = None
                self.health_error = payload
                update_health = True
            elif kind == "users":
                self.users_payload = payload
                self.users_error = None
                update_users = True
            elif kind == "users_error":
                self.users_error = payload
                update_users = True
            elif kind == "validations":
                self.validations_payload = payload
                self.validations_error = None
                update_validations = True
            elif kind == "validations_error":
                self.validations_error = payload
                self.validations_payload = []
                update_validations = True
            elif kind == "validation_refresh":
                self._refresh_validations("manual")
            elif kind == "users_refresh":
                self._refresh_users("manual")

        if update_health:
            self._update_health_label()
        if update_users:
            self._update_users_view()
        if update_validations:
            self._update_validations_view()

    def _update_health_label(self) -> None:
        if self.health_payload:
            uptime = self.health_payload.get("uptimeSeconds")
            user_count = self.health_payload.get("userCount")
            line = "Health: OK"
            if isinstance(uptime, (int, float)):
                line += f" (uptime {uptime:.1f}s)"
            if isinstance(user_count, int):
                line += f", users {user_count}"
            self.health_status.setText(line)
        elif self.health_error:
            self.health_status.setText(f"Health error: {self.health_error}")
        else:
            self.health_status.setText("Health: —")

    def _update_users_view(self) -> None:
        if self.users_error:
            self.users_status.setText(f"Users error: {self.users_error}")
            self.user_table.setRowCount(0)
            return

        self.users_status.setText(f"Users: {len(self.users_payload)} records")
        self.user_table.setRowCount(len(self.users_payload))
        for row, user in enumerate(self.users_payload):
            full_name = f"{user.get('fName', '')} {user.get('lName', '')}".strip()
            location = user.get("location") or {}
            data = [
                str(user.get("id", "")),
                str(user.get("tuId", "")),
                full_name,
                "Yes" if user.get("isSharing") else "No",
                "Yes" if user.get("verified") else "No",
                str(location.get("latitude", "")),
                str(location.get("longitude", "")),
            ]
            for col, value in enumerate(data):
                item = QtWidgets.QTableWidgetItem(value)
                self.user_table.setItem(row, col, item)

    def _update_validations_view(self) -> None:
        if self.validations_error:
            self.validation_status.setText(
                f"Validations error: {self.validations_error}"
            )
            self.validation_table.setRowCount(0)
            return

        self.validation_status.setText(
            f"Validations: {len(self.validations_payload)} records"
        )
        self.validation_table.setRowCount(len(self.validations_payload))
        for row, record in enumerate(self.validations_payload):
            data = [
                str(record.get("tuId", "")),
                str(record.get("status", "")),
                record.get("submittedAt", ""),
                record.get("completedAt", ""),
                record.get("imageUrl", ""),
            ]
            for col, value in enumerate(data):
                item = QtWidgets.QTableWidgetItem(value or "")
                self.validation_table.setItem(row, col, item)

    def closeEvent(self, event):  # type: ignore[override]
        self.controller.ensure_stopped()
        event.accept()


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="PyQt control panel for TURServer.")
    parser.add_argument(
        "--base-url",
        default="http://localhost:3000",
        help="Base URL for TURServer (default: %(default)s).",
    )
    parser.add_argument(
        "--refresh",
        type=int,
        default=30,
        help="Auto-refresh interval in seconds (default: %(default)s).",
    )
    parser.add_argument(
        "--server-dir",
        type=Path,
        default=DEFAULT_SERVER_DIR,
        help="Directory containing package.json/server.js (default: repo root).",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    if not args.server_dir.exists():
        raise SystemExit(f"Server directory {args.server_dir} does not exist.")
    app = QtWidgets.QApplication([])
    panel = ControlPanel(args)
    panel.show()
    app.exec_()


if __name__ == "__main__":
    main()
