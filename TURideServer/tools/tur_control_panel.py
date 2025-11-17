#!/usr/bin/env python3
"""
PyQt5 control panel for managing TURServer during local development.

Features:
  * Start/stop `npm start` in this repo and monitor `/health`, `/users`, `/validations`.
  * Add/validate/delete users, submit mock validation requests, and test /login.
  * Generate batches of mock Baltimore riders to stress-test clients.
  * Stream TURServer's `/logs` endpoint with auto-refresh.
  * View control panel activity logs for quick troubleshooting.
"""

import argparse
import json
import os
import queue
import random
import threading
import time
import subprocess
from collections import deque
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from urllib import error, request

from PyQt5 import QtCore, QtGui, QtWidgets

MIN_REFRESH_SECONDS = 1 / 20  # 50ms, i.e., 20 Hz minimum
PREFS_FILE = Path.home() / ".tur_control_panel.json"
DEFAULT_LOG_REFRESH_SECONDS = 5.0
DEFAULT_SERVER_DIR = Path(__file__).resolve().parent.parent
BALTIMORE_LAT_RANGE = (39.20, 39.38)
BALTIMORE_LON_RANGE = (-76.75, -76.45)
FIRST_NAMES = ["Grace", "Katherine", "Virginia", "Thurgood", "Billie", "Bobby", "Jal"]
LAST_NAMES = ["Hopper", "Johnson", "Hall", "Marshall", "Holiday", "Bobby", "Irani"]
SERVER_LOG_LIMIT = 400


class ServerController:
    def __init__(self, server_dir: Path, log_callback):
        self.server_dir = server_dir
        self._log = log_callback
        self._proc: Optional[subprocess.Popen[str]] = None
        self._pump_thread: Optional[threading.Thread] = None
        self._lock = threading.Lock()

    @property
    def is_running(self) -> bool:
        return self._proc is not None and self._proc.poll() is None

    def start(self, port: int) -> None:
        with self._lock:
            if self.is_running:
                self._log("Local server already running.")
                return
            if not self.server_dir.exists():
                self._log(f"Server directory {self.server_dir} does not exist.")
                return
            env = os.environ.copy()
            env["PORT"] = str(port)
            self._log(f"Starting local server on port {port}...")
            try:
                self._proc = subprocess.Popen(
                    ["npm", "start"],
                    cwd=str(self.server_dir),
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                    bufsize=1,
                    env=env,
                )
            except Exception as exc:  # pylint: disable=broad-except
                self._log(f"Failed to start local server: {exc}")
                self._proc = None
                return
            self._pump_thread = threading.Thread(target=self._pump_output, daemon=True)
            self._pump_thread.start()

    def _pump_output(self) -> None:
        proc = self._proc
        if not proc or not proc.stdout:
            return
        for line in proc.stdout:
            self._log(f"[local] {line.rstrip()}")
        code = proc.wait()
        self._log(f"Local server exited with code {code}.")
        with self._lock:
            self._proc = None

    def stop(self) -> None:
        with self._lock:
            if not self.is_running:
                self._proc = None
                return
            assert self._proc
            self._log("Stopping local server...")
            self._proc.terminate()
            try:
                self._proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self._log("Local server did not exit; killing.")
                self._proc.kill()
                self._proc.wait()
            finally:
                self._proc = None

    def ensure_stopped(self) -> None:
        if self.is_running:
            self.stop()


def fetch_json(
    base_url: str, path: str, headers: Optional[Dict[str, str]] = None
) -> Any:
    url = base_url.rstrip("/") + path
    req_headers = {"Accept": "application/json"}
    if headers:
        req_headers.update(headers)
    req = request.Request(
        url,
        headers=req_headers,
        method="GET",
    )
    with request.urlopen(req, timeout=6) as resp:
        payload = resp.read()
    return json.loads(payload.decode("utf-8")) if payload else {}


def post_json(
    base_url: str,
    path: str,
    payload: Dict[str, Any],
    headers: Optional[Dict[str, str]] = None,
) -> Any:
    url = base_url.rstrip("/") + path
    data = json.dumps(payload).encode("utf-8")
    req_headers = {
        "Content-Type": "application/json",
        "Accept": "application/json",
    }
    if headers:
        req_headers.update(headers)
    req = request.Request(
        url,
        data=data,
        headers=req_headers,
        method="POST",
    )
    with request.urlopen(req, timeout=6) as resp:
        body = resp.read()
    return json.loads(body.decode("utf-8")) if body else {}


def send_request(
    base_url: str,
    path: str,
    method: str,
    headers: Optional[Dict[str, str]] = None,
    data: Optional[bytes] = None,
) -> None:
    url = base_url.rstrip("/") + path
    req_headers = headers or {}
    req = request.Request(url, headers=req_headers, data=data, method=method)
    with request.urlopen(req, timeout=6):
        return


class CollapsibleSection(QtWidgets.QWidget):
    def __init__(self, title: str, expanded: bool = True, parent: Optional[QtWidgets.QWidget] = None):
        super().__init__(parent)
        self._toggle = QtWidgets.QToolButton(text=title, checkable=True, checked=expanded)
        self._toggle.setToolButtonStyle(QtCore.Qt.ToolButtonTextBesideIcon)
        self._toggle.setArrowType(
            QtCore.Qt.DownArrow if expanded else QtCore.Qt.RightArrow
        )
        self._toggle.setStyleSheet("QToolButton { border: none; font-weight: bold; }")
        self._toggle.clicked.connect(self._on_toggled)

        self._content = QtWidgets.QFrame()
        self._content.setFrameShape(QtWidgets.QFrame.NoFrame)
        self._content.setVisible(expanded)

        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(2)
        layout.addWidget(self._toggle)
        layout.addWidget(self._content)

    def setContentLayout(self, layout: QtWidgets.QLayout) -> None:
        self._content.setLayout(layout)

    def _on_toggled(self, checked: bool) -> None:
        self._content.setVisible(checked)
        self._toggle.setArrowType(
            QtCore.Qt.DownArrow if checked else QtCore.Qt.RightArrow
        )


class ControlPanel(QtWidgets.QMainWindow):
    def __init__(self, args):
        super().__init__()
        self.setWindowTitle("TURServer Control Panel")
        self.resize(1024, 700)

        self.refresh_seconds = max(float(args.refresh), MIN_REFRESH_SECONDS)
        self.auto_refresh_enabled = False
        self.server_dir = Path(args.server_dir).resolve()
        self.local_port = int(args.local_port)
        self.log_refresh_seconds = max(float(args.log_refresh), 0.5)
        self.auto_log_refresh = True

        self.log_queue: "queue.Queue[str]" = queue.Queue()
        self.event_queue: "queue.Queue[tuple]" = queue.Queue()
        self.log_lines: "deque[str]" = deque(maxlen=400)
        self.log_paused = False
        self.paused_log_buffer: List[str] = []
        self.health_payload: Optional[Dict[str, Any]] = None
        self.health_error: Optional[str] = None
        self.users_payload: List[Dict[str, Any]] = []
        self.users_error: Optional[str] = None
        self.validations_payload: List[Dict[str, Any]] = []
        self.validations_error: Optional[str] = None
        self.server_logs_payload: List[Dict[str, Any]] = []
        self.server_logs_error: Optional[str] = None
        self.messages_payload: List[Dict[str, Any]] = []
        self.messages_error: Optional[str] = None
        self.current_message_pair: Tuple[Optional[int], Optional[int]] = (None, None)
        self.simulation_running = False
        self.simulation_thread: Optional[threading.Thread] = None
        self.simulation_stop = threading.Event()
        self.simulated_positions: Dict[int, Dict[str, Any]] = {}
        self.persistence_state: Optional[Dict[str, Any]] = None
        self.persistence_error: Optional[str] = None

        self.controller = ServerController(self.server_dir, self.queue_log)

        self._load_preferences()

        self._build_ui()
        self._wire_timers()

    # UI BUILDING ---------------------------------------------------------

    def _build_ui(self) -> None:
        scroll = QtWidgets.QScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QtWidgets.QFrame.NoFrame)
        form_container = QtWidgets.QWidget()
        form_layout = QtWidgets.QVBoxLayout(form_container)
        form_layout.setContentsMargins(12, 12, 12, 12)
        form_layout.setSpacing(10)

        # Refresh + server controls
        config_row = QtWidgets.QHBoxLayout()
        config_row.addWidget(QtWidgets.QLabel("Refresh (s):"))
        self.refresh_spin = QtWidgets.QDoubleSpinBox()
        self.refresh_spin.setDecimals(2)
        self.refresh_spin.setSingleStep(0.05)
        self.refresh_spin.setRange(MIN_REFRESH_SECONDS, 300)
        self.refresh_spin.setValue(self.refresh_seconds)
        config_row.addWidget(self.refresh_spin)
        self.auto_refresh_checkbox = QtWidgets.QCheckBox("Auto refresh data")
        self.auto_refresh_checkbox.setChecked(self.auto_refresh_enabled)
        self.auto_refresh_checkbox.toggled.connect(self._toggle_auto_refresh)
        config_row.addWidget(self.auto_refresh_checkbox)
        config_row.addStretch()
        form_layout.addLayout(config_row)

        local_row = QtWidgets.QHBoxLayout()
        local_row.addWidget(QtWidgets.QLabel("Local port:"))
        self.local_port_spin = QtWidgets.QSpinBox()
        self.local_port_spin.setRange(1024, 65535)
        self.local_port_spin.setValue(self.local_port)
        self.local_port_spin.valueChanged.connect(self._local_port_changed)
        local_row.addWidget(self.local_port_spin)
        self.start_local_btn = QtWidgets.QPushButton("Start server")
        self.start_local_btn.clicked.connect(self._start_local_server)
        local_row.addWidget(self.start_local_btn)
        self.stop_local_btn = QtWidgets.QPushButton("Stop server")
        self.stop_local_btn.clicked.connect(self._stop_local_server)
        local_row.addWidget(self.stop_local_btn)
        local_row.addWidget(QtWidgets.QLabel("Base URL:"))
        self.base_display = QtWidgets.QLabel(self._local_base_url())
        self.base_display.setTextInteractionFlags(QtCore.Qt.TextSelectableByMouse)
        local_row.addWidget(self.base_display, 1)
        local_row.addStretch()
        form_layout.addLayout(local_row)

        # Status labels
        self.server_status = QtWidgets.QLabel("Server: —")
        self.server_status.setStyleSheet("font-weight: bold;")
        self.health_status = QtWidgets.QLabel("Health: —")
        self.users_status = QtWidgets.QLabel("Users: —")
        form_layout.addWidget(self.server_status)
        form_layout.addWidget(self.health_status)
        form_layout.addWidget(self.users_status)

        persistence_row = QtWidgets.QHBoxLayout()
        self.persistence_status_label = QtWidgets.QLabel("Persistence: —")
        persistence_row.addWidget(self.persistence_status_label)
        self.persistence_autosave_checkbox = QtWidgets.QCheckBox("Auto-save")
        self.persistence_autosave_checkbox.setChecked(True)
        self.persistence_autosave_checkbox.toggled.connect(self._toggle_autosave)
        persistence_row.addWidget(self.persistence_autosave_checkbox)
        self.persistence_save_btn = QtWidgets.QPushButton("Save now")
        self.persistence_save_btn.clicked.connect(self._manual_save)
        persistence_row.addWidget(self.persistence_save_btn)
        persistence_row.addStretch()
        form_layout.addLayout(persistence_row)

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
        form_layout.addLayout(action_row)

        add_group = QtWidgets.QGroupBox("Add User")
        add_layout = QtWidgets.QGridLayout(add_group)
        add_layout.addWidget(QtWidgets.QLabel("First name:"), 0, 0)
        self.add_first_edit = QtWidgets.QLineEdit()
        add_layout.addWidget(self.add_first_edit, 0, 1)
        add_layout.addWidget(QtWidgets.QLabel("Last name:"), 0, 2)
        self.add_last_edit = QtWidgets.QLineEdit()
        add_layout.addWidget(self.add_last_edit, 0, 3)

        add_layout.addWidget(QtWidgets.QLabel("TU Id:"), 1, 0)
        self.add_tu_edit = QtWidgets.QLineEdit()
        self.add_tu_edit.setPlaceholderText("7 digits")
        add_layout.addWidget(self.add_tu_edit, 1, 1)
        add_layout.addWidget(QtWidgets.QLabel("Password:"), 1, 2)
        self.add_password_edit = QtWidgets.QLineEdit()
        self.add_password_edit.setEchoMode(QtWidgets.QLineEdit.Password)
        add_layout.addWidget(self.add_password_edit, 1, 3)

        add_layout.addWidget(QtWidgets.QLabel("Image URL:"), 2, 0)
        self.add_image_edit = QtWidgets.QLineEdit()
        self.add_image_edit.setPlaceholderText("https://example.com/id.png")
        add_layout.addWidget(self.add_image_edit, 2, 1, 1, 3)

        add_layout.addWidget(QtWidgets.QLabel("Latitude:"), 3, 0)
        self.add_lat_edit = QtWidgets.QLineEdit()
        self.add_lat_edit.setPlaceholderText("39.30")
        add_layout.addWidget(self.add_lat_edit, 3, 1)
        add_layout.addWidget(QtWidgets.QLabel("Longitude:"), 3, 2)
        self.add_lon_edit = QtWidgets.QLineEdit()
        self.add_lon_edit.setPlaceholderText("-76.61")
        add_layout.addWidget(self.add_lon_edit, 3, 3)

        self.add_verified_checkbox = QtWidgets.QCheckBox("Verified")
        self.add_sharing_checkbox = QtWidgets.QCheckBox("Sharing")
        self.add_request_checkbox = QtWidgets.QCheckBox("Create verification request")
        self.add_request_checkbox.setChecked(True)
        add_layout.addWidget(self.add_verified_checkbox, 4, 0)
        add_layout.addWidget(self.add_sharing_checkbox, 4, 1)
        add_layout.addWidget(self.add_request_checkbox, 4, 2, 1, 2)

        self.add_user_btn = QtWidgets.QPushButton("Add User")
        self.add_user_btn.clicked.connect(self._manual_add_user)
        add_layout.addWidget(self.add_user_btn, 5, 2)
        quick_row = QtWidgets.QHBoxLayout()
        self.quick_add_btn = QtWidgets.QPushButton("Quick Add (Baltimore)")
        self.quick_add_btn.clicked.connect(self._quick_add_user)
        quick_row.addWidget(self.quick_add_btn)
        quick_row.addWidget(QtWidgets.QLabel("Count:"))
        self.quick_add_spin = QtWidgets.QSpinBox()
        self.quick_add_spin.setRange(1, 50)
        self.quick_add_spin.setValue(1)
        quick_row.addWidget(self.quick_add_spin)
        add_layout.addLayout(quick_row, 5, 3)

        self.add_status_label = QtWidgets.QLabel("Add user: —")
        add_layout.addWidget(self.add_status_label, 6, 0, 1, 4)
        form_layout.addWidget(add_group)

        tools_section = CollapsibleSection("User Management Tools", expanded=True)
        tools_layout = QtWidgets.QGridLayout()
        tools_layout.setColumnStretch(1, 1)
        tools_layout.addWidget(QtWidgets.QLabel("User ID:"), 0, 0)
        self.manage_user_id_edit = QtWidgets.QLineEdit()
        self.manage_user_id_edit.setPlaceholderText("Select a user or enter an id")
        tools_layout.addWidget(self.manage_user_id_edit, 0, 1)
        self.use_selected_btn = QtWidgets.QPushButton("Use selected row")
        self.use_selected_btn.clicked.connect(self._use_selected_user_row)
        tools_layout.addWidget(self.use_selected_btn, 0, 2)

        self.toggle_sharing_btn = QtWidgets.QPushButton("Toggle sharing")
        self.toggle_sharing_btn.clicked.connect(self._toggle_user_sharing)
        tools_layout.addWidget(self.toggle_sharing_btn, 1, 0)
        self.verify_user_btn = QtWidgets.QPushButton("Set verified")
        self.verify_user_btn.clicked.connect(lambda: self._set_user_verified(True))
        tools_layout.addWidget(self.verify_user_btn, 1, 1)
        self.unverify_user_btn = QtWidgets.QPushButton("Set unverified")
        self.unverify_user_btn.clicked.connect(lambda: self._set_user_verified(False))
        tools_layout.addWidget(self.unverify_user_btn, 1, 2)

        tools_layout.addWidget(QtWidgets.QLabel("Latitude:"), 2, 0)
        self.manage_lat_edit = QtWidgets.QLineEdit()
        tools_layout.addWidget(self.manage_lat_edit, 2, 1)
        tools_layout.addWidget(QtWidgets.QLabel("Longitude:"), 2, 2)
        self.manage_lon_edit = QtWidgets.QLineEdit()
        tools_layout.addWidget(self.manage_lon_edit, 2, 3)
        self.update_location_btn = QtWidgets.QPushButton("Update location")
        self.update_location_btn.clicked.connect(self._update_user_location)
        tools_layout.addWidget(self.update_location_btn, 2, 4)

        self.user_tools_status_label = QtWidgets.QLabel("User tools: —")
        tools_layout.addWidget(self.user_tools_status_label, 3, 0, 1, 5)
        tools_section.setContentLayout(tools_layout)
        form_layout.addWidget(tools_section)

        login_section = CollapsibleSection("Login Tester", expanded=False)
        login_layout = QtWidgets.QGridLayout()
        login_layout.addWidget(QtWidgets.QLabel("TU Id:"), 0, 0)
        self.login_tu_edit = QtWidgets.QLineEdit()
        login_layout.addWidget(self.login_tu_edit, 0, 1)
        login_layout.addWidget(QtWidgets.QLabel("Password:"), 0, 2)
        self.login_password_edit = QtWidgets.QLineEdit()
        self.login_password_edit.setEchoMode(QtWidgets.QLineEdit.Password)
        login_layout.addWidget(self.login_password_edit, 0, 3)
        self.login_btn = QtWidgets.QPushButton("Test /login")
        self.login_btn.clicked.connect(self._login_test)
        login_layout.addWidget(self.login_btn, 0, 4)
        self.login_status_label = QtWidgets.QLabel("Login: —")
        login_layout.addWidget(self.login_status_label, 1, 0, 1, 5)
        login_section.setContentLayout(login_layout)
        form_layout.addWidget(login_section)

        # Tabbed content area (Data + Messaging + Logs)
        self.tabs = QtWidgets.QTabWidget()

        data_tab = QtWidgets.QWidget()
        data_tab_layout = QtWidgets.QVBoxLayout(data_tab)
        data_tab_layout.setContentsMargins(0, 0, 0, 0)
        data_tab_layout.setSpacing(8)

        # Splitter allows validation/user panels to be resized vertically
        self.data_splitter = QtWidgets.QSplitter(QtCore.Qt.Vertical)
        data_tab_layout.addWidget(self.data_splitter, 1)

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
        controls_row.addWidget(QtWidgets.QLabel("Image:"))
        self.validation_image_filter = QtWidgets.QComboBox()
        self.validation_image_filter.addItem("All", "all")
        self.validation_image_filter.addItem("With image", "true")
        self.validation_image_filter.addItem("No image", "false")
        self.validation_image_filter.currentIndexChanged.connect(
            lambda _=None: self._refresh_validations("manual")
        )
        controls_row.addWidget(self.validation_image_filter)
        self.validation_refresh_btn = QtWidgets.QPushButton("Refresh validations")
        self.validation_refresh_btn.clicked.connect(
            lambda: self._refresh_validations("manual")
        )
        controls_row.addWidget(self.validation_refresh_btn)
        self.generate_requests_btn = QtWidgets.QPushButton("Generate missing requests")
        self.generate_requests_btn.clicked.connect(self._generate_missing_requests)
        controls_row.addWidget(self.generate_requests_btn)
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

        validation_image_row = QtWidgets.QHBoxLayout()
        self.view_validation_image_btn = QtWidgets.QPushButton("View request image")
        self.view_validation_image_btn.clicked.connect(
            self._view_validation_image
        )
        validation_image_row.addWidget(self.view_validation_image_btn)
        self.delete_request_btn = QtWidgets.QPushButton("Delete selected request")
        self.delete_request_btn.clicked.connect(self._delete_selected_request)
        validation_image_row.addWidget(self.delete_request_btn)
        self.delete_all_requests_btn = QtWidgets.QPushButton("Delete all requests")
        self.delete_all_requests_btn.clicked.connect(self._delete_all_requests)
        validation_image_row.addWidget(self.delete_all_requests_btn)
        validation_image_row.addStretch()
        validation_layout.addLayout(validation_image_row)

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
        self.data_splitter.addWidget(validation_group)

        # Users table + controls
        user_container = QtWidgets.QWidget()
        user_layout = QtWidgets.QVBoxLayout(user_container)
        user_layout.setContentsMargins(0, 0, 0, 0)

        self.user_table = QtWidgets.QTableWidget()
        self.user_table.setColumnCount(8)
        self.user_table.setHorizontalHeaderLabels(
            [
                "ID",
                "TU Id",
                "Password",
                "Name",
                "Sharing",
                "Verified",
                "Latitude",
                "Longitude",
            ]
        )
        header = self.user_table.horizontalHeader()
        header.setSectionResizeMode(QtWidgets.QHeaderView.Stretch)
        self.user_table.setMinimumHeight(250)
        self.user_table.itemSelectionChanged.connect(self._selected_user_changed)
        user_layout.addWidget(self.user_table)

        user_btn_row = QtWidgets.QHBoxLayout()
        self.view_user_image_btn = QtWidgets.QPushButton("View profile image")
        self.view_user_image_btn.clicked.connect(self._view_user_image)
        user_btn_row.addWidget(self.view_user_image_btn)
        self.delete_user_btn = QtWidgets.QPushButton("Delete selected user")
        self.delete_user_btn.clicked.connect(self._delete_selected_user)
        user_btn_row.addWidget(self.delete_user_btn)
        self.delete_all_users_btn = QtWidgets.QPushButton("Delete all users")
        self.delete_all_users_btn.clicked.connect(self._delete_all_users)
        user_btn_row.addWidget(self.delete_all_users_btn)
        user_btn_row.addStretch()
        user_layout.addLayout(user_btn_row)

        self.data_splitter.addWidget(user_container)
        self.data_splitter.setStretchFactor(0, 2)
        self.data_splitter.setStretchFactor(1, 3)
        self.tabs.addTab(data_tab, "Data")

        danger_section = CollapsibleSection("Danger Zone", expanded=False)
        danger_layout = QtWidgets.QHBoxLayout()
        self.wipe_btn = QtWidgets.QPushButton("Fresh wipe (reset seed data)")
        self.wipe_btn.setStyleSheet("color: red;")
        self.wipe_btn.clicked.connect(self._fresh_wipe)
        danger_layout.addWidget(self.wipe_btn)
        danger_layout.addStretch()
        danger_section.setContentLayout(danger_layout)
        data_tab_layout.addWidget(danger_section)

        self.tabs.addTab(data_tab, "Data")

        messaging_tab = self._build_messaging_tab()
        self.tabs.addTab(messaging_tab, "Messaging")

        simulation_tab = self._build_simulation_tab()
        self.tabs.addTab(simulation_tab, "Simulation")

        # Logs tab
        log_tab = QtWidgets.QWidget()
        log_layout = QtWidgets.QVBoxLayout(log_tab)
        log_layout.setContentsMargins(12, 12, 12, 12)
        log_layout.setSpacing(10)

        server_group = QtWidgets.QGroupBox("Server logs (/logs)")
        server_layout = QtWidgets.QVBoxLayout(server_group)
        server_controls = QtWidgets.QHBoxLayout()
        self.server_log_refresh_btn = QtWidgets.QPushButton("Refresh logs")
        self.server_log_refresh_btn.clicked.connect(
            lambda: self._refresh_server_logs("manual")
        )
        server_controls.addWidget(self.server_log_refresh_btn)
        server_controls.addWidget(QtWidgets.QLabel("Auto refresh (s):"))
        self.server_log_interval = QtWidgets.QDoubleSpinBox()
        self.server_log_interval.setDecimals(1)
        self.server_log_interval.setSingleStep(0.5)
        self.server_log_interval.setRange(0.5, 120)
        self.server_log_interval.setValue(self.log_refresh_seconds)
        self.server_log_interval.valueChanged.connect(
            self._update_log_refresh_interval
        )
        server_controls.addWidget(self.server_log_interval)
        self.server_log_auto_checkbox = QtWidgets.QCheckBox("Auto")
        self.server_log_auto_checkbox.setChecked(self.auto_log_refresh)
        self.server_log_auto_checkbox.toggled.connect(self._toggle_server_log_auto)
        server_controls.addWidget(self.server_log_auto_checkbox)
        server_controls.addStretch()
        server_layout.addLayout(server_controls)
        self.server_log_status = QtWidgets.QLabel("Server logs: —")
        server_layout.addWidget(self.server_log_status)
        self.server_log_view = QtWidgets.QPlainTextEdit()
        self.server_log_view.setReadOnly(True)
        self.server_log_view.setLineWrapMode(QtWidgets.QPlainTextEdit.NoWrap)
        self.server_log_view.setCenterOnScroll(True)
        server_layout.addWidget(self.server_log_view, 1)
        log_layout.addWidget(server_group, 2)

        client_group = QtWidgets.QGroupBox("Control panel activity")
        client_layout = QtWidgets.QVBoxLayout(client_group)
        client_controls = QtWidgets.QHBoxLayout()
        client_controls.addStretch()
        self.log_pause_btn = QtWidgets.QPushButton("Pause Logs")
        self.log_pause_btn.setCheckable(True)
        self.log_pause_btn.toggled.connect(self._toggle_log_pause)
        client_controls.addWidget(self.log_pause_btn)
        client_layout.addLayout(client_controls)
        self.log_output = QtWidgets.QPlainTextEdit()
        self.log_output.setReadOnly(True)
        self.log_output.setLineWrapMode(QtWidgets.QPlainTextEdit.NoWrap)
        self.log_output.setCenterOnScroll(True)
        client_layout.addWidget(self.log_output, 1)
        log_layout.addWidget(client_group, 1)
        self.tabs.addTab(log_tab, "Logs")

        form_layout.addWidget(self.tabs)
        scroll.setWidget(form_container)
        self.setCentralWidget(scroll)
        self._sync_server_status()
        self._populate_user_combos()

    def _build_messaging_tab(self) -> QtWidgets.QWidget:
        tab = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(tab)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(10)

        convo_group = QtWidgets.QGroupBox("Conversation")
        convo_layout = QtWidgets.QVBoxLayout(convo_group)
        convo_controls = QtWidgets.QHBoxLayout()
        convo_controls.addWidget(QtWidgets.QLabel("User A:"))
        self.msg_user_a_combo = self._create_user_combo()
        self.msg_user_a_combo.currentIndexChanged.connect(
            lambda _=None: self._update_message_direction_label()
        )
        convo_controls.addWidget(self.msg_user_a_combo)
        convo_controls.addWidget(QtWidgets.QLabel("User B:"))
        self.msg_user_b_combo = self._create_user_combo()
        self.msg_user_b_combo.currentIndexChanged.connect(
            lambda _=None: self._update_message_direction_label()
        )
        convo_controls.addWidget(self.msg_user_b_combo)
        self.message_swap_btn = QtWidgets.QPushButton("Swap A/B")
        self.message_swap_btn.clicked.connect(self._swap_conversation_users)
        convo_controls.addWidget(self.message_swap_btn)
        self.message_refresh_btn = QtWidgets.QPushButton("Load conversation")
        self.message_refresh_btn.clicked.connect(lambda: self._refresh_conversation("manual"))
        convo_controls.addWidget(self.message_refresh_btn)
        convo_controls.addStretch()
        convo_layout.addLayout(convo_controls)
        self.message_table = QtWidgets.QTableWidget()
        self.message_table.setColumnCount(4)
        self.message_table.setHorizontalHeaderLabels(
            ["Timestamp", "Sender", "Receiver", "Message"]
        )
        self.message_table.horizontalHeader().setSectionResizeMode(
            QtWidgets.QHeaderView.Stretch
        )
        self.message_table.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        self.message_table.setWordWrap(True)
        convo_layout.addWidget(self.message_table)
        layout.addWidget(convo_group, 2)

        send_group = QtWidgets.QGroupBox("Send Message")
        send_layout = QtWidgets.QGridLayout(send_group)
        send_layout.addWidget(QtWidgets.QLabel("Direction:"), 0, 0)
        self.message_direction_combo = QtWidgets.QComboBox()
        self.message_direction_combo.addItem("A → B", "AtoB")
        self.message_direction_combo.addItem("B → A", "BtoA")
        self.message_direction_combo.currentIndexChanged.connect(
            lambda _=None: self._update_message_direction_label()
        )
        send_layout.addWidget(self.message_direction_combo, 0, 1)
        self.message_use_ab_btn = QtWidgets.QPushButton("Use A → B")
        self.message_use_ab_btn.clicked.connect(
            lambda: self._set_message_direction("AtoB")
        )
        send_layout.addWidget(self.message_use_ab_btn, 0, 2)
        self.message_use_ba_btn = QtWidgets.QPushButton("Use B → A")
        self.message_use_ba_btn.clicked.connect(
            lambda: self._set_message_direction("BtoA")
        )
        send_layout.addWidget(self.message_use_ba_btn, 0, 3)
        self.message_pair_label = QtWidgets.QLabel("Sender: —, Receiver: —")
        send_layout.addWidget(self.message_pair_label, 1, 0, 1, 4)
        send_layout.addWidget(QtWidgets.QLabel("Message:"), 2, 0)
        self.message_body_edit = QtWidgets.QPlainTextEdit()
        self.message_body_edit.setPlaceholderText("Enter a message…")
        self.message_body_edit.setFixedHeight(80)
        send_layout.addWidget(self.message_body_edit, 2, 1, 1, 4)
        self.message_send_btn = QtWidgets.QPushButton("Send message")
        self.message_send_btn.clicked.connect(self._send_message)
        send_layout.addWidget(self.message_send_btn, 3, 4)
        self.message_status_label = QtWidgets.QLabel("Messaging: —")
        send_layout.addWidget(self.message_status_label, 4, 0, 1, 5)
        layout.addWidget(send_group, 1)
        layout.addStretch()
        return tab
 
    def _build_simulation_tab(self) -> QtWidgets.QWidget:
        tab = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(tab)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(10)

        control_row = QtWidgets.QHBoxLayout()
        control_row.addWidget(QtWidgets.QLabel("Interval (s):"))
        self.simulation_interval_spin = QtWidgets.QDoubleSpinBox()
        self.simulation_interval_spin.setDecimals(2)
        self.simulation_interval_spin.setRange(0.2, 10.0)
        self.simulation_interval_spin.setSingleStep(0.1)
        self.simulation_interval_spin.setValue(1.0)
        control_row.addWidget(self.simulation_interval_spin)
        self.simulation_start_btn = QtWidgets.QPushButton("Start simulation")
        self.simulation_start_btn.clicked.connect(self._start_simulation)
        control_row.addWidget(self.simulation_start_btn)
        self.simulation_stop_btn = QtWidgets.QPushButton("Stop simulation")
        self.simulation_stop_btn.clicked.connect(self._stop_simulation)
        self.simulation_stop_btn.setEnabled(False)
        control_row.addWidget(self.simulation_stop_btn)
        control_row.addStretch()
        layout.addLayout(control_row)

        self.simulation_status_label = QtWidgets.QLabel("Simulation: stopped")
        layout.addWidget(self.simulation_status_label)

        self.simulation_table = QtWidgets.QTableWidget()
        self.simulation_table.setColumnCount(8)
        self.simulation_table.setHorizontalHeaderLabels(
            [
                "User",
                "Sim lat",
                "Sim lon",
                "Server lat",
                "Server lon",
                "Δ lat",
                "Δ lon",
                "Lag (ms)",
            ]
        )
        self.simulation_table.horizontalHeader().setSectionResizeMode(
            QtWidgets.QHeaderView.Stretch
        )
        self.simulation_table.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        layout.addWidget(self.simulation_table, 1)
        layout.addStretch()
        return tab

    def _swap_conversation_users(self) -> None:
        if not hasattr(self, "msg_user_a_combo") or not hasattr(
            self, "msg_user_b_combo"
        ):
            return
        user_a = self._combo_user_id(self.msg_user_a_combo)
        user_b = self._combo_user_id(self.msg_user_b_combo)
        self._set_combo_selection(self.msg_user_a_combo, user_b)
        self._set_combo_selection(self.msg_user_b_combo, user_a)
        self._update_message_direction_label()

    def _set_message_direction(self, direction: str) -> None:
        if not hasattr(self, "message_direction_combo"):
            return
        idx = self.message_direction_combo.findData(direction)
        if idx != -1:
            self.message_direction_combo.blockSignals(True)
            self.message_direction_combo.setCurrentIndex(idx)
            self.message_direction_combo.blockSignals(False)
        self._update_message_direction_label()

    def _wire_timers(self) -> None:
        self.refresh_timer = QtCore.QTimer(self)
        self.refresh_timer.setInterval(int(self.refresh_seconds * 1000))
        self.refresh_timer.timeout.connect(lambda: self._refresh_health("auto"))
        self.refresh_timer.timeout.connect(lambda: self._refresh_users("auto"))
        self.refresh_timer.timeout.connect(lambda: self._refresh_validations("auto"))

        self.queue_timer = QtCore.QTimer(self)
        self.queue_timer.setInterval(200)
        self.queue_timer.timeout.connect(self._process_queues)
        self.queue_timer.start()

        self.status_timer = QtCore.QTimer(self)
        self.status_timer.setInterval(1000)
        self.status_timer.timeout.connect(self._sync_server_status)
        self.status_timer.start()

        self.refresh_spin.valueChanged.connect(self._update_refresh_interval)

        self.server_log_timer = QtCore.QTimer(self)
        self.server_log_timer.setInterval(int(self.log_refresh_seconds * 1000))
        self.server_log_timer.timeout.connect(
            lambda: self._refresh_server_logs("auto")
        )

        if self.auto_refresh_enabled:
            self._toggle_auto_refresh(True)

        if self.auto_log_refresh:
            self.server_log_timer.start()

        self.persistence_timer = QtCore.QTimer(self)
        self.persistence_timer.setInterval(1500)
        self.persistence_timer.timeout.connect(self._refresh_persistence_status)
        self.persistence_timer.start()

        # Kick off initial fetch
        QtCore.QTimer.singleShot(100, lambda: self._refresh_health("manual"))
        QtCore.QTimer.singleShot(100, lambda: self._refresh_users("manual"))
        QtCore.QTimer.singleShot(100, lambda: self._refresh_validations("manual"))
        QtCore.QTimer.singleShot(100, lambda: self._refresh_server_logs("manual"))
        QtCore.QTimer.singleShot(200, self._refresh_persistence_status)

    # REFRESH HANDLERS ----------------------------------------------------

    def _refresh_health(self, source: str) -> None:
        def task():
            try:
                payload = self._fetch_json_any(
                    "/health", headers=self._request_headers(source)
                )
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
                data = self._fetch_json_any(
                    url_suffix, headers=self._request_headers(source)
                )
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
        status = self.validation_status_combo.currentData()
        path = "/validations"
        if status and status != "all":
            path += f"?status={status}"

        def task():
            try:
                data = self._fetch_json_any(
                    path, headers=self._request_headers(source)
                )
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

    def _refresh_server_logs(self, source: str) -> None:
        def task():
            try:
                data = self._fetch_json_any(
                    "/logs", headers=self._request_headers(source)
                )
                if not isinstance(data, list):
                    raise ValueError("Expected a JSON array.")
                self.event_queue.put(("server_logs", data))
                if source != "auto":
                    self.queue_log(f"/logs returned {len(data)} entries.")
            except error.URLError as exc:
                self.event_queue.put(
                    ("server_logs_error", f"Connection error: {exc.reason}")
                )
                if source != "auto":
                    self.queue_log(f"/logs failed: {exc}")
            except Exception as exc:  # pylint: disable=broad-except
                self.event_queue.put(("server_logs_error", str(exc)))
                if source != "auto":
                    self.queue_log(f"/logs failed: {exc}")

        threading.Thread(target=task, daemon=True).start()

    def _refresh_persistence_status(self) -> None:
        def task():
            try:
                data = self._fetch_json_any(
                    "/admin/persistence", headers=self._request_headers("manual")
                )
                self.event_queue.put(("persistence_state", data))
            except Exception as exc:  # pylint: disable=broad-except
                self.event_queue.put(("persistence_error", str(exc)))

        threading.Thread(target=task, daemon=True).start()

    def _manual_save(self) -> None:
        if not hasattr(self, "persistence_save_btn"):
            return
        self.persistence_save_btn.setEnabled(False)

        def task():
            try:
                self._post_json_any(
                    "/admin/save", {}, headers=self._request_headers("manual")
                )
                self.event_queue.put(("persistence_refresh", None))
            except Exception as exc:  # pylint: disable=broad-except
                self.event_queue.put(("persistence_error", f"Manual save failed: {exc}"))
            finally:
                self.event_queue.put(("persistence_save_enable", None))

        threading.Thread(target=task, daemon=True).start()

    def _toggle_autosave(self, checked: bool) -> None:
        if not hasattr(self, "persistence_autosave_checkbox"):
            return
        desired = bool(checked)
        revert = (
            bool(self.persistence_state.get("autosave"))
            if isinstance(self.persistence_state, dict)
            else not desired
        )
        self.persistence_autosave_checkbox.setEnabled(False)

        def task():
            try:
                self._post_json_any(
                    "/admin/persistence",
                    {"autosave": desired},
                    headers=self._request_headers("manual"),
                )
                self.event_queue.put(("persistence_refresh", None))
            except Exception as exc:  # pylint: disable=broad-except
                self.event_queue.put(
                    (
                        "persistence_toggle_failed",
                        (f"Autosave toggle failed: {exc}", revert),
                    )
                )
            finally:
                self.event_queue.put(("persistence_toggle_enable", None))

        threading.Thread(target=task, daemon=True).start()

    def _refresh_conversation(self, source: str) -> None:
        if not hasattr(self, "msg_user_a_combo") or not hasattr(
            self, "msg_user_b_combo"
        ):
            return
        user_a, user_b = self._selected_conversation_ids()
        if user_a is None or user_b is None:
            if source == "manual":
                QtWidgets.QMessageBox.warning(
                    self, "Messaging", "Select both users for the conversation."
                )
            return
        if user_a == user_b:
            if source == "manual":
                QtWidgets.QMessageBox.warning(
                    self, "Messaging", "Choose two different users."
                )
            return
        self.current_message_pair = (user_a, user_b)

        def task():
            try:
                data = self._fetch_json_any(
                    f"/messages?userA={user_a}&userB={user_b}",
                    headers=self._request_headers(source),
                )
                if not isinstance(data, list):
                    raise ValueError("Expected a JSON array.")
                self.event_queue.put(("messages", data))
                if source != "auto":
                    self.queue_log(
                        f"/messages returned {len(data)} for {user_a}<->{user_b}"
                    )
            except error.URLError as exc:
                self.event_queue.put(
                    ("messages_error", f"Connection error: {exc.reason}")
                )
            except Exception as exc:  # pylint: disable=broad-except
                self.event_queue.put(("messages_error", str(exc)))

        threading.Thread(target=task, daemon=True).start()

    def _user_health(self) -> None:
        user_id = self.user_id_edit.text().strip()
        if not user_id:
            QtWidgets.QMessageBox.warning(self, "User health", "Enter a user ID first.")
            return
        def task():
            try:
                payload = self._fetch_json_any(
                    f"/users/{user_id}/health",
                    headers=self._request_headers("manual"),
                )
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

        def task():
            try:
                self._post_json_any(
                    f"/validations/{tu_id}/decision",
                    {"verified": verified},
                    headers=self._request_headers("manual"),
                )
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

    def _view_user_image(self) -> None:
        row = self.user_table.currentRow()
        if row < 0 or row >= len(self.users_payload):
            QtWidgets.QMessageBox.information(
                self, "Profile image", "Select a user first."
            )
            return
        user = self.users_payload[row]
        url = user.get("profileImage")
        if not url:
            QtWidgets.QMessageBox.information(
                self, "Profile image", "No image available for this user."
            )
            return
        name = f"{user.get('fName', '')} {user.get('lName', '')}".strip() or "User"
        self._fetch_and_display_image(url, f"{name} ({user.get('tuId', '')})")

    def _view_validation_image(self) -> None:
        row = self.validation_table.currentRow()
        if row < 0 or row >= len(self.validations_payload):
            QtWidgets.QMessageBox.information(
                self, "Request image", "Select a request first."
            )
            return
        record = self.validations_payload[row]
        url = record.get("imageUrl")
        if not url:
            QtWidgets.QMessageBox.information(
                self, "Request image", "This request does not have an image."
            )
            return
        self._fetch_and_display_image(url, f"Validation {record.get('tuId', '')}")

    def _fetch_and_display_image(self, url: str, title: str) -> None:
        def task():
            try:
                with request.urlopen(url, timeout=10) as resp:
                    data = resp.read()
                QtCore.QTimer.singleShot(
                    0, lambda: self._show_image_dialog(title, data, url)
                )
            except Exception as exc:  # pylint: disable=broad-except
                QtCore.QTimer.singleShot(
                    0,
                    lambda: QtWidgets.QMessageBox.warning(
                        self, "Image", f"Failed to load image: {exc}"
                    ),
                )

        threading.Thread(target=task, daemon=True).start()

    def _show_image_dialog(self, title: str, data: bytes, url: str) -> None:
        pixmap = QtGui.QPixmap()
        if not pixmap.loadFromData(data):
            QtWidgets.QMessageBox.warning(
                self, "Image", "Unable to decode the downloaded image."
            )
            return

        dialog = QtWidgets.QDialog(self)
        dialog.setWindowTitle(title)
        layout = QtWidgets.QVBoxLayout(dialog)

        label = QtWidgets.QLabel()
        label.setAlignment(QtCore.Qt.AlignCenter)
        label.setPixmap(
            pixmap.scaled(
                600,
                600,
                QtCore.Qt.KeepAspectRatio,
                QtCore.Qt.SmoothTransformation,
            )
        )
        layout.addWidget(label)

        link = QtWidgets.QLabel(f"<a href='{url}'>Open original image</a>")
        link.setTextFormat(QtCore.Qt.RichText)
        link.setAlignment(QtCore.Qt.AlignCenter)
        link.setOpenExternalLinks(True)
        layout.addWidget(link)

        close_btn = QtWidgets.QPushButton("Close")
        close_btn.clicked.connect(dialog.accept)
        layout.addWidget(close_btn)

        dialog.exec_()

    def _manual_add_user(self) -> None:
        if not self._ensure_not_simulating("Add user"):
            return
        first = self.add_first_edit.text().strip()
        last = self.add_last_edit.text().strip()
        tu_id = self.add_tu_edit.text().strip()
        password = self.add_password_edit.text()
        lat_text = self.add_lat_edit.text().strip()
        lon_text = self.add_lon_edit.text().strip()

        if not (first and last and tu_id and password):
            self.event_queue.put(("add_status", "Add user error: fill all required fields."))
            return

        try:
            latitude = float(lat_text) if lat_text else random.uniform(*BALTIMORE_LAT_RANGE)
            longitude = float(lon_text) if lon_text else random.uniform(*BALTIMORE_LON_RANGE)
        except ValueError:
            self.event_queue.put(("add_status", "Add user error: invalid coordinates."))
            return

        image_url = self.add_image_edit.text().strip()
        should_request = self.add_request_checkbox.isChecked()

        payload = {
            "tuId": tu_id,
            "fName": first,
            "lName": last,
            "password": password,
            "isSharing": self.add_sharing_checkbox.isChecked(),
            "verified": self.add_verified_checkbox.isChecked(),
            "location": {
                "latitude": round(latitude, 6),
                "longitude": round(longitude, 6),
            },
        }

        threading.Thread(
            target=lambda: self._add_user_task(
                payload, "manual", image_url or None, should_request
            ),
            daemon=True,
        ).start()

    def _quick_add_user(self) -> None:
        if not self._ensure_not_simulating("Quick add"):
            return
        count = max(1, int(self.quick_add_spin.value()))

        def task():
            for _ in range(count):
                first = random.choice(FIRST_NAMES)
                last = random.choice(LAST_NAMES)
                tu_id = str(random.randint(1_000_000, 9_999_999))
                latitude = round(random.uniform(*BALTIMORE_LAT_RANGE), 6)
                longitude = round(random.uniform(*BALTIMORE_LON_RANGE), 6)
                payload = {
                    "tuId": tu_id,
                    "fName": first,
                    "lName": last,
                    "password": f"pass{tu_id}",
                    "isSharing": random.random() > 0.5,
                    "verified": random.random() > 0.5,
                    "location": {"latitude": latitude, "longitude": longitude},
                }
                self._add_user_task(payload, "quick", None, True)

        threading.Thread(target=task, daemon=True).start()

    def _generate_missing_requests(self) -> None:
        if not self.users_payload:
            QtWidgets.QMessageBox.information(
                self, "Generate requests", "No users loaded yet."
            )
            return
        pending = {str(entry.get("tuId")): entry for entry in self.validations_payload}
        missing: List[tuple[str, Optional[Dict[str, Any]]]] = []
        for user in self.users_payload:
            tu_id = str(user.get("tuId") or "").strip()
            if not tu_id or user.get("verified"):
                continue
            record = pending.get(tu_id)
            has_image = record and record.get("status") == "pending" and record.get("imageUrl")
            if not record or not has_image:
                missing.append((tu_id, record))

        if not missing:
            QtWidgets.QMessageBox.information(
                self,
                "Generate requests",
                "All unverified users already have pending requests.",
            )
            return

        reply = QtWidgets.QMessageBox.question(
            self,
            "Generate requests",
            f"Submit {len(missing)} request(s) for unverified users?",
        )
        if reply != QtWidgets.QMessageBox.Yes:
            return

        def task():
            for tu_id, record in missing:
                image_url = record.get("imageUrl") if record else None
                self._submit_validation_request(tu_id, image_url, "manual")

        threading.Thread(target=task, daemon=True).start()

    def _use_selected_user_row(self) -> None:
        self._populate_user_tools_from_selection(warn_if_missing=True)

    def _selected_user_changed(self) -> None:
        self._populate_user_tools_from_selection(warn_if_missing=False)

    def _populate_user_tools_from_selection(self, warn_if_missing: bool) -> bool:
        if not hasattr(self, "user_table"):
            return False
        row = self.user_table.currentRow()
        if row < 0 or row >= len(self.users_payload):
            if warn_if_missing:
                QtWidgets.QMessageBox.information(
                    self, "User selection", "Select a user row first."
                )
            return False
        user = self.users_payload[row]
        user_id = user.get("id")
        location = user.get("location") or {}
        tu_id = user.get("tuId")
        if user_id is not None and hasattr(self, "user_id_edit"):
            self.user_id_edit.setText(str(user_id))
        if user_id is not None and hasattr(self, "manage_user_id_edit"):
            self.manage_user_id_edit.setText(str(user_id))
        if hasattr(self, "manage_lat_edit"):
            self.manage_lat_edit.setText(str(location.get("latitude", "")))
        if hasattr(self, "manage_lon_edit"):
            self.manage_lon_edit.setText(str(location.get("longitude", "")))
        if tu_id and hasattr(self, "login_tu_edit"):
            self.login_tu_edit.setText(str(tu_id))
        return True

    def _target_user_id(self, context: str) -> Optional[int]:
        text = ""
        if hasattr(self, "manage_user_id_edit"):
            text = self.manage_user_id_edit.text().strip()
        if not text and hasattr(self, "user_id_edit"):
            text = self.user_id_edit.text().strip()
        if text:
            try:
                return int(text)
            except ValueError:
                QtWidgets.QMessageBox.warning(
                    self, context, "User ID must be a number."
                )
                return None
        row = self.user_table.currentRow() if hasattr(self, "user_table") else -1
        if 0 <= row < len(self.users_payload):
            user_id = self.users_payload[row].get("id")
            if user_id is not None:
                return int(user_id)
        QtWidgets.QMessageBox.information(
            self, context, "Enter a user id or select a user first."
        )
        return None

    def _toggle_user_sharing(self) -> None:
        user_id = self._target_user_id("Toggle sharing")
        if user_id is None:
            return

        def task():
            try:
                self._send_request_any(
                    f"/users/{user_id}/toggle-sharing",
                    "POST",
                    headers=self._request_headers("manual"),
                    data=b"",
                )
                self.queue_log(f"Toggled sharing for user {user_id}")
                self.event_queue.put(("user_tools_status", f"Sharing toggled for {user_id}"))
                self.event_queue.put(("users_refresh", None))
            except Exception as exc:  # pylint: disable=broad-except
                self.queue_log(f"Toggle sharing failed: {exc}")
                self.event_queue.put(("user_tools_status", f"Sharing toggle failed: {exc}"))

        threading.Thread(target=task, daemon=True).start()

    def _set_user_verified(self, verified: bool) -> None:
        user_id = self._target_user_id("Set verification")
        if user_id is None:
            return

        def task():
            try:
                self._post_json_any(
                    f"/users/{user_id}/validate",
                    {"verified": verified},
                    headers=self._request_headers("manual"),
                )
                state = "verified" if verified else "unverified"
                self.queue_log(f"Marked user {user_id} as {state}")
                self.event_queue.put(("user_tools_status", f"User {user_id} now {state}"))
                self.event_queue.put(("users_refresh", None))
                self.event_queue.put(("validation_refresh", None))
            except Exception as exc:  # pylint: disable=broad-except
                self.queue_log(f"Set verification failed: {exc}")
                self.event_queue.put(("user_tools_status", f"Verification failed: {exc}"))

        threading.Thread(target=task, daemon=True).start()

    def _update_user_location(self) -> None:
        user_id = self._target_user_id("Update location")
        if user_id is None:
            return
        if not hasattr(self, "manage_lat_edit") or not hasattr(
            self, "manage_lon_edit"
        ):
            return
        lat_text = self.manage_lat_edit.text().strip()
        lon_text = self.manage_lon_edit.text().strip()
        try:
            latitude = float(lat_text)
            longitude = float(lon_text)
        except ValueError:
            QtWidgets.QMessageBox.warning(
                self, "Update location", "Latitude and longitude must be numbers."
            )
            return

        headers = self._request_headers("manual")
        headers["Content-Type"] = "application/json"
        payload = json.dumps({"latitude": latitude, "longitude": longitude}).encode(
            "utf-8"
        )

        def task():
            try:
                self._send_request_any(
                    f"/users/{user_id}/location",
                    "PATCH",
                    headers=headers,
                    data=payload,
                )
                self.queue_log(
                    f"Updated location for user {user_id} -> ({latitude}, {longitude})"
                )
                self.event_queue.put(("user_tools_status", f"Location updated for {user_id}"))
                self.event_queue.put(("users_refresh", None))
            except Exception as exc:  # pylint: disable=broad-except
                self.queue_log(f"Update location failed: {exc}")
                self.event_queue.put(("user_tools_status", f"Location update failed: {exc}"))

        threading.Thread(target=task, daemon=True).start()

    def _login_test(self) -> None:
        tu_id = self.login_tu_edit.text().strip() if hasattr(self, "login_tu_edit") else ""
        password = (
            self.login_password_edit.text() if hasattr(self, "login_password_edit") else ""
        )
        if not tu_id or not password:
            QtWidgets.QMessageBox.warning(
                self, "Login test", "Enter both TU Id and password."
            )
            return

        def task():
            try:
                response = self._post_json_any(
                    "/login",
                    {"tuId": tu_id, "password": password},
                    headers=self._request_headers("manual"),
                )
                user = response.get("user") if isinstance(response, dict) else {}
                name = user.get("fName") or tu_id
                message = f"Success for {name}"
                self.queue_log(f"/login success for {tu_id}")
            except error.HTTPError as exc:
                detail = exc.reason
                try:
                    body = exc.read().decode("utf-8")
                    data = json.loads(body)
                    detail = data.get("error", detail)
                except Exception:
                    pass
                message = f"Failed: {detail}"
                self.queue_log(f"/login failed for {tu_id}: {detail}")
            except Exception as exc:  # pylint: disable=broad-except
                message = f"Failed: {exc}"
                self.queue_log(f"/login error for {tu_id}: {exc}")
            self.event_queue.put(("login_status", message))

        threading.Thread(target=task, daemon=True).start()

    def _send_message(self) -> None:
        user_a = self._combo_user_id(getattr(self, "msg_user_a_combo", None))
        user_b = self._combo_user_id(getattr(self, "msg_user_b_combo", None))
        if user_a is None or user_b is None:
            QtWidgets.QMessageBox.warning(
                self, "Messaging", "Select users for the conversation first."
            )
            return
        direction = (
            self.message_direction_combo.currentData()
            if hasattr(self, "message_direction_combo")
            else "AtoB"
        )
        if direction == "BtoA":
            sender_id, receiver_id = user_b, user_a
        else:
            sender_id, receiver_id = user_a, user_b
        message = self.message_body_edit.toPlainText().strip() if hasattr(self, "message_body_edit") else ""
        if sender_id == receiver_id:
            QtWidgets.QMessageBox.warning(
                self, "Messaging", "Sender and receiver must differ."
            )
            return
        if not message:
            QtWidgets.QMessageBox.warning(
                self, "Messaging", "Type a message before sending."
            )
            return

        def task():
            try:
                self._post_json_any(
                    "/messages",
                    {"senderId": sender_id, "receiverId": receiver_id, "message": message},
                    headers=self._request_headers("manual"),
                )
                self.queue_log(f"Message {sender_id}->{receiver_id} sent")
                self.event_queue.put(("message_status", "Message sent"))
                self.event_queue.put(("message_sent", None))
                self.event_queue.put(("messages_refresh", None))
            except Exception as exc:  # pylint: disable=broad-except
                self.queue_log(f"Send message failed: {exc}")
                self.event_queue.put(("message_status", f"Send failed: {exc}"))

        threading.Thread(target=task, daemon=True).start()

    def _delete_selected_user(self) -> None:
        if not self._ensure_not_simulating("Delete user"):
            return
        row = self.user_table.currentRow()
        if row < 0 or row >= len(self.users_payload):
            QtWidgets.QMessageBox.information(
                self, "Delete user", "Select a user first."
            )
            return
        user = self.users_payload[row]
        user_id = user.get("id")
        if user_id is None:
            QtWidgets.QMessageBox.warning(self, "Delete user", "User ID missing.")
            return
        reply = QtWidgets.QMessageBox.question(
            self,
            "Delete user",
            f"Delete {user.get('fName', '')} {user.get('lName', '')}?",
        )
        if reply != QtWidgets.QMessageBox.Yes:
            return

        def task():
            try:
                self._send_request_any(
                    f"/users/{user_id}",
                    "DELETE",
                    headers=self._request_headers("manual"),
                )
                self.queue_log(f"Deleted user {user_id}")
                self.simulated_positions.pop(int(user_id), None)
                self.event_queue.put(("users_refresh", None))
                self.event_queue.put(("validation_refresh", None))
            except Exception as exc:  # pylint: disable=broad-except
                self.queue_log(f"Delete user failed: {exc}")

        threading.Thread(target=task, daemon=True).start()

    def _delete_all_users(self) -> None:
        if not self._ensure_not_simulating("Delete all users"):
            return
        reply = QtWidgets.QMessageBox.warning(
            self,
            "Delete all users",
            "Delete ALL users and requests? This cannot be undone.",
            QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.No,
        )
        if reply != QtWidgets.QMessageBox.Yes:
            return

        def task():
            try:
                self._send_request_any(
                    "/users",
                    "DELETE",
                    headers=self._request_headers("manual"),
                )
                self.queue_log("Deleted all users/requests")
                self.simulated_positions.clear()
                self.event_queue.put(("users_refresh", None))
                self.event_queue.put(("validation_refresh", None))
            except Exception as exc:  # pylint: disable=broad-except
                self.queue_log(f"Delete all users failed: {exc}")

        threading.Thread(target=task, daemon=True).start()

    def _delete_selected_request(self) -> None:
        row = self.validation_table.currentRow()
        if row < 0 or row >= len(self.validations_payload):
            QtWidgets.QMessageBox.information(
                self, "Delete request", "Select a request first."
            )
            return
        record = self.validations_payload[row]
        tu_id = record.get("tuId")
        if not tu_id:
            QtWidgets.QMessageBox.warning(self, "Delete request", "Missing tuId.")
            return
        reply = QtWidgets.QMessageBox.question(
            self,
            "Delete request",
            f"Delete request for {tu_id}?",
        )
        if reply != QtWidgets.QMessageBox.Yes:
            return

        def task():
            try:
                self._send_request_any(
                    f"/requests/{tu_id}",
                    "DELETE",
                    headers=self._request_headers("manual"),
                )
                self.queue_log(f"Deleted request for {tu_id}")
                self.event_queue.put(("validation_refresh", None))
            except Exception as exc:  # pylint: disable=broad-except
                self.queue_log(f"Delete request failed: {exc}")

        threading.Thread(target=task, daemon=True).start()

    def _delete_all_requests(self) -> None:
        reply = QtWidgets.QMessageBox.warning(
            self,
            "Delete all requests",
            "Delete all validation requests?",
            QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.No,
        )
        if reply != QtWidgets.QMessageBox.Yes:
            return

        def task():
            try:
                self._send_request_any(
                    "/requests",
                    "DELETE",
                    headers=self._request_headers("manual"),
                )
                self.queue_log("Deleted all requests")
                self.event_queue.put(("validation_refresh", None))
            except Exception as exc:  # pylint: disable=broad-except
                self.queue_log(f"Delete all requests failed: {exc}")

        threading.Thread(target=task, daemon=True).start()

    def _fresh_wipe(self) -> None:
        if not self._ensure_not_simulating("Fresh wipe"):
            return
        reply = QtWidgets.QMessageBox.warning(
            self,
            "Fresh wipe",
            "Reset to seed data? This deletes all users, requests, and recreates the defaults.",
            QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.No,
        )
        if reply != QtWidgets.QMessageBox.Yes:
            return
        text, ok = QtWidgets.QInputDialog.getText(
            self,
            "Confirm wipe",
            "Type WIPE to confirm:",
        )
        if not ok or text.strip().upper() != "WIPE":
            return

        def task():
            try:
                self._send_request_any(
                    "/admin/reset",
                    "POST",
                    headers=self._request_headers("manual"),
                    data=b"{}",
                )
                self.queue_log("Seed reset complete")
                self.simulated_positions.clear()
                self.event_queue.put(("users_refresh", None))
                self.event_queue.put(("validation_refresh", None))
            except Exception as exc:  # pylint: disable=broad-except
                self.queue_log(f"Fresh wipe failed: {exc}")

        threading.Thread(target=task, daemon=True).start()

    def _add_user_task(
        self,
        payload: Dict[str, Any],
        source: str,
        request_image: Optional[str],
        should_create_request: bool,
    ) -> None:
        try:
            next_id = self._fetch_next_user_id(source)
            payload_with_id = dict(payload)
            payload_with_id["id"] = next_id
            created = self._post_json_any(
                "/users",
                payload_with_id,
                headers=self._request_headers("manual"),
            )
            self.queue_log(
                f"Added user {created.get('id')} ({created.get('fName')} {created.get('lName')})"
            )
            self.event_queue.put(("add_status", f"Add user: created id {created.get('id')}"))
            self.event_queue.put(("users_refresh", None))
            tu_id = str(created.get("tuId") or payload_with_id.get("tuId") or "").strip()
            need_request = should_create_request or not bool(created.get("verified"))
            if tu_id and need_request:
                self._submit_validation_request(tu_id, request_image, source)
        except Exception as exc:  # pylint: disable=broad-except
            self.queue_log(f"Add user failed: {exc}")
            prefix = "Quick add" if source == "quick" else "Add user"
            self.event_queue.put(("add_status", f"{prefix} error: {exc}"))

    def _submit_validation_request(
        self, tu_id: str, image_url: Optional[str], source: str
    ) -> None:
        try:
            self._post_json_any(
                "/requests",
                {"tuId": tu_id, "imageUrl": image_url},
                headers=self._request_headers(source),
            )
            self.queue_log(f"Request submitted for {tu_id}")
            self.event_queue.put(("validation_refresh", None))
        except Exception as exc:  # pylint: disable=broad-except
            self.queue_log(f"Validation request for {tu_id} failed: {exc}")

    def _fetch_next_user_id(self, source: str) -> int:
        data = self._fetch_json_any(
            "/users/next-id", headers=self._request_headers(source)
        )
        next_id = data.get("nextId")
        if not isinstance(next_id, int):
            raise ValueError("Invalid /users/next-id response.")
        return next_id

    # HELPERS -------------------------------------------------------------

    def _local_base_url(self) -> str:
        return f"http://127.0.0.1:{self.local_port}"

    def _create_user_combo(self) -> QtWidgets.QComboBox:
        combo = QtWidgets.QComboBox()
        combo.setSizeAdjustPolicy(QtWidgets.QComboBox.AdjustToContents)
        combo.addItem("Select user", None)
        return combo

    def _populate_user_combos(self) -> None:
        combo_names = [
            "msg_user_a_combo",
            "msg_user_b_combo",
        ]
        combos: List[Tuple[QtWidgets.QComboBox, Optional[int]]] = []
        for name in combo_names:
            combo = getattr(self, name, None)
            if combo:
                combos.append((combo, self._combo_user_id(combo)))
        if not combos:
            return
        for combo, _ in combos:
            combo.blockSignals(True)
            combo.clear()
            combo.addItem("Select user", None)
            for user in self.users_payload:
                combo.addItem(self._format_user_label(user), user.get("id"))
            combo.blockSignals(False)
        for combo, selected in combos:
            self._set_combo_selection(combo, selected)
        self._update_message_direction_label()

    def _set_combo_selection(
        self, combo: QtWidgets.QComboBox, user_id: Optional[int]
    ) -> None:
        if combo is None:
            return
        if user_id is None:
            combo.setCurrentIndex(0)
            return
        for idx in range(combo.count()):
            if combo.itemData(idx) == user_id:
                combo.setCurrentIndex(idx)
                return
        combo.setCurrentIndex(0)

    def _combo_user_id(self, combo: Optional[QtWidgets.QComboBox]) -> Optional[int]:
        if combo is None:
            return None
        data = combo.currentData()
        if isinstance(data, int):
            return data
        try:
            return int(data)
        except (TypeError, ValueError):
            return None

    def _format_user_label(self, user: Dict[str, Any]) -> str:
        user_id = user.get("id")
        name = f"{user.get('fName', '')} {user.get('lName', '')}".strip()
        if not name:
            name = f"User {user_id}"
        tu_id = user.get("tuId")
        if tu_id:
            return f"{name} (#{user_id}, TU {tu_id})"
        return f"{name} (#{user_id})"

    def _user_display_name(self, user_id: Optional[int]) -> str:
        if user_id is None:
            return "Unknown"
        for user in self.users_payload:
            if user.get("id") == user_id:
                return f"{user.get('fName', '')} {user.get('lName', '')}".strip() or f"User {user_id}"
        return f"User {user_id}"

    def _selected_conversation_ids(self) -> Tuple[Optional[int], Optional[int]]:
        user_a = self._combo_user_id(getattr(self, "msg_user_a_combo", None))
        user_b = self._combo_user_id(getattr(self, "msg_user_b_combo", None))
        return user_a, user_b

    def _update_message_direction_label(self) -> None:
        if not hasattr(self, "message_pair_label"):
            return
        user_a, user_b = self._selected_conversation_ids()
        direction = (
            self.message_direction_combo.currentData()
            if hasattr(self, "message_direction_combo")
            else "AtoB"
        )
        if direction == "BtoA":
            sender_name = self._user_display_name(user_b)
            receiver_name = self._user_display_name(user_a)
        else:
            sender_name = self._user_display_name(user_a)
            receiver_name = self._user_display_name(user_b)
        self.message_pair_label.setText(
            f"Sender: {sender_name} → Receiver: {receiver_name}"
        )

    def _fmt_coord(self, value: Optional[float]) -> str:
        if value is None:
            return "—"
        try:
            return f"{float(value):.5f}"
        except (TypeError, ValueError):
            return "—"

    def _fmt_diff(self, server: Optional[float], simulated: Optional[float]) -> str:
        if server is None or simulated is None:
            return "—"
        try:
            return f"{abs(float(server) - float(simulated)):.5f}"
        except (TypeError, ValueError):
            return "—"

    def _base_variants(self) -> List[str]:
        return [self._local_base_url()]

    def _attempt_bases(self, func):
        last_exc = None
        for base in self._base_variants():
            try:
                return func(base)
            except Exception as exc:  # pylint: disable=broad-except
                last_exc = exc
        if last_exc:
            raise last_exc

    def _fetch_json_any(self, path: str, headers: Optional[Dict[str, str]] = None):
        return self._attempt_bases(
            lambda base: fetch_json(base, path, headers=headers)
        )

    def _post_json_any(
        self,
        path: str,
        payload: Dict[str, Any],
        headers: Optional[Dict[str, str]] = None,
    ):
        return self._attempt_bases(
            lambda base: post_json(base, path, payload, headers=headers)
        )

    def _send_request_any(
        self,
        path: str,
        method: str,
        headers: Optional[Dict[str, str]] = None,
        data: Optional[bytes] = None,
    ) -> None:
        return self._attempt_bases(
            lambda base: send_request(base, path, method, headers=headers, data=data)
        )

    def _auto_headers(self, source: str) -> Optional[Dict[str, str]]:
        return {"X-TUR-Auto-Refresh": "1"} if source == "auto" else None

    def _request_headers(self, source: str) -> Dict[str, str]:
        headers: Dict[str, str] = {}
        auto = self._auto_headers(source)
        if auto:
            headers.update(auto)
        return headers

    def _load_preferences(self) -> None:
        if not PREFS_FILE.exists():
            return
        try:
            data = json.loads(PREFS_FILE.read_text(encoding="utf-8"))
        except Exception:
            return
        self.refresh_seconds = max(
            float(data.get("refresh", self.refresh_seconds)), MIN_REFRESH_SECONDS
        )
        self.auto_refresh_enabled = data.get("auto_refresh", False)
        self.local_port = int(data.get("local_port", self.local_port))
        self.log_refresh_seconds = max(
            float(data.get("log_refresh", self.log_refresh_seconds)), 0.5
        )
        self.auto_log_refresh = data.get("auto_log_refresh", self.auto_log_refresh)

    def _save_preferences(self) -> None:
        data = {
            "refresh": self.refresh_seconds,
            "auto_refresh": self.auto_refresh_checkbox.isChecked()
            if hasattr(self, "auto_refresh_checkbox")
            else self.auto_refresh_enabled,
            "local_port": self.local_port,
            "log_refresh": self.log_refresh_seconds,
            "auto_log_refresh": self.auto_log_refresh,
        }
        try:
            PREFS_FILE.write_text(json.dumps(data, indent=2), encoding="utf-8")
        except Exception:
            pass

    def _toggle_auto_refresh(self, checked: bool) -> None:
        self.auto_refresh_enabled = checked
        if checked:
            self.refresh_timer.start()
            self._refresh_health("manual")
            self._refresh_users("manual")
            self._refresh_validations("manual")
        else:
            self.refresh_timer.stop()
        self._save_preferences()

    def _local_port_changed(self, value: int) -> None:
        self.local_port = int(value)
        self._update_base_label()
        self._save_preferences()
        self._sync_server_status()

    def _start_local_server(self) -> None:
        self.controller.start(self.local_port)
        self._sync_server_status()

    def _stop_local_server(self) -> None:
        self.controller.stop()
        self._sync_server_status()

    def _update_base_label(self) -> None:
        if hasattr(self, "base_display"):
            self.base_display.setText(self._local_base_url())

    def _sync_server_status(self) -> None:
        if not hasattr(self, "server_status"):
            return
        running = self.controller.is_running
        base = self._local_base_url()
        status = "running" if running else "stopped"
        self.server_status.setText(f"Server: {status} ({base})")
        if hasattr(self, "start_local_btn"):
            self.start_local_btn.setEnabled(not running)
        if hasattr(self, "stop_local_btn"):
            self.stop_local_btn.setEnabled(running)
        self._update_base_label()

    def _update_refresh_interval(self, value: float) -> None:
        self.refresh_seconds = max(float(value), MIN_REFRESH_SECONDS)
        self.refresh_timer.setInterval(int(self.refresh_seconds * 1000))
        self._save_preferences()

    def _update_log_refresh_interval(self, value: float) -> None:
        self.log_refresh_seconds = max(float(value), 0.5)
        self.server_log_timer.setInterval(int(self.log_refresh_seconds * 1000))
        self._save_preferences()

    def _toggle_server_log_auto(self, checked: bool) -> None:
        self.auto_log_refresh = checked
        if checked:
            self.server_log_timer.start()
            self._refresh_server_logs("manual")
        else:
            self.server_log_timer.stop()
        self._save_preferences()

    def _start_simulation(self) -> None:
        if self.simulation_running:
            return
        if not self.users_payload:
            self._refresh_users("manual")
            if not self.users_payload:
                QtWidgets.QMessageBox.information(
                    self, "Simulation", "Load users first."
                )
                return
        if not self.users_payload:
            self._refresh_users("manual")
            if not self.users_payload:
                QtWidgets.QMessageBox.information(
                    self, "Simulation", "Load users first."
                )
                return
        self._seed_simulated_positions()
        self.simulation_stop = threading.Event()
        self.simulation_running = True
        self.simulation_start_btn.setEnabled(False)
        self.simulation_stop_btn.setEnabled(True)
        self._set_simulation_lockouts(True)
        self._update_simulation_status("running")
        self.simulation_thread = threading.Thread(
            target=self._simulation_loop, daemon=True
        )
        self.simulation_thread.start()

    def _stop_simulation(self) -> None:
        if not self.simulation_running:
            return
        self.simulation_stop.set()
        if self.simulation_thread:
            self.simulation_thread.join(timeout=2)
        self.simulation_thread = None
        self.simulation_running = False
        self.simulation_start_btn.setEnabled(True)
        self.simulation_stop_btn.setEnabled(False)
        self._set_simulation_lockouts(False)
        self._update_simulation_status("stopped")

    def _update_simulation_status(self, state: str) -> None:
        if hasattr(self, "simulation_status_label"):
            self.simulation_status_label.setText(f"Simulation: {state}")
        self.event_queue.put(("simulation_update", None))

    def _simulation_loop(self) -> None:
        while not self.simulation_stop.is_set():
            users = list(self.users_payload)
            if not users:
                time.sleep(self.simulation_interval_spin.value())
                continue
            for user in users:
                if self.simulation_stop.is_set():
                    break
                user_id = user.get("id")
                location = user.get("location") or {}
                if user_id is None:
                    continue
                sim_entry = self.simulated_positions.setdefault(
                    int(user_id),
                    {
                        "latitude": float(location.get("latitude") or random.uniform(*BALTIMORE_LAT_RANGE)),
                        "longitude": float(location.get("longitude") or random.uniform(*BALTIMORE_LON_RANGE)),
                        "sentAt": None,
                        "lastLag": None,
                    },
                )
                delta_lat = random.uniform(-0.01, 0.01)
                delta_lon = random.uniform(-0.01, 0.01)
                next_lat = self._clamp(BALTIMORE_LAT_RANGE, sim_entry["latitude"] + delta_lat)
                next_lon = self._clamp(BALTIMORE_LON_RANGE, sim_entry["longitude"] + delta_lon)
                payload = json.dumps({"latitude": next_lat, "longitude": next_lon}).encode(
                    "utf-8"
                )
                headers = self._request_headers("manual")
                headers["Content-Type"] = "application/json"
                try:
                    start = time.time()
                    self._send_request_any(
                        f"/users/{user_id}/location",
                        "PATCH",
                        headers=headers,
                        data=payload,
                    )
                    elapsed = time.time() - start
                    sim_entry["latitude"] = next_lat
                    sim_entry["longitude"] = next_lon
                    sim_entry["sentAt"] = None
                    sim_entry["lastLag"] = elapsed
                    self.queue_log(
                        f"Sim move user {user_id} -> ({next_lat:.5f}, {next_lon:.5f})"
                    )
                except Exception as exc:  # pylint: disable=broad-except
                    self.queue_log(f"Sim move failed for user {user_id}: {exc}")
            self.event_queue.put(("simulation_update", None))
            self.event_queue.put(("users_refresh", None))
            interval = max(float(self.simulation_interval_spin.value()), 0.1)
            time.sleep(interval)

    def _clamp(self, bounds: Tuple[float, float], value: float) -> float:
        low, high = bounds
        return min(max(value, low), high)

    def _seed_simulated_positions(self) -> None:
        for user in self.users_payload:
            user_id = user.get("id")
            if user_id is None:
                continue
            location = user.get("location") or {}
            self.simulated_positions[int(user_id)] = {
                "latitude": float(location.get("latitude") or random.uniform(*BALTIMORE_LAT_RANGE)),
                "longitude": float(location.get("longitude") or random.uniform(*BALTIMORE_LON_RANGE)),
                "sentAt": None,
                "lastLag": None,
            }
        self.event_queue.put(("simulation_update", None))

    def _set_simulation_lockouts(self, locked: bool) -> None:
        button_names = [
            "add_user_btn",
            "quick_add_btn",
            "delete_user_btn",
            "delete_all_users_btn",
            "wipe_btn",
        ]
        for name in button_names:
            widget = getattr(self, name, None)
            if widget:
                widget.setEnabled(not locked)

    def _ensure_not_simulating(self, action: str) -> bool:
        if self.simulation_running:
            QtWidgets.QMessageBox.information(
                self,
                action,
                "Stop the movement simulation before performing this action.",
            )
            return False
        return True

    def queue_log(self, message: str) -> None:
        timestamp = time.strftime("%H:%M:%S")
        self.log_queue.put(f"[{timestamp}] {message}")

    def _process_queues(self) -> None:
        visible_log_lines: List[str] = []
        while True:
            try:
                line = self.log_queue.get_nowait()
            except queue.Empty:
                break
            if self.log_paused:
                self.paused_log_buffer.append(line)
            else:
                visible_log_lines.append(line)
        if visible_log_lines:
            self._append_visible_logs(visible_log_lines)

        update_health = False
        update_users = False
        update_validations = False
        update_messages = False
        update_simulation = False
        update_persistence = False
        update_server_logs = False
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
            elif kind == "messages":
                self.messages_payload = payload
                self.messages_error = None
                update_messages = True
            elif kind == "messages_error":
                self.messages_error = payload
                self.messages_payload = []
                update_messages = True
            elif kind == "persistence_state":
                self.persistence_state = payload if isinstance(payload, dict) else None
                self.persistence_error = None
                update_persistence = True
            elif kind == "persistence_error":
                self.persistence_error = str(payload)
                update_persistence = True
            elif kind == "persistence_refresh":
                self._refresh_persistence_status()
            elif kind == "persistence_toggle_enable":
                if hasattr(self, "persistence_autosave_checkbox"):
                    self.persistence_autosave_checkbox.setEnabled(True)
            elif kind == "persistence_toggle_failed":
                message, revert_value = payload
                self.persistence_error = message
                if hasattr(self, "persistence_autosave_checkbox"):
                    self.persistence_autosave_checkbox.blockSignals(True)
                    self.persistence_autosave_checkbox.setChecked(bool(revert_value))
                    self.persistence_autosave_checkbox.blockSignals(False)
                    self.persistence_autosave_checkbox.setEnabled(True)
                update_persistence = True
            elif kind == "persistence_save_enable":
                if hasattr(self, "persistence_save_btn"):
                    self.persistence_save_btn.setEnabled(True)
            elif kind == "simulation_update":
                update_simulation = True
            elif kind == "server_logs":
                self.server_logs_payload = payload
                self.server_logs_error = None
                update_server_logs = True
            elif kind == "server_logs_error":
                self.server_logs_error = payload
                self.server_logs_payload = []
                update_server_logs = True
            elif kind == "validation_refresh":
                self._refresh_validations("manual")
            elif kind == "users_refresh":
                self._refresh_users("manual")
            elif kind == "messages_refresh":
                self._refresh_conversation("manual")
            elif kind == "add_status":
                self.add_status_label.setText(payload)
            elif kind == "user_tools_status" and hasattr(
                self, "user_tools_status_label"
            ):
                self.user_tools_status_label.setText(f"User tools: {payload}")
            elif kind == "login_status" and hasattr(self, "login_status_label"):
                self.login_status_label.setText(f"Login: {payload}")
            elif kind == "message_status" and hasattr(
                self, "message_status_label"
            ):
                self.message_status_label.setText(f"Messaging: {payload}")
            elif kind == "message_sent" and hasattr(self, "message_body_edit"):
                self.message_body_edit.clear()

        if update_health:
            self._update_health_label()
        if update_users:
            self._update_users_view()
            update_simulation = True
        if update_validations:
            self._update_validations_view()
        if update_messages:
            self._update_messages_view()
        if update_server_logs:
            self._update_server_logs_view()
        if update_simulation:
            self._update_simulation_view()
        if update_persistence:
            self._update_persistence_view()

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
                str(user.get("password", "")),
                full_name,
                "Yes" if user.get("isSharing") else "No",
                "Yes" if user.get("verified") else "No",
                str(location.get("latitude", "")),
                str(location.get("longitude", "")),
            ]
            for col, value in enumerate(data):
                item = QtWidgets.QTableWidgetItem(value)
                self.user_table.setItem(row, col, item)
        self._selected_user_changed()
        self._populate_user_combos()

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
            values = [
                str(record.get("tuId", "")),
                str(record.get("status", "")),
                record.get("submittedAt", "") or "",
                record.get("completedAt", "") or "—",
                "Yes" if record.get("imageUrl") else "No",
            ]
            for col, value in enumerate(values):
                item = QtWidgets.QTableWidgetItem(value)
                self.validation_table.setItem(row, col, item)

    def _update_messages_view(self) -> None:
        if not hasattr(self, "message_table"):
            return
        if self.messages_error:
            self.message_status_label.setText(f"Messaging: {self.messages_error}")
            self.message_table.setRowCount(0)
            return
        user_a, user_b = self.current_message_pair
        pair_text = ""
        if user_a and user_b:
            pair_text = f" ({self._user_display_name(user_a)} ↔ {self._user_display_name(user_b)})"
        self.message_status_label.setText(
            f"Messaging: {len(self.messages_payload)} message(s){pair_text}"
        )
        self.message_table.setRowCount(len(self.messages_payload))
        for row, entry in enumerate(self.messages_payload):
            values = [
                entry.get("timestamp", ""),
                self._user_display_name(entry.get("senderId")),
                self._user_display_name(entry.get("receiverId")),
                entry.get("message", ""),
            ]
            for col, value in enumerate(values):
                item = QtWidgets.QTableWidgetItem(str(value))
                if col == 3:
                    item.setFlags(item.flags() | QtCore.Qt.ItemIsSelectable)
                    item.setToolTip(str(value))
                self.message_table.setItem(row, col, item)
        self._update_message_direction_label()

    def _update_simulation_view(self) -> None:
        if not hasattr(self, "simulation_table"):
            return
        rows: List[Tuple[str, str, str, str, str, str, str, str]] = []
        now = time.time()
        for user in self.users_payload:
            user_id = user.get("id")
            if user_id is None:
                continue
            sim_entry = self.simulated_positions.get(int(user_id))
            if not sim_entry:
                location = user.get("location") or {}
                sim_entry = {
                    "latitude": float(location.get("latitude") or random.uniform(*BALTIMORE_LAT_RANGE)),
                    "longitude": float(location.get("longitude") or random.uniform(*BALTIMORE_LON_RANGE)),
                    "sentAt": None,
                    "lastLag": None,
                }
                self.simulated_positions[int(user_id)] = sim_entry
            server_loc = user.get("location") or {}
            server_lat = server_loc.get("latitude")
            server_lon = server_loc.get("longitude")
            sim_lat = sim_entry.get("latitude")
            sim_lon = sim_entry.get("longitude")
            lag_ms = "—"
            if sim_entry.get("lastLag") is not None:
                lag_ms = f"{sim_entry['lastLag'] * 1000:.0f}"
            elif sim_entry.get("sentAt"):
                lag_ms = f"… { (now - sim_entry['sentAt']) * 1000:.0f}"
            rows.append(
                (
                    self._user_display_name(int(user_id)),
                    self._fmt_coord(sim_lat),
                    self._fmt_coord(sim_lon),
                    self._fmt_coord(server_lat),
                    self._fmt_coord(server_lon),
                    self._fmt_diff(server_lat, sim_lat),
                    self._fmt_diff(server_lon, sim_lon),
                    lag_ms,
                )
            )

        self.simulation_table.setRowCount(len(rows))
        for row_idx, values in enumerate(rows):
            for col, value in enumerate(values):
                item = QtWidgets.QTableWidgetItem(value)
                self.simulation_table.setItem(row_idx, col, item)

    def _update_persistence_view(self) -> None:
        if not hasattr(self, "persistence_status_label"):
            return
        if self.persistence_error:
            self.persistence_status_label.setText(
                f"Persistence error: {self.persistence_error}"
            )
            return
        state = self.persistence_state or {}
        autosave = bool(state.get("autosave", True))
        pending = bool(state.get("pending"))
        saving = bool(state.get("saving"))
        if saving:
            text = "Persistence: Saving…"
        elif pending:
            text = "Persistence: Pending"
        else:
            text = "Persistence: Saved"
        self.persistence_status_label.setText(text)
        if hasattr(self, "persistence_autosave_checkbox"):
            self.persistence_autosave_checkbox.blockSignals(True)
            self.persistence_autosave_checkbox.setChecked(autosave)
            self.persistence_autosave_checkbox.blockSignals(False)


    def _update_server_logs_view(self) -> None:
        if not hasattr(self, "server_log_view"):
            return
        if self.server_logs_error:
            self.server_log_status.setText(
                f"Server logs error: {self.server_logs_error}"
            )
            self.server_log_view.setPlainText("")
            return
        count = len(self.server_logs_payload)
        self.server_log_status.setText(f"Server logs: {count} entries")
        lines = []
        for entry in self.server_logs_payload[-SERVER_LOG_LIMIT:]:
            timestamp = entry.get("timestamp", "")
            message = entry.get("message", "")
            lines.append(f"[{timestamp}] {message}")
        self.server_log_view.setPlainText("\n".join(lines))
        self.server_log_view.verticalScrollBar().setValue(
            self.server_log_view.verticalScrollBar().maximum()
        )

    def closeEvent(self, event):  # type: ignore[override]
        self._stop_simulation()
        self.controller.ensure_stopped()
        self._save_preferences()
        event.accept()

    def _toggle_log_pause(self, checked: bool) -> None:
        self.log_paused = checked
        self.log_pause_btn.setText("Resume Logs" if checked else "Pause Logs")
        if not checked and self.paused_log_buffer:
            buffered = self.paused_log_buffer[:]
            self.paused_log_buffer.clear()
            self._append_visible_logs(buffered)

    def _append_visible_logs(self, lines: List[str]) -> None:
        if not lines:
            return
        for line in lines:
            self.log_lines.append(line)
        self.log_output.setPlainText("\n".join(self.log_lines))
        self.log_output.verticalScrollBar().setValue(
            self.log_output.verticalScrollBar().maximum()
        )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="PyQt control panel for running TURServer locally."
    )
    parser.add_argument(
        "--refresh",
        type=float,
        default=30,
        help=(
            "Auto-refresh interval in seconds (default: %(default)s). "
            "Minimum is 0.05s (~20 Hz)."
        ),
    )
    parser.add_argument(
        "--log-refresh",
        type=float,
        default=DEFAULT_LOG_REFRESH_SECONDS,
        help="Server log auto-refresh interval in seconds (default: %(default)s).",
    )
    parser.add_argument(
        "--server-dir",
        type=Path,
        default=DEFAULT_SERVER_DIR,
        help="Directory containing package.json/server.js (default: %(default)s).",
    )
    parser.add_argument(
        "--local-port",
        type=int,
        default=3000,
        help="Port to use when running the local server (default: %(default)s).",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    app = QtWidgets.QApplication([])
    panel = ControlPanel(args)
    panel.show()
    app.exec_()


if __name__ == "__main__":
    main()
