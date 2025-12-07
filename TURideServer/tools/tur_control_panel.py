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
import math
import os
import queue
import random
import threading
import time
import subprocess
import sys
from collections import deque
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple
from urllib import error, request

from PyQt5 import QtCore, QtGui, QtWidgets
try:
    from PyQt5 import QtWebEngineWidgets  # type: ignore
    WEB_ENGINE_AVAILABLE = True
except Exception:
    WEB_ENGINE_AVAILABLE = False
import osmnx as ox

MIN_REFRESH_SECONDS = 1 / 20  # 50ms, i.e., 20 Hz minimum
PREFS_FILE = Path.home() / ".tur_control_panel.json"
DEFAULT_LOG_REFRESH_SECONDS = 5.0
DEFAULT_SERVER_DIR = Path(__file__).resolve().parent.parent
MAP_RENDER_MAX_FPS = 30.0  # cap UI map re-rendering to reduce flashing/CPU
# Towson-focused box to keep random sims nearby
BALTIMORE_LAT_RANGE = (39.38, 39.41)
BALTIMORE_LON_RANGE = (-76.63, -76.58)
FIRST_NAMES = ["Grace", "Katherine", "Virginia", "Thurgood", "Billie", "Bobby", "Jal"]
LAST_NAMES = ["Hopper", "Johnson", "Hall", "Marshall", "Holiday", "Bobby", "Irani"]
SERVER_LOG_LIMIT = 400
GRAPH_PATH = Path(__file__).resolve().parent / "data" / "baltimore_drive.graphml"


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
        self.resize(1280, 800)
        icon_path = Path(__file__).resolve().parent.parent / "images" / "TURServer_ICON.png"
        if icon_path.exists():
            self.setWindowIcon(QtGui.QIcon(str(icon_path)))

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
        self.conv_list_payload: List[Dict[str, Any]] = []
        self.conv_list_error: Optional[str] = None
        self.conv_thread_payload: List[Dict[str, Any]] = []
        self.conv_thread_error: Optional[str] = None
        self.conv_partner_id: Optional[int] = None
        self.conv_direction_primary = True
        self.login_status_payload: Dict[int, Dict[str, Any]] = {}
        self.rides_payload: List[Dict[str, Any]] = []
        self.rides_error: Optional[str] = None
        self.ride_history_payload: List[Dict[str, Any]] = []
        self.ride_history_error: Optional[str] = None
        self.events_payload: List[Dict[str, Any]] = []
        self.events_error: Optional[str] = None
        self.current_message_pair: Tuple[Optional[int], Optional[int]] = (None, None)
        self.simulation_running = False
        self.simulation_thread: Optional[threading.Thread] = None
        self.simulation_stop = threading.Event()
        self.simulated_positions: Dict[int, Dict[str, Any]] = {}
        self.persistence_state: Optional[Dict[str, Any]] = None
        self.persistence_error: Optional[str] = None
        self.selected_ride_id: Optional[int] = None
        self.dev_simulations: Dict[int, Dict[str, Any]] = {}
        self.ride_playbacks: Dict[int, Dict[str, Any]] = {}
        self.sharer_wander_state: Dict[int, Dict[str, Any]] = {}
        self.sharer_wander_stop = threading.Event()
        self.sharer_wander_thread: Optional[threading.Thread] = None
        self.login_pulse_timer: Optional[QtCore.QTimer] = None
        self.login_pulse_running = False
        self.login_single_pulse_timer: Optional[QtCore.QTimer] = None
        self.login_single_pulse_user: Optional[int] = None
        self.dev_flags: Dict[int, bool] = {}
        self.events_payload: List[Dict[str, Any]] = []
        self.events_error: Optional[str] = None
        self.ride_history_payload: List[Dict[str, Any]] = []
        self.ride_history_error: Optional[str] = None
        self._table_widgets: List[QtWidgets.QTableWidget] = []
        self.tables_expanded = False
        self.table_rows_compact = 10
        self.table_rows_expanded = 20
        self._graph = None
        self.graph_error: Optional[str] = None
        self.loading_flags: set[str] = set()
        self._last_map_render_ts: float = 0.0
        self._map_initialized = False
        self._map_ready = False
        self.server_logs_enabled = False
        self.controller = ServerController(self.server_dir, self.queue_log)
        self.auto_start_server = True
        self._first_sync = True

        self._load_preferences()

        self._build_ui()
        self._wire_timers()
        self._sync_server_status()
        self._populate_user_combos()

    # UI BUILDING ---------------------------------------------------------

    def _register_table(self, table: QtWidgets.QTableWidget) -> None:
        self._table_widgets.append(table)
        self._apply_table_height(table)

    def _apply_table_height(self, table: QtWidgets.QTableWidget) -> None:
        if table is None:
            return
        rows = self.table_rows_expanded if self.tables_expanded else self.table_rows_compact
        height = table.verticalHeader().defaultSectionSize() * rows + 40
        table.setMaximumHeight(height)
        table.setMinimumHeight(height)

    def _toggle_tables_expanded(self, checked: bool) -> None:
        self.tables_expanded = checked
        for tbl in getattr(self, "_table_widgets", []):
            self._apply_table_height(tbl)

    def _build_ui(self) -> None:
        # container used only to create widgets; final layout built later
        form_container = QtWidgets.QWidget()
        form_layout = QtWidgets.QVBoxLayout(form_container)
        form_layout.setContentsMargins(12, 12, 12, 12)
        form_layout.setSpacing(10)

        # Instantiate shared widgets (used later when rebuilding pages)
        self.validation_status_combo = QtWidgets.QComboBox()
        self.validation_status_combo.addItems(["Pending", "Approved", "Rejected", "All"])
        self.validation_image_filter = QtWidgets.QComboBox()
        self.validation_image_filter.addItems(["All", "With image", "No image"])
        self.validation_refresh_btn = QtWidgets.QPushButton("Refresh validations")
        self.generate_requests_btn = QtWidgets.QPushButton("Generate missing requests")
        self.validation_status = QtWidgets.QLabel("Validations: —")
        self.validation_table = QtWidgets.QTableWidget()
        self.validation_table.setColumnCount(5)
        self.validation_table.setHorizontalHeaderLabels(
            ["TU Id", "Status", "Submitted", "Completed", "Image"]
        )
        self.validation_table.horizontalHeader().setSectionResizeMode(QtWidgets.QHeaderView.Stretch)
        self._register_table(self.validation_table)
        self.view_validation_image_btn = QtWidgets.QPushButton("View request image")
        self.view_validation_image_btn.clicked.connect(self._view_validation_image)
        self.validation_approve_btn = QtWidgets.QPushButton("Approve")
        self.validation_approve_btn.clicked.connect(lambda: self._decide_validation(True))
        self.validation_approve_all_btn = QtWidgets.QPushButton("Approve all")
        self.validation_approve_all_btn.clicked.connect(lambda: self._decide_all_validations(True))
        self.validation_reject_btn = QtWidgets.QPushButton("Reject")
        self.validation_reject_btn.clicked.connect(lambda: self._decide_validation(False))
        self.delete_request_btn = QtWidgets.QPushButton("Delete selected request")
        self.delete_request_btn.clicked.connect(self._delete_selected_request)
        self.delete_all_requests_btn = QtWidgets.QPushButton("Delete all requests")
        self.delete_all_requests_btn.clicked.connect(self._delete_all_requests)

        self.user_refresh_btn = QtWidgets.QPushButton("Refresh users")
        self.user_status = QtWidgets.QLabel("Users: —")
        self.user_table = QtWidgets.QTableWidget()
        self.user_table.setColumnCount(11)
        self.user_table.setHorizontalHeaderLabels(
            ["ID", "TU Id", "Password", "Name", "Sharing", "Verified", "Dev", "Logged in", "Sim", "Latitude", "Longitude"]
        )
        self.user_table.horizontalHeader().setSectionResizeMode(QtWidgets.QHeaderView.Interactive)
        self._register_table(self.user_table)
        self.view_user_image_btn = QtWidgets.QPushButton("View profile image")
        self.delete_user_btn = QtWidgets.QPushButton("Delete selected user")
        self.delete_all_users_btn = QtWidgets.QPushButton("Delete all users")
        self.delete_user_btn.clicked.connect(self._delete_selected_user)
        self.delete_all_users_btn.clicked.connect(self._delete_all_users)
        self.wipe_btn = QtWidgets.QPushButton("Fresh wipe (reset seed data)")
        self.wipe_btn.setStyleSheet("color: red;")

        self.server_log_refresh_btn = QtWidgets.QPushButton("Refresh logs")
        self.server_log_interval = QtWidgets.QDoubleSpinBox()
        self.server_log_interval.setDecimals(1)
        self.server_log_interval.setSingleStep(0.5)
        self.server_log_interval.setRange(0.5, 120)
        self.server_log_interval.setValue(self.log_refresh_seconds)
        self.server_log_auto_checkbox = QtWidgets.QCheckBox("Auto")
        self.server_log_auto_checkbox.setChecked(self.auto_log_refresh)
        self.log_filter_info = QtWidgets.QCheckBox("Info")
        self.log_filter_info.setChecked(True)
        self.log_filter_warn = QtWidgets.QCheckBox("Warn")
        self.log_filter_warn.setChecked(True)
        self.log_filter_error = QtWidgets.QCheckBox("Error")
        self.log_filter_error.setChecked(True)
        self.log_filter_other = QtWidgets.QCheckBox("Other")
        self.log_filter_other.setChecked(True)
        self.log_filter_login = QtWidgets.QCheckBox("Login")
        self.log_filter_login.setChecked(True)
        self.log_filter_rides = QtWidgets.QCheckBox("Rides")
        self.log_filter_rides.setChecked(True)
        self.server_log_status = QtWidgets.QLabel("Server logs: —")
        self.server_log_view = QtWidgets.QPlainTextEdit()
        self.server_log_view.setReadOnly(True)
        self.server_log_view.setLineWrapMode(QtWidgets.QPlainTextEdit.NoWrap)
        self.server_log_view.setCenterOnScroll(True)
        self.log_pause_btn = QtWidgets.QPushButton("Pause Logs")
        self.log_pause_btn.setCheckable(True)
        self.log_output = QtWidgets.QPlainTextEdit()
        self.log_output.setReadOnly(True)
        self.log_output.setLineWrapMode(QtWidgets.QPlainTextEdit.NoWrap)
        self.log_output.setCenterOnScroll(True)

        # Login controls (used in Users page)
        self.login_tu_edit = QtWidgets.QLineEdit()
        self.login_password_edit = QtWidgets.QLineEdit()
        self.login_password_edit.setEchoMode(QtWidgets.QLineEdit.Password)
        self.login_btn = QtWidgets.QPushButton("Test /login")
        self.login_btn.clicked.connect(self._login_test)
        self.login_status_label = QtWidgets.QLabel("Login: —")
        self.auto_start_server = True

        # Wire common signals
        self.validation_status_combo.currentIndexChanged.connect(
            lambda _=None: self._refresh_validations("manual")
        )
        self.validation_image_filter.currentIndexChanged.connect(
            lambda _=None: self._refresh_validations("manual")
        )
        self.validation_refresh_btn.clicked.connect(lambda: self._refresh_validations("manual"))
        self.generate_requests_btn.clicked.connect(self._generate_missing_requests)
        self.user_refresh_btn.clicked.connect(lambda: self._refresh_users("manual"))
        self.server_log_refresh_btn.clicked.connect(lambda: self._refresh_server_logs("manual"))
        self.server_log_interval.valueChanged.connect(self._update_log_refresh_interval)
        self.server_log_auto_checkbox.toggled.connect(self._toggle_server_log_auto)
        self.log_filter_info.toggled.connect(lambda _=None: (self._update_server_logs_view(), self._refresh_client_log_view()))
        self.log_filter_warn.toggled.connect(lambda _=None: (self._update_server_logs_view(), self._refresh_client_log_view()))
        self.log_filter_error.toggled.connect(lambda _=None: (self._update_server_logs_view(), self._refresh_client_log_view()))
        self.log_filter_other.toggled.connect(lambda _=None: (self._update_server_logs_view(), self._refresh_client_log_view()))
        self.log_filter_login.toggled.connect(lambda _=None: self._refresh_client_log_view())
        self.log_filter_rides.toggled.connect(lambda _=None: self._refresh_client_log_view())
        self.log_pause_btn.toggled.connect(self._toggle_log_pause)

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
        self.simulated_checkbox = QtWidgets.QCheckBox("Include simulated")
        action_row.addWidget(self.simulated_checkbox)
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
        self.add_simulated_checkbox = QtWidgets.QCheckBox("Simulated (hidden)")
        add_layout.addWidget(self.add_verified_checkbox, 4, 0)
        add_layout.addWidget(self.add_sharing_checkbox, 4, 1)
        add_layout.addWidget(self.add_request_checkbox, 4, 2)
        add_layout.addWidget(self.add_simulated_checkbox, 4, 3)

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
        login_layout.addWidget(self._detach(self.login_tu_edit), 0, 1)
        login_layout.addWidget(QtWidgets.QLabel("Password:"), 0, 2)
        login_layout.addWidget(self._detach(self.login_password_edit), 0, 3)
        login_layout.addWidget(self._detach(self.login_btn), 0, 4)
        login_layout.addWidget(self._detach(self.login_status_label), 1, 0, 1, 5)
        login_section.setContentLayout(login_layout)
        form_layout.addWidget(login_section)

        # Server side panel content (collapsible)
        server_section = CollapsibleSection("Server Controls", expanded=True)
        server_box = QtWidgets.QVBoxLayout()
        server_box.setSpacing(8)
        cfg_row = QtWidgets.QHBoxLayout()
        cfg_row.addWidget(QtWidgets.QLabel("Refresh (s):"))
        self.refresh_spin.setFixedWidth(90)
        cfg_row.addWidget(self._detach(self.refresh_spin))
        cfg_row.addWidget(self._detach(self.auto_refresh_checkbox))
        cfg_row.addStretch()
        server_box.addLayout(cfg_row)

        port_row = QtWidgets.QGridLayout()
        port_row.addWidget(QtWidgets.QLabel("Port:"), 0, 0)
        self.local_port_spin.setFixedWidth(90)
        port_row.addWidget(self._detach(self.local_port_spin), 0, 1)
        port_row.addWidget(self._detach(self.start_local_btn), 0, 2)
        port_row.addWidget(self._detach(self.stop_local_btn), 0, 3)
        server_box.addLayout(port_row)

        base_row = QtWidgets.QHBoxLayout()
        base_row.addWidget(QtWidgets.QLabel("Base URL:"))
        base_row.addWidget(self._detach(self.base_display), 1)
        server_box.addLayout(base_row)

        server_box.addWidget(self._detach(self.server_status))
        server_box.addWidget(self._detach(self.health_status))
        server_box.addWidget(self._detach(self.users_status))

        p_row = QtWidgets.QHBoxLayout()
        p_row.addWidget(self._detach(self.persistence_status_label))
        p_row.addWidget(self._detach(self.persistence_autosave_checkbox))
        p_row.addWidget(self._detach(self.persistence_save_btn))
        p_row.addStretch()
        server_box.addLayout(p_row)

        action_row = QtWidgets.QHBoxLayout()
        action_row.addWidget(self._detach(self.health_btn))
        action_row.addWidget(self._detach(self.users_btn))
        action_row.addStretch()
        server_box.addLayout(action_row)

        filters_row = QtWidgets.QGridLayout()
        filters_row.addWidget(self._detach(self.verified_checkbox), 0, 0)
        filters_row.addWidget(self._detach(self.sharing_checkbox), 0, 1)
        filters_row.addWidget(self._detach(self.simulated_checkbox), 1, 0)
        self.auto_start_checkbox = QtWidgets.QCheckBox("Start server on launch")
        self.auto_start_checkbox.setChecked(self.auto_start_server)
        self.auto_start_checkbox.toggled.connect(self._toggle_auto_start)
        filters_row.addWidget(self.auto_start_checkbox, 1, 1)
        filters_row.setColumnStretch(2, 1)
        server_box.addLayout(filters_row)

        user_health_row = QtWidgets.QHBoxLayout()
        user_health_row.addWidget(QtWidgets.QLabel("User id:"))
        user_health_row.addWidget(self._detach(self.user_id_edit))
        user_health_row.addWidget(self._detach(self.user_health_btn))
        user_health_row.addStretch()
        server_box.addLayout(user_health_row)
        server_section.setContentLayout(server_box)

        user_tools_section = self._detach(tools_section)

        # Build new chrome: side panel + header nav + stacked pages
        self.side_panel = self._build_side_panel(server_section, None, None)
        self.nav_buttons: Dict[str, QtWidgets.QPushButton] = {}
        header_bar = self._build_header_bar()

        self.pages = QtWidgets.QStackedWidget()
        users_page = self._build_users_page()
        sim_page = self._build_simulation_page()
        msg_page = self._build_messaging_tab()
        logs_page = self._build_logs_page()
        events_page = self._build_events_page()

        self.page_order = {
            "users": self.pages.addWidget(users_page),
            "sim": self.pages.addWidget(sim_page),
            "msg": self.pages.addWidget(msg_page),
            "logs": self.pages.addWidget(logs_page),
            "events": self.pages.addWidget(events_page),
        }

        main_container = QtWidgets.QWidget()
        main_layout = QtWidgets.QVBoxLayout(main_container)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)
        main_layout.addWidget(header_bar)
        # Scroll area for body to keep header anchored
        body_scroll = QtWidgets.QScrollArea()
        body_scroll.setWidgetResizable(True)
        body_scroll.setFrameShape(QtWidgets.QFrame.NoFrame)
        body_scroll.setWidget(self.pages)
        main_layout.addWidget(body_scroll, 1)

        root = QtWidgets.QWidget()
        root_layout = QtWidgets.QHBoxLayout(root)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)
        root_layout.addWidget(self.side_panel)
        root_layout.addWidget(main_container, 1)
        self.setCentralWidget(root)
        self._switch_page("users")

        # Global dark + warm yellow theme
        self.setStyleSheet(
            """
            QWidget { background:#0d0d0d; color:#ffffff; }
            QGroupBox { border:1px solid #2b200f; border-radius:6px; margin-top:8px; background:#111; }
            QGroupBox::title { subcontrol-origin: margin; left:10px; padding:2px 4px; color:#f5c542; }
            QLineEdit, QSpinBox, QDoubleSpinBox, QPlainTextEdit, QTextEdit, QComboBox {
                background:#1a1a1a; color:#ffffff; border:1px solid #3a2d14; border-radius:4px;
            }
            QPushButton { background:#1b1b1b; color:#f5c542; border:1px solid #3a2d14; border-radius:6px; padding:8px 12px; }
            QPushButton:hover { border-color:#f5c542; }
            QPushButton:pressed { background:#2b200f; }
            QTabWidget::pane { border:1px solid #2b200f; }
            QHeaderView::section { background:#1a1a1a; color:#f8e6b0; border:1px solid #2b200f; }
            QTableWidget { background:#111; alternate-background-color:#151515; gridline-color:#2b200f; }
            QScrollArea { border:none; }
            """
        )

    # Layout helpers
    def _detach(self, widget: QtWidgets.QWidget) -> QtWidgets.QWidget:
        widget.setParent(None)
        return widget

    def _scroll_to_widget(self, scroll_area: QtWidgets.QScrollArea, widget: QtWidgets.QWidget) -> None:
        if not scroll_area or not widget:
            return
        target = widget.mapTo(scroll_area.widget(), QtCore.QPoint(0, 0))
        scroll_area.verticalScrollBar().setValue(target.y())

    def _build_side_panel(self, server_section, user_tools_section, login_section) -> QtWidgets.QFrame:
        panel = QtWidgets.QFrame()
        panel.setFixedWidth(420)
        panel.setVisible(False)
        panel.setStyleSheet("QFrame { background: #111; border-right: 1px solid #333; }")
        layout = QtWidgets.QVBoxLayout(panel)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(10)
        header_lbl = QtWidgets.QLabel("Server Settings")
        header_lbl.setStyleSheet("font-weight:bold; color:#f5c542;")
        layout.addWidget(header_lbl)
        layout.addWidget(server_section)
        layout.addStretch()
        return panel

    def _build_header_bar(self) -> QtWidgets.QFrame:
        bar = QtWidgets.QFrame()
        bar.setStyleSheet("QFrame { background:#0f0f0f; border-bottom:1px solid #2b200f; }")
        layout = QtWidgets.QHBoxLayout(bar)
        layout.setContentsMargins(18, 20, 18, 20)
        layout.setSpacing(18)
        self.settings_btn = QtWidgets.QPushButton("☰")
        self.settings_btn.setFixedSize(44, 44)
        self.settings_btn.clicked.connect(self._toggle_side_panel)
        layout.addWidget(self.settings_btn)

        logo_path = Path(__file__).resolve().parent.parent / "images" / "TURServer_LOGO2k.png"
        if logo_path.exists():
            self.logo_lbl = QtWidgets.QLabel()
            self.logo_lbl.setStyleSheet("background-color: rgba(0,0,0,0); border: none; margin:0; padding:0;")
            self.logo_lbl.setAttribute(QtCore.Qt.WA_TranslucentBackground, True)
            self.logo_lbl.setAttribute(QtCore.Qt.WA_NoSystemBackground, True)
            self.logo_lbl.setAutoFillBackground(False)
            self.logo_lbl.setContentsMargins(0, 0, 0, 0)
            pix = QtGui.QPixmap(str(logo_path))
            if not pix.isNull():
                pix = pix.scaledToHeight(60, QtCore.Qt.SmoothTransformation)
            self.logo_lbl.setPixmap(pix)
            layout.addWidget(self.logo_lbl)
        else:
            self.logo_lbl = None
            self.logo_shine = None
            self.logo_shine_anim = None

        self.header_start_btn = QtWidgets.QPushButton("▶")
        self.header_start_btn.setFixedSize(44, 44)
        self.header_start_btn.clicked.connect(self._start_local_server)
        layout.addWidget(self.header_start_btn)
        self.header_stop_btn = QtWidgets.QPushButton("■")
        self.header_stop_btn.setFixedSize(44, 44)
        self.header_stop_btn.clicked.connect(self._stop_local_server)
        layout.addWidget(self.header_stop_btn)

        self.server_led = QtWidgets.QLabel()
        self.server_led.setFixedSize(14, 14)
        layout.addWidget(self.server_led)

        self.table_expand_checkbox = QtWidgets.QCheckBox("Expand tables")
        self.table_expand_checkbox.setChecked(self.tables_expanded)
        self.table_expand_checkbox.toggled.connect(self._toggle_tables_expanded)
        layout.addWidget(self.table_expand_checkbox)

        layout.addStretch()
        nav_items = [("Users", "users"), ("Simulation", "sim"), ("Events", "events"), ("Messaging", "msg"), ("Logs", "logs")]
        self.nav_buttons = {}
        for label, key in nav_items:
            btn = QtWidgets.QPushButton(label)
            btn.setCheckable(True)
            btn.clicked.connect(lambda _=None, k=key: self._switch_page(k))
            self.nav_buttons[key] = btn
            layout.addWidget(btn)
        bar.setStyleSheet(
            """
            QFrame { background:#0f0f0f; border-bottom:1px solid #2b200f; }
            QPushButton { background:#1b1b1b; color:#f5c542; padding:10px 16px; border:1px solid #3a2d14; border-radius:10px; }
            QPushButton:hover { border-color:#6fa8ff; background:#1f2a3a; color:#e8f1ff; }
            QPushButton:checked { background:#2b200f; border-color:#f5c542; color:#fce7a3; }
            """
        )
        return bar

    def _switch_page(self, key: str) -> None:
        if key in self.page_order:
            self.pages.setCurrentIndex(self.page_order[key])
        for k, btn in self.nav_buttons.items():
            btn.blockSignals(True)
            btn.setChecked(k == key)
            btn.blockSignals(False)
        # Refresh data when entering a page
        if key == "users":
            self._refresh_users("manual")
            self._refresh_validations("manual")
        elif key == "sim":
            self._refresh_rides("manual")
            self._refresh_users("manual")
            self._update_playback_ui()
        elif key == "msg":
            self._refresh_users("manual", include_all=True)
            self._ensure_conversation_selection()
            self._refresh_conversation("manual")
            # Simple chat view needs convo list
            self._refresh_conversation_list("manual")
        elif key == "logs":
            self._refresh_server_logs("manual")
        self._refresh_health("manual")

    def _toggle_side_panel(self) -> None:
        if hasattr(self, "side_panel") and self.side_panel:
            self.side_panel.setVisible(not self.side_panel.isVisible())

    def _set_led_color(self, color: Optional[str]) -> None:
        if not hasattr(self, "server_led") or not self.server_led:
            return
        if not color:
            self.server_led.setStyleSheet(
                "background: transparent; border: 1px solid #444; border-radius: 7px;"
            )
            if hasattr(self, "server_led_glow") and self.server_led.graphicsEffect():
                self.server_led.setGraphicsEffect(None)
        else:
            glow = 16
            style = f"background: {color}; border: 1px solid {color}; border-radius: 7px;"
            self.server_led.setStyleSheet(style)
            effect = QtWidgets.QGraphicsDropShadowEffect(self.server_led)
            effect.setBlurRadius(glow)
            effect.setOffset(0, 0)
            effect.setColor(QtGui.QColor(255, 255, 255, 200))
            self.server_led.setGraphicsEffect(effect)

    def _update_server_indicator(self) -> None:
        running = self.controller.is_running
        if not running:
            self._set_led_color(None)
            return
        if self.health_error:
            self._set_led_color("#e74c3c")  # red
        elif self.health_payload:
            self._set_led_color("#0000ff")  # blue
        else:
            self._set_led_color("#777")  # indeterminate running

    def _build_users_page(self) -> QtWidgets.QWidget:
        page = QtWidgets.QWidget()
        outer = QtWidgets.QVBoxLayout(page)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        header_row = QtWidgets.QHBoxLayout()
        title = QtWidgets.QLabel("Users")
        title.setStyleSheet("font-size:18px; font-weight:bold; color:#f5c542;")
        header_row.addWidget(title)
        header_row.addStretch()
        outer.addLayout(header_row)

        btn_row = QtWidgets.QHBoxLayout()
        btn_row.setSpacing(12)
        btn_row.addStretch()
        users_tab_btn = QtWidgets.QPushButton("Users")
        validation_tab_btn = QtWidgets.QPushButton("Validation")
        for btn in (users_tab_btn, validation_tab_btn):
            btn.setCheckable(True)
            btn.setMinimumWidth(110)
        users_tab_btn.setChecked(True)
        btn_row.addWidget(users_tab_btn)
        btn_row.addWidget(validation_tab_btn)
        btn_row.addStretch()
        outer.addLayout(btn_row)

        stacked = QtWidgets.QStackedWidget()

        # USERS VIEW
        user_scroll = QtWidgets.QScrollArea()
        user_scroll.setWidgetResizable(True)
        user_scroll.setFrameShape(QtWidgets.QFrame.NoFrame)
        user_inner = QtWidgets.QWidget()
        user_layout = QtWidgets.QVBoxLayout(user_inner)
        user_layout.setContentsMargins(12, 12, 12, 12)
        user_layout.setSpacing(10)

        add_group = QtWidgets.QGroupBox("Add User")
        add_layout = QtWidgets.QGridLayout(add_group)
        add_layout.addWidget(QtWidgets.QLabel("First name:"), 0, 0)
        add_layout.addWidget(self._detach(self.add_first_edit), 0, 1)
        add_layout.addWidget(QtWidgets.QLabel("Last name:"), 0, 2)
        add_layout.addWidget(self._detach(self.add_last_edit), 0, 3)
        add_layout.addWidget(QtWidgets.QLabel("TU Id:"), 1, 0)
        add_layout.addWidget(self._detach(self.add_tu_edit), 1, 1)
        add_layout.addWidget(QtWidgets.QLabel("Password:"), 1, 2)
        add_layout.addWidget(self._detach(self.add_password_edit), 1, 3)
        add_layout.addWidget(QtWidgets.QLabel("Image URL:"), 2, 0)
        add_layout.addWidget(self._detach(self.add_image_edit), 2, 1, 1, 3)
        add_layout.addWidget(QtWidgets.QLabel("Latitude:"), 3, 0)
        add_layout.addWidget(self._detach(self.add_lat_edit), 3, 1)
        add_layout.addWidget(QtWidgets.QLabel("Longitude:"), 3, 2)
        add_layout.addWidget(self._detach(self.add_lon_edit), 3, 3)
        add_layout.addWidget(self._detach(self.add_verified_checkbox), 4, 0)
        add_layout.addWidget(self._detach(self.add_sharing_checkbox), 4, 1)
        add_layout.addWidget(self._detach(self.add_request_checkbox), 4, 2)
        add_layout.addWidget(self._detach(self.add_simulated_checkbox), 4, 3)
        add_layout.addWidget(self._detach(self.add_user_btn), 5, 2)
        quick_row = QtWidgets.QHBoxLayout()
        quick_row.addWidget(self._detach(self.quick_add_btn))
        quick_row.addWidget(QtWidgets.QLabel("Count:"))
        quick_row.addWidget(self._detach(self.quick_add_spin))
        quick_row.addStretch()
        add_layout.addLayout(quick_row, 5, 3)
        add_layout.addWidget(self._detach(self.add_status_label), 6, 0, 1, 4)
        user_layout.addWidget(add_group)

        tools_section = CollapsibleSection("User Management Tools", expanded=False)
        tools_layout = QtWidgets.QGridLayout()
        tools_layout.addWidget(QtWidgets.QLabel("User id:"), 0, 0)
        tools_layout.addWidget(self._detach(self.manage_user_id_edit), 0, 1)
        tools_layout.addWidget(self._detach(self.use_selected_btn), 0, 2)
        tools_layout.addWidget(self._detach(self.toggle_sharing_btn), 1, 0)
        tools_layout.addWidget(self._detach(self.verify_user_btn), 1, 1)
        tools_layout.addWidget(self._detach(self.unverify_user_btn), 1, 2)
        tools_layout.addWidget(QtWidgets.QLabel("Latitude:"), 2, 0)
        tools_layout.addWidget(self._detach(self.manage_lat_edit), 2, 1)
        tools_layout.addWidget(QtWidgets.QLabel("Longitude:"), 2, 2)
        tools_layout.addWidget(self._detach(self.manage_lon_edit), 2, 3)
        tools_layout.addWidget(self._detach(self.update_location_btn), 2, 4)
        self.dev_mark_btn = QtWidgets.QPushButton("Mark as dev")
        self.dev_mark_btn.clicked.connect(lambda: self._set_dev_flag(True))
        tools_layout.addWidget(self.dev_mark_btn, 3, 0)
        self.dev_unmark_btn = QtWidgets.QPushButton("Unmark dev")
        self.dev_unmark_btn.clicked.connect(lambda: self._set_dev_flag(False))
        tools_layout.addWidget(self.dev_unmark_btn, 3, 1)
        tools_layout.addWidget(self._detach(self.user_tools_status_label), 3, 0, 1, 5)
        tools_section.setContentLayout(tools_layout)
        user_layout.addWidget(tools_section)

        login_section = CollapsibleSection("Login Tester", expanded=False)
        login_layout = QtWidgets.QGridLayout()
        login_layout.addWidget(QtWidgets.QLabel("TU Id:"), 0, 0)
        login_layout.addWidget(self._detach(self.login_tu_edit), 0, 1)
        login_layout.addWidget(QtWidgets.QLabel("Password:"), 0, 2)
        login_layout.addWidget(self._detach(self.login_password_edit), 0, 3)
        login_layout.addWidget(self._detach(self.login_btn), 0, 4)
        login_layout.addWidget(self._detach(self.login_status_label), 1, 0, 1, 5)
        login_section.setContentLayout(login_layout)
        user_layout.addWidget(login_section)

        heartbeat_group = CollapsibleSection("Login heartbeat (sim)", expanded=False)
        hb_layout = QtWidgets.QHBoxLayout()
        self.login_pulse_start_btn = QtWidgets.QPushButton("Log ALL users in (start pulse)")
        self.login_pulse_start_btn.clicked.connect(self._start_login_pulse)
        hb_layout.addWidget(self.login_pulse_start_btn)
        self.login_pulse_stop_btn = QtWidgets.QPushButton("Stop ALL pulse")
        self.login_pulse_stop_btn.clicked.connect(self._stop_login_pulse)
        hb_layout.addWidget(self.login_pulse_stop_btn)
        self.login_logout_all_btn = QtWidgets.QPushButton("Log out all users")
        self.login_logout_all_btn.clicked.connect(self._logout_all_users)
        hb_layout.addWidget(self.login_logout_all_btn)
        hb_layout.addStretch()
        hb_container = QtWidgets.QWidget()
        hb_container.setLayout(hb_layout)

        single_row = QtWidgets.QHBoxLayout()
        single_row.addWidget(QtWidgets.QLabel("User id:"))
        self.login_single_id_edit = QtWidgets.QLineEdit()
        self.login_single_id_edit.setPlaceholderText("Use selected")
        self.login_single_id_edit.setFixedWidth(120)
        single_row.addWidget(self.login_single_id_edit)
        self.login_pulse_single_start = QtWidgets.QPushButton("Start single pulse")
        self.login_pulse_single_start.clicked.connect(self._start_single_login_pulse)
        single_row.addWidget(self.login_pulse_single_start)
        self.login_pulse_single_stop = QtWidgets.QPushButton("Stop single pulse")
        self.login_pulse_single_stop.clicked.connect(self._stop_single_login_pulse)
        single_row.addWidget(self.login_pulse_single_stop)
        single_row.addStretch()
        single_container = QtWidgets.QWidget()
        single_container.setLayout(single_row)

        hb_wrapper = QtWidgets.QVBoxLayout()
        hb_wrapper.setContentsMargins(0, 0, 0, 0)
        hb_wrapper.addWidget(hb_container)
        hb_wrapper.addWidget(single_container)
        heartbeat_group.setContentLayout(hb_wrapper)
        user_layout.addWidget(heartbeat_group)

        user_group = QtWidgets.QGroupBox("Users")
        u_layout = QtWidgets.QVBoxLayout(user_group)
        filters = QtWidgets.QHBoxLayout()
        filters.addWidget(QtWidgets.QLabel("Include simulated"))
        self.include_sim_users_checkbox = QtWidgets.QCheckBox()
        self.include_sim_users_checkbox.setChecked(False)
        self.include_sim_users_checkbox.toggled.connect(lambda _=None: self._refresh_users("manual"))
        filters.addWidget(self.include_sim_users_checkbox)
        filters.addWidget(self._detach(self.user_refresh_btn))
        filters.addStretch()
        u_layout.addLayout(filters)
        u_layout.addWidget(self._detach(self.user_status))
        u_layout.addWidget(self._detach(self.user_table))
        btns = QtWidgets.QHBoxLayout()
        btns.addWidget(self._detach(self.view_user_image_btn))
        btns.addWidget(self._detach(self.delete_user_btn))
        btns.addWidget(self._detach(self.delete_all_users_btn))
        btns.addStretch()
        u_layout.addLayout(btns)
        user_layout.addWidget(user_group)

        danger_section = CollapsibleSection("Danger Zone", expanded=False)
        danger_layout = QtWidgets.QHBoxLayout()
        danger_layout.addWidget(self._detach(self.wipe_btn))
        danger_layout.addStretch()
        danger_section.setContentLayout(danger_layout)
        user_layout.addWidget(danger_section)
        user_layout.addStretch()
        user_scroll.setWidget(user_inner)
        stacked.addWidget(user_scroll)

        # VALIDATION VIEW
        validation_scroll = QtWidgets.QScrollArea()
        validation_scroll.setWidgetResizable(True)
        validation_scroll.setFrameShape(QtWidgets.QFrame.NoFrame)
        validation_inner = QtWidgets.QWidget()
        val_layout = QtWidgets.QVBoxLayout(validation_inner)
        val_layout.setContentsMargins(12, 12, 12, 12)
        val_layout.setSpacing(10)

        validation_group = QtWidgets.QGroupBox("Validation Queue")
        v_layout = QtWidgets.QVBoxLayout(validation_group)
        controls_row = QtWidgets.QHBoxLayout()
        controls_row.addWidget(QtWidgets.QLabel("Status:"))
        controls_row.addWidget(self._detach(self.validation_status_combo))
        controls_row.addWidget(QtWidgets.QLabel("Image:"))
        controls_row.addWidget(self._detach(self.validation_image_filter))
        controls_row.addWidget(self._detach(self.validation_refresh_btn))
        controls_row.addWidget(self._detach(self.generate_requests_btn))
        controls_row.addStretch()
        v_layout.addLayout(controls_row)
        v_layout.addWidget(self._detach(self.validation_status))
        self.validation_table.itemSelectionChanged.connect(self._selected_validation_changed)
        v_layout.addWidget(self._detach(self.validation_table))
        actions_row = QtWidgets.QHBoxLayout()
        actions_row.addWidget(self._detach(self.view_validation_image_btn))
        actions_row.addWidget(self._detach(self.validation_approve_btn))
        actions_row.addWidget(self._detach(self.validation_approve_all_btn))
        actions_row.addWidget(self._detach(self.validation_reject_btn))
        actions_row.addWidget(self._detach(self.delete_request_btn))
        actions_row.addWidget(self._detach(self.delete_all_requests_btn))
        actions_row.addStretch()
        v_layout.addLayout(actions_row)
        # ID card panel
        self.validation_card = QtWidgets.QFrame()
        card_layout = QtWidgets.QHBoxLayout(self.validation_card)
        card_layout.setContentsMargins(8, 4, 8, 4)
        card_layout.setSpacing(10)
        self.validation_image_label = QtWidgets.QLabel("No image")
        self.validation_image_label.setFixedSize(160, 120)
        self.validation_image_label.setAlignment(QtCore.Qt.AlignCenter)
        self.validation_image_label.setStyleSheet("border:1px solid #3a2d14; background:#1a1a1a; color:#777;")
        self.validation_text_label = QtWidgets.QLabel("Select a validation entry")
        self.validation_text_label.setStyleSheet("font-weight:bold; color:#f5c542;")
        self.validation_text_label.setWordWrap(True)
        self.validation_loading = QtWidgets.QProgressBar()
        self.validation_loading.setRange(0, 0)
        self.validation_loading.setFixedHeight(8)
        self.validation_loading.setTextVisible(False)
        self.validation_loading.setVisible(False)
        self.validation_loading.setStyleSheet(
            "QProgressBar { border:1px solid #3a2d14; border-radius:4px; background:#1b1b1b; }"
            "QProgressBar::chunk { background:#f5c542; }"
        )
        card_layout.addWidget(self.validation_image_label)
        card_layout.addWidget(self.validation_text_label, 1)
        card_layout.addWidget(self.validation_loading)
        v_layout.addWidget(self.validation_card)
        val_layout.addWidget(validation_group)
        val_layout.addStretch()
        validation_scroll.setWidget(validation_inner)
        stacked.addWidget(validation_scroll)

        def switch_to_users():
            stacked.setCurrentIndex(0)
            users_tab_btn.setChecked(True)
            validation_tab_btn.setChecked(False)

        def switch_to_validation():
            stacked.setCurrentIndex(1)
            users_tab_btn.setChecked(False)
            validation_tab_btn.setChecked(True)

        users_tab_btn.clicked.connect(lambda checked: switch_to_users() if checked else None)
        validation_tab_btn.clicked.connect(lambda checked: switch_to_validation() if checked else None)

        outer.addWidget(stacked, 1)
        self._update_playback_ui()
        return page

    def _build_simulation_page(self) -> QtWidgets.QWidget:
        page = QtWidgets.QWidget()
        outer = QtWidgets.QVBoxLayout(page)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        scroll = QtWidgets.QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QtWidgets.QFrame.NoFrame)
        inner = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(inner)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(10)
        ride_tab = self._build_ride_tab()
        dev_ride_tab = self._build_dev_ride_tab()
        header_row = QtWidgets.QHBoxLayout()
        title = QtWidgets.QLabel("Simulation")
        title.setStyleSheet("font-size:18px; font-weight:bold; color:#f5c542;")
        header_row.addWidget(title)
        header_row.addStretch()
        layout.addLayout(header_row)
        jump_row = QtWidgets.QHBoxLayout()
        jump_row.setSpacing(12)
        jump_row.addStretch()
        jump_manual = QtWidgets.QPushButton("Manual entry")
        jump_manual.clicked.connect(lambda: self._scroll_to_widget(scroll, getattr(self, "ride_search_group", ride_tab)))
        jump_row.addWidget(jump_manual)
        jump_actions = QtWidgets.QPushButton("Sharer actions")
        jump_actions.clicked.connect(lambda: self._scroll_to_widget(scroll, getattr(self, "ride_actions_group", ride_tab)))
        jump_row.addWidget(jump_actions)
        jump_controls = QtWidgets.QPushButton("Play / pause")
        jump_controls.clicked.connect(lambda: self._scroll_to_widget(scroll, getattr(self, "ride_controls_row", ride_tab)))
        jump_row.addWidget(jump_controls)
        jump_view = QtWidgets.QPushButton("View")
        jump_view.clicked.connect(lambda: self._scroll_to_widget(scroll, getattr(self, "ride_view_stack", ride_tab)))
        jump_row.addWidget(jump_view)
        jump_dev = QtWidgets.QPushButton("Dev rides")
        jump_dev.clicked.connect(lambda: self._scroll_to_widget(scroll, dev_ride_tab))
        jump_row.addWidget(jump_dev)
        jump_row.addStretch()
        layout.addLayout(jump_row)

        layout.addWidget(ride_tab, 1)
        layout.addWidget(dev_ride_tab)
        scroll.setWidget(inner)
        outer.addWidget(scroll)
        return page

    def _build_logs_page(self) -> QtWidgets.QWidget:
        tab = QtWidgets.QWidget()
        outer = QtWidgets.QVBoxLayout(tab)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        scroll = QtWidgets.QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QtWidgets.QFrame.NoFrame)
        inner = QtWidgets.QWidget()
        log_layout = QtWidgets.QVBoxLayout(inner)
        log_layout.setContentsMargins(12, 12, 12, 12)
        log_layout.setSpacing(10)

        logs_group = QtWidgets.QGroupBox("Logs")
        logs_group_layout = QtWidgets.QVBoxLayout(logs_group)
        controls = QtWidgets.QHBoxLayout()
        controls.addWidget(QtWidgets.QLabel("Show:"))
        controls.addWidget(self._detach(self.log_filter_info))
        controls.addWidget(self._detach(self.log_filter_warn))
        controls.addWidget(self._detach(self.log_filter_error))
        controls.addWidget(self._detach(self.log_filter_other))
        controls.addWidget(self._detach(self.log_filter_login))
        controls.addWidget(self._detach(self.log_filter_rides))
        controls.addStretch()
        controls.addWidget(self._detach(self.log_pause_btn))
        logs_group_layout.addLayout(controls)
        logs_group_layout.addWidget(self._detach(self.log_output), 1)
        log_layout.addWidget(logs_group, 1)
        header_row = QtWidgets.QHBoxLayout()
        title = QtWidgets.QLabel("Logs")
        title.setStyleSheet("font-size:18px; font-weight:bold; color:#f5c542;")
        header_row.addWidget(title)
        header_row.addStretch()
        log_layout.insertLayout(0, header_row)
        # Ride history appended to logs page for visibility alongside log stream.
        history_group = QtWidgets.QGroupBox("Ride history")
        hist_layout = QtWidgets.QVBoxLayout(history_group)
        hist_actions = QtWidgets.QHBoxLayout()
        self.ride_history_refresh_btn = QtWidgets.QPushButton("Refresh history")
        self.ride_history_refresh_btn.clicked.connect(lambda: self._refresh_ride_history("manual"))
        hist_actions.addWidget(self.ride_history_refresh_btn)
        hist_actions.addStretch()
        hist_layout.addLayout(hist_actions)
        self.ride_history_table = QtWidgets.QTableWidget()
        self.ride_history_table.setColumnCount(8)
        self.ride_history_table.setHorizontalHeaderLabels(
            ["ID", "Status", "Rider", "Sharer", "Price", "Created", "Updated", "Done/Canceled"]
        )
        self.ride_history_table.horizontalHeader().setSectionResizeMode(
            QtWidgets.QHeaderView.Stretch
        )
        self.ride_history_table.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        self._register_table(self.ride_history_table)
        hist_layout.addWidget(self.ride_history_table)
        log_layout.addWidget(history_group)
        scroll.setWidget(inner)
        outer.addWidget(scroll)
        return tab

    def _build_dev_ride_tab(self) -> QtWidgets.QWidget:
        tab = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(tab)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(10)

        header = QtWidgets.QLabel("Dev ride simulation")
        header.setStyleSheet("font-size:16px; font-weight:bold; color:#f5c542;")
        layout.addWidget(header)

        controls = QtWidgets.QHBoxLayout()
        self.dev_assign_driver_btn = QtWidgets.QPushButton("Assign driver to dev rider")
        self.dev_assign_driver_btn.clicked.connect(self._dev_assign_driver)
        controls.addWidget(self.dev_assign_driver_btn)
        self.dev_pickup_btn = QtWidgets.QPushButton("Simulate pick up")
        self.dev_pickup_btn.clicked.connect(self._dev_sim_pickup)
        controls.addWidget(self.dev_pickup_btn)
        self.dev_finish_btn = QtWidgets.QPushButton("Confirm arrival / finish")
        self.dev_finish_btn.clicked.connect(self._dev_sim_finish)
        controls.addWidget(self.dev_finish_btn)
        controls.addStretch()
        layout.addLayout(controls)

        driver_row = QtWidgets.QHBoxLayout()
        driver_row.addWidget(QtWidgets.QLabel("Dev rider id:"))
        self.dev_rider_id_edit = QtWidgets.QLineEdit()
        self.dev_rider_id_edit.setPlaceholderText("Select dev rider below")
        driver_row.addWidget(self.dev_rider_id_edit)
        driver_row.addWidget(QtWidgets.QLabel("Driver id:"))
        self.dev_driver_id_edit = QtWidgets.QLineEdit()
        self.dev_driver_id_edit.setPlaceholderText("Select dev sharer below")
        driver_row.addWidget(self.dev_driver_id_edit)
        layout.addLayout(driver_row)

        tables = QtWidgets.QHBoxLayout()
        self.dev_rider_table = QtWidgets.QTableWidget()
        self.dev_rider_table.setColumnCount(3)
        self.dev_rider_table.setHorizontalHeaderLabels(["ID", "Name", "Status"])
        self.dev_rider_table.horizontalHeader().setSectionResizeMode(QtWidgets.QHeaderView.Stretch)
        self.dev_rider_table.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        self.dev_rider_table.itemSelectionChanged.connect(self._dev_rider_selected)
        self._register_table(self.dev_rider_table)
        tables.addWidget(self.dev_rider_table, 1)

        self.dev_sharer_table = QtWidgets.QTableWidget()
        self.dev_sharer_table.setColumnCount(3)
        self.dev_sharer_table.setHorizontalHeaderLabels(["ID", "Name", "Sharing?"])
        self.dev_sharer_table.horizontalHeader().setSectionResizeMode(QtWidgets.QHeaderView.Stretch)
        self.dev_sharer_table.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        self.dev_sharer_table.itemSelectionChanged.connect(self._dev_sharer_selected)
        self._register_table(self.dev_sharer_table)
        tables.addWidget(self.dev_sharer_table, 1)

        layout.addLayout(tables)
        return tab

    def _build_events_page(self) -> QtWidgets.QWidget:
        page = QtWidgets.QWidget()
        outer = QtWidgets.QVBoxLayout(page)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        scroll = QtWidgets.QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QtWidgets.QFrame.NoFrame)
        inner = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(inner)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(10)

        header_row = QtWidgets.QHBoxLayout()
        title = QtWidgets.QLabel("Events")
        title.setStyleSheet("font-size:18px; font-weight:bold; color:#f5c542;")
        header_row.addWidget(title)
        header_row.addStretch()
        layout.addLayout(header_row)

        controls = QtWidgets.QHBoxLayout()
        self.events_refresh_btn = QtWidgets.QPushButton("Refresh events")
        self.events_refresh_btn.clicked.connect(lambda: self._refresh_events("manual"))
        controls.addWidget(self.events_refresh_btn)
        self.events_import_btn = QtWidgets.QPushButton("Import Towson")
        self.events_import_btn.clicked.connect(self._import_towson_events)
        controls.addWidget(self.events_import_btn)
        self.events_add_btn = QtWidgets.QPushButton("Create event")
        self.events_add_btn.clicked.connect(self._create_event_from_form)
        controls.addWidget(self.events_add_btn)
        self.events_random_btn = QtWidgets.QPushButton("Create random")
        self.events_random_btn.clicked.connect(self._create_random_event)
        controls.addWidget(self.events_random_btn)
        self.events_delete_btn = QtWidgets.QPushButton("Delete selected")
        self.events_delete_btn.clicked.connect(self._delete_selected_event)
        controls.addWidget(self.events_delete_btn)
        self.events_delete_all_btn = QtWidgets.QPushButton("Delete all")
        self.events_delete_all_btn.clicked.connect(self._delete_all_events)
        controls.addWidget(self.events_delete_all_btn)
        controls.addStretch()
        layout.addLayout(controls)

        form = QtWidgets.QGridLayout()
        form.addWidget(QtWidgets.QLabel("Name"), 0, 0)
        self.event_name_edit = QtWidgets.QLineEdit()
        form.addWidget(self.event_name_edit, 0, 1)
        form.addWidget(QtWidgets.QLabel("Host"), 0, 2)
        self.event_host_edit = QtWidgets.QLineEdit()
        self.event_host_edit.setText("Towson University")
        form.addWidget(self.event_host_edit, 0, 3)
        form.addWidget(QtWidgets.QLabel("Location"), 1, 0)
        self.event_location_edit = QtWidgets.QLineEdit("Towson, MD")
        form.addWidget(self.event_location_edit, 1, 1)
        form.addWidget(QtWidgets.QLabel("Latitude"), 1, 2)
        self.event_lat_edit = QtWidgets.QLineEdit()
        form.addWidget(self.event_lat_edit, 1, 3)
        form.addWidget(QtWidgets.QLabel("Longitude"), 2, 2)
        self.event_lon_edit = QtWidgets.QLineEdit()
        form.addWidget(self.event_lon_edit, 2, 3)
        form.addWidget(QtWidgets.QLabel("Start (ISO)"), 2, 0)
        self.event_start_edit = QtWidgets.QLineEdit()
        form.addWidget(self.event_start_edit, 2, 1)
        form.addWidget(QtWidgets.QLabel("End (ISO)"), 3, 0)
        self.event_end_edit = QtWidgets.QLineEdit()
        form.addWidget(self.event_end_edit, 3, 1)
        form.addWidget(QtWidgets.QLabel("Description"), 4, 0)
        self.event_desc_edit = QtWidgets.QPlainTextEdit()
        self.event_desc_edit.setFixedHeight(60)
        form.addWidget(self.event_desc_edit, 4, 1, 1, 3)
        layout.addLayout(form)

        self.events_table = QtWidgets.QTableWidget()
        self.events_table.setColumnCount(8)
        self.events_table.setHorizontalHeaderLabels(
            ["ID", "Name", "Host", "Start", "End", "Lat", "Lon", "Source"]
        )
        self.events_table.horizontalHeader().setSectionResizeMode(
            QtWidgets.QHeaderView.Stretch
        )
        self.events_table.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        self._register_table(self.events_table)
        layout.addWidget(self.events_table, 1)

        scroll.setWidget(inner)
        outer.addWidget(scroll)
        return page

    def _build_messaging_tab(self) -> QtWidgets.QWidget:
        tab = QtWidgets.QWidget()
        outer = QtWidgets.QVBoxLayout(tab)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # Sub-nav for simple vs advanced
        subnav = QtWidgets.QHBoxLayout()
        subnav.setContentsMargins(12, 12, 12, 0)
        subnav.setSpacing(8)
        title = QtWidgets.QLabel("Messaging")
        title.setStyleSheet("font-size:18px; font-weight:bold; color:#f5c542;")
        subnav.addWidget(title)
        subnav.addStretch()
        self.msg_simple_btn = QtWidgets.QPushButton("Simple chat test")
        self.msg_simple_btn.setCheckable(True)
        self.msg_simple_btn.setChecked(True)
        self.msg_simple_btn.clicked.connect(lambda: self._set_msg_view("simple"))
        subnav.addWidget(self.msg_simple_btn)
        self.msg_adv_btn = QtWidgets.QPushButton("Advanced chat test")
        self.msg_adv_btn.setCheckable(True)
        self.msg_adv_btn.setChecked(False)
        self.msg_adv_btn.clicked.connect(lambda: self._set_msg_view("advanced"))
        subnav.addWidget(self.msg_adv_btn)
        outer.addLayout(subnav)

        self.msg_stack = QtWidgets.QStackedWidget()
        self.msg_stack.addWidget(self._build_simple_chat_view())
        self.msg_stack.addWidget(self._build_advanced_chat_view())
        outer.addWidget(self.msg_stack, 1)
        return tab

    def _build_simple_chat_view(self) -> QtWidgets.QWidget:
        page = QtWidgets.QWidget()
        outer = QtWidgets.QVBoxLayout(page)
        outer.setContentsMargins(12, 0, 12, 8)
        outer.setSpacing(6)

        # Single-user conversation list and thread (iMessage style)
        controls = QtWidgets.QHBoxLayout()
        controls.addWidget(QtWidgets.QLabel("Primary user:"))
        self.adv_user_combo = self._create_user_combo()
        controls.addWidget(self.adv_user_combo)
        self.adv_load_btn = QtWidgets.QPushButton("Load conversations")
        self.adv_load_btn.clicked.connect(lambda: self._refresh_conversation_list("manual"))
        controls.addWidget(self.adv_load_btn)
        controls.addStretch()
        outer.addLayout(controls)

        self.adv_convo_table = QtWidgets.QTableWidget()
        self.adv_convo_table.setColumnCount(3)
        self.adv_convo_table.setHorizontalHeaderLabels(["Partner", "Last message", "When"])
        self.adv_convo_table.horizontalHeader().setSectionResizeMode(QtWidgets.QHeaderView.Stretch)
        self.adv_convo_table.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        self.adv_convo_table.setShowGrid(False)
        self.adv_convo_table.verticalHeader().setVisible(False)
        self.adv_convo_table.itemSelectionChanged.connect(self._adv_convo_selected)
        self._register_table(self.adv_convo_table)
        outer.addWidget(self.adv_convo_table, 1)

        self.adv_chat_table = QtWidgets.QTableWidget()
        self.adv_chat_table.setColumnCount(3)
        self.adv_chat_table.setHorizontalHeaderLabels(["", "Message", "Time"])
        self.adv_chat_table.horizontalHeader().setSectionResizeMode(0, QtWidgets.QHeaderView.ResizeToContents)
        self.adv_chat_table.horizontalHeader().setSectionResizeMode(1, QtWidgets.QHeaderView.Stretch)
        self.adv_chat_table.horizontalHeader().setSectionResizeMode(2, QtWidgets.QHeaderView.ResizeToContents)
        self.adv_chat_table.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        self.adv_chat_table.setShowGrid(False)
        self.adv_chat_table.verticalHeader().setVisible(False)
        self.adv_chat_table.horizontalHeader().setVisible(False)
        self.adv_chat_table.setStyleSheet(
            "QTableWidget { background:#0f0f0f; }"
            "QTableWidget::item { border:0; padding:8px; }"
        )
        self._register_table(self.adv_chat_table)
        outer.addWidget(self.adv_chat_table, 1)

        chat_controls = QtWidgets.QHBoxLayout()
        self.adv_direction_btn = QtWidgets.QPushButton("Send as primary")
        self.adv_direction_btn.setCheckable(True)
        self.adv_direction_btn.setChecked(True)
        self.adv_direction_btn.clicked.connect(self._toggle_adv_direction)
        chat_controls.addWidget(self.adv_direction_btn)
        self.adv_message_edit = QtWidgets.QLineEdit()
        self.adv_message_edit.setPlaceholderText("iMessage-style reply…")
        chat_controls.addWidget(self.adv_message_edit, 1)
        self.adv_send_btn = QtWidgets.QPushButton("Send")
        self.adv_send_btn.clicked.connect(self._send_adv_message)
        chat_controls.addWidget(self.adv_send_btn)
        outer.addLayout(chat_controls)
        return page

    def _build_advanced_chat_view(self) -> QtWidgets.QWidget:
        page = QtWidgets.QWidget()
        outer = QtWidgets.QVBoxLayout(page)
        outer.setContentsMargins(12, 0, 12, 12)
        outer.setSpacing(10)

        convo_group = QtWidgets.QGroupBox("Conversation (A ↔ B)")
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
        self._register_table(self.message_table)
        convo_layout.addWidget(self.message_table)
        outer.addWidget(convo_group, 2)

        send_group = QtWidgets.QGroupBox("Send Message (A ↔ B)")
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
        outer.addWidget(send_group, 1)
        outer.addStretch()
        return page
 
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
        self._register_table(self.simulation_table)
        layout.addWidget(self.simulation_table, 1)
        layout.addStretch()
        return tab

    def _build_ride_tab(self) -> QtWidgets.QWidget:
        tab = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(tab)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(10)

        filter_row = QtWidgets.QHBoxLayout()
        self.ride_refresh_btn = QtWidgets.QPushButton("Refresh rides")
        self.ride_refresh_btn.clicked.connect(lambda: self._refresh_rides("manual"))
        filter_row.addWidget(self.ride_refresh_btn)
        self.force_complete_btn = QtWidgets.QPushButton("Force complete")
        self.force_complete_btn.clicked.connect(self._force_complete_selected_ride)
        filter_row.addWidget(self.force_complete_btn)
        self.force_cancel_btn = QtWidgets.QPushButton("Force cancel")
        self.force_cancel_btn.clicked.connect(self._force_cancel_selected_ride)
        filter_row.addWidget(self.force_cancel_btn)
        self.ride_active_only_checkbox = QtWidgets.QCheckBox("Active only")
        self.ride_active_only_checkbox.setChecked(True)
        self.ride_active_only_checkbox.setStyleSheet(
            "QCheckBox { color: #ccc; }"
            "QCheckBox::indicator { width: 18px; height: 18px; }"
            "QCheckBox::indicator:unchecked { border:1px solid #666; background:#1a1a1a; }"
            "QCheckBox::indicator:checked { border:1px solid #f5c542; background:#f5c542; }"
        )
        self.ride_active_only_checkbox.toggled.connect(
            lambda _=None: self._refresh_rides("manual")
        )
        filter_row.addWidget(self.ride_active_only_checkbox)
        filter_row.addStretch()
        layout.addLayout(filter_row)

        self.ride_search_group = QtWidgets.QGroupBox("Create / Search Ride")
        search_layout = QtWidgets.QGridLayout(self.ride_search_group)
        search_layout.addWidget(QtWidgets.QLabel("Rider:"), 0, 0)
        self.ride_rider_combo = self._create_user_combo()
        search_layout.addWidget(self.ride_rider_combo, 0, 1)
        search_layout.addWidget(QtWidgets.QLabel("Pickup lat/lon:"), 1, 0)
        self.pickup_lat_edit = QtWidgets.QLineEdit()
        self.pickup_lat_edit.setPlaceholderText("39.30")
        self.pickup_lon_edit = QtWidgets.QLineEdit()
        self.pickup_lon_edit.setPlaceholderText("-76.61")
        pickup_row = QtWidgets.QHBoxLayout()
        pickup_row.addWidget(self.pickup_lat_edit)
        pickup_row.addWidget(self.pickup_lon_edit)
        search_layout.addLayout(pickup_row, 1, 1)
        search_layout.addWidget(QtWidgets.QLabel("Destination lat/lon:"), 2, 0)
        self.dest_lat_edit = QtWidgets.QLineEdit()
        self.dest_lat_edit.setPlaceholderText("39.32")
        self.dest_lon_edit = QtWidgets.QLineEdit()
        self.dest_lon_edit.setPlaceholderText("-76.63")
        dest_row = QtWidgets.QHBoxLayout()
        dest_row.addWidget(self.dest_lat_edit)
        dest_row.addWidget(self.dest_lon_edit)
        search_layout.addLayout(dest_row, 2, 1)

        price_row = QtWidgets.QHBoxLayout()
        self.ride_price_spin = QtWidgets.QDoubleSpinBox()
        self.ride_price_spin.setRange(0, 500)
        self.ride_price_spin.setDecimals(2)
        self.ride_price_spin.setSingleStep(0.5)
        self.ride_price_spin.setValue(12.0)
        self.ride_free_checkbox = QtWidgets.QCheckBox("Free")
        self.ride_free_checkbox.toggled.connect(
            lambda checked: self.ride_price_spin.setEnabled(not checked)
        )
        price_row.addWidget(QtWidgets.QLabel("Price ($):"))
        price_row.addWidget(self.ride_price_spin)
        price_row.addWidget(self.ride_free_checkbox)
        price_row.addStretch()
        search_layout.addLayout(price_row, 4, 0, 1, 2)

        random_btn = QtWidgets.QPushButton("Randomize coords")
        random_btn.clicked.connect(self._randomize_ride_coords)
        search_layout.addWidget(random_btn, 3, 0)
        use_rider_loc_btn = QtWidgets.QPushButton("Use rider location")
        use_rider_loc_btn.clicked.connect(self._use_rider_location_for_pickup)
        search_layout.addWidget(use_rider_loc_btn, 3, 1)

        self.start_ride_btn = QtWidgets.QPushButton("Start ride search")
        self.start_ride_btn.clicked.connect(self._start_ride_search)
        search_layout.addWidget(self.start_ride_btn, 5, 0, 1, 2)

        self.ride_actions_group = QtWidgets.QGroupBox("Sharer / Ride Actions")
        actions_layout = QtWidgets.QGridLayout(self.ride_actions_group)
        actions_layout.addWidget(QtWidgets.QLabel("Sharer:"), 0, 0)
        self.ride_sharer_combo = self._create_user_combo()
        actions_layout.addWidget(self.ride_sharer_combo, 0, 1)
        actions_layout.addWidget(QtWidgets.QLabel("Ride id:"), 1, 0)
        self.ride_id_edit = QtWidgets.QLineEdit()
        self.ride_id_edit.setPlaceholderText("Use selection")
        actions_layout.addWidget(self.ride_id_edit, 1, 1)
        actions_layout.addWidget(QtWidgets.QLabel("Speed (m/s):"), 1, 2)
        self.ride_speed_spin = QtWidgets.QDoubleSpinBox()
        self.ride_speed_spin.setRange(0.5, 500.0)  # up to ~1118 mph
        self.ride_speed_spin.setSingleStep(0.5)
        self.ride_speed_spin.setValue(26.8)  # ~60 mph default
        actions_layout.addWidget(self.ride_speed_spin, 1, 3)
        self.ride_speed_slider = QtWidgets.QSlider(QtCore.Qt.Horizontal)
        self.ride_speed_slider.setRange(5, 5000)  # tenths of m/s
        self.ride_speed_slider.setValue(268)
        self.ride_speed_slider.setSingleStep(5)
        self.ride_speed_slider.valueChanged.connect(
            lambda v: self.ride_speed_spin.setValue(v / 10.0)
        )
        self.ride_speed_spin.valueChanged.connect(
            lambda v: self.ride_speed_slider.setValue(int(v * 10))
        )
        actions_layout.addWidget(self.ride_speed_slider, 1, 4)
        self.accept_ride_btn = QtWidgets.QPushButton("Accept")
        self.accept_ride_btn.clicked.connect(self._accept_ride)
        actions_layout.addWidget(self.accept_ride_btn, 2, 0)
        self.complete_ride_btn = QtWidgets.QPushButton("Complete")
        self.complete_ride_btn.clicked.connect(self._complete_ride)
        actions_layout.addWidget(self.complete_ride_btn, 2, 1)
        self.cancel_ride_btn = QtWidgets.QPushButton("Cancel")
        self.cancel_ride_btn.clicked.connect(self._cancel_ride)
        actions_layout.addWidget(self.cancel_ride_btn, 2, 2)
        self.play_ride_btn = QtWidgets.QPushButton("Play route (roads)")
        self.play_ride_btn.clicked.connect(self._play_ride_route)
        actions_layout.addWidget(self.play_ride_btn, 3, 0, 1, 2)
        self.stop_playback_btn = QtWidgets.QPushButton("Stop playback")
        self.stop_playback_btn.clicked.connect(self._stop_ride_playback)
        actions_layout.addWidget(self.stop_playback_btn, 3, 2, 1, 2)
        self.auto_sim_btn = QtWidgets.QPushButton("Quick auto ride")
        self.auto_sim_btn.clicked.connect(self._start_random_ride_sim)
        actions_layout.addWidget(self.auto_sim_btn, 4, 0, 1, 4)
        self.waiter_btn = QtWidgets.QPushButton("Create waiting sharer")
        self.waiter_btn.clicked.connect(self._create_waiting_sharer)
        actions_layout.addWidget(self.waiter_btn, 5, 0, 1, 4)
        self.waiting_ride_btn = QtWidgets.QPushButton("Create waiting ride (rider)")
        self.waiting_ride_btn.clicked.connect(self._create_waiting_ride)
        actions_layout.addWidget(self.waiting_ride_btn, 6, 0, 1, 4)
        self.play_all_btn = QtWidgets.QPushButton("▶ Play all")
        self.play_all_btn.clicked.connect(self._play_all_active_routes)
        actions_layout.addWidget(self.play_all_btn, 7, 0, 1, 2)
        self.pause_all_btn = QtWidgets.QPushButton("‖ Pause all")
        self.pause_all_btn.clicked.connect(lambda: self._stop_ride_playback())
        actions_layout.addWidget(self.pause_all_btn, 7, 2, 1, 2)
        self.delete_ride_btn = QtWidgets.QPushButton("Delete ride")
        self.delete_ride_btn.setStyleSheet("color:#e74c3c;")
        self.delete_ride_btn.clicked.connect(self._delete_ride)
        actions_layout.addWidget(self.delete_ride_btn, 8, 0, 1, 4)
        self.delete_all_rides_btn = QtWidgets.QPushButton("Delete all rides")
        self.delete_all_rides_btn.setStyleSheet("color:#e74c3c; font-weight:bold;")
        self.delete_all_rides_btn.clicked.connect(self._delete_all_rides)
        actions_layout.addWidget(self.delete_all_rides_btn, 9, 0, 1, 4)

        paired_row = QtWidgets.QHBoxLayout()
        paired_row.addWidget(self.ride_search_group, 1)
        paired_row.addWidget(self.ride_actions_group, 1)
        layout.addLayout(paired_row)

        controls_frame = QtWidgets.QFrame()
        self.ride_controls_row = controls_frame
        ctrl_layout = QtWidgets.QHBoxLayout(controls_frame)
        ctrl_layout.setContentsMargins(0, 0, 0, 0)
        self.ride_status_label = QtWidgets.QLabel("Rides: —")
        ctrl_layout.addWidget(self.ride_status_label)
        ctrl_layout.addStretch()
        ctrl_layout.addWidget(self.play_all_btn)
        ctrl_layout.addWidget(self.pause_all_btn)
        ctrl_layout.addWidget(self.ride_active_only_checkbox)
        self.playback_state_label = QtWidgets.QLabel("Playback: idle")
        ctrl_layout.addWidget(self.playback_state_label)
        layout.addWidget(controls_frame)

        view_row = QtWidgets.QHBoxLayout()
        view_row.addWidget(QtWidgets.QLabel("View:"))
        self.ride_view_table_btn = QtWidgets.QPushButton("Table")
        self.ride_view_table_btn.setCheckable(True)
        self.ride_view_map_btn = QtWidgets.QPushButton("Map")
        self.ride_view_map_btn.setCheckable(True)
        view_group = QtWidgets.QButtonGroup(tab)
        view_group.setExclusive(True)
        view_group.addButton(self.ride_view_table_btn)
        view_group.addButton(self.ride_view_map_btn)
        self.ride_view_table_btn.setChecked(True)
        self.ride_view_table_btn.clicked.connect(lambda: self._set_view_mode("table"))
        self.ride_view_map_btn.clicked.connect(lambda: self._set_view_mode("map"))
        view_row.addWidget(self.ride_view_table_btn)
        view_row.addWidget(self.ride_view_map_btn)
        if not WEB_ENGINE_AVAILABLE:
            self.ride_view_map_btn.setEnabled(False)
            self.ride_view_map_btn.setText("Map (install PyQtWebEngine)")
        view_row.addStretch()
        layout.addLayout(view_row)

        self.ride_table = QtWidgets.QTableWidget()
        self.ride_table.setColumnCount(10)
        self.ride_table.setHorizontalHeaderLabels(
            [
                "ID",
                "Status",
                "Rider",
                "Sharer",
                "Price",
                "Rider loc",
                "Sharer loc",
                "Target",
                "Updated",
                "Notes",
            ]
        )
        header = self.ride_table.horizontalHeader()
        header.setSectionResizeMode(QtWidgets.QHeaderView.Interactive)
        header.setStretchLastSection(True)
        self.ride_table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
        self.ride_table.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        self.ride_table.itemSelectionChanged.connect(self._selected_ride_changed)
        self._register_table(self.ride_table)
        self.ride_table.itemSelectionChanged.connect(self._update_play_controls)

        table_holder = QtWidgets.QWidget()
        table_layout = QtWidgets.QVBoxLayout(table_holder)
        table_layout.setContentsMargins(0, 0, 0, 0)
        table_layout.setSpacing(6)
        table_layout.addWidget(self.ride_table, 1)

        map_holder = QtWidgets.QWidget()
        map_layout = QtWidgets.QVBoxLayout(map_holder)
        map_layout.setContentsMargins(0, 0, 0, 0)
        map_layout.setSpacing(6)
        self.ride_map_view = None
        if WEB_ENGINE_AVAILABLE:
            self.ride_map_view = QtWebEngineWidgets.QWebEngineView()
            self.ride_map_view.setMinimumHeight(320)
            map_layout.addWidget(self.ride_map_view)
        else:
            info = QtWidgets.QLabel("Install PyQtWebEngine to enable map view.")
            info.setStyleSheet("color:#777;")
            map_layout.addWidget(info)

        self.ride_view_stack = QtWidgets.QStackedWidget()
        self.ride_view_stack.addWidget(table_holder)
        self.ride_view_stack.addWidget(map_holder)
        layout.addWidget(self.ride_view_stack, 1)

        if WEB_ENGINE_AVAILABLE:
            self.ride_map_view.loadFinished.connect(self._on_map_load_finished)
            self._set_view_mode("map" if WEB_ENGINE_AVAILABLE else "table")
        layout.addStretch()
        return tab

    def _set_view_mode(self, mode: str) -> None:
        if mode == "map" and (not WEB_ENGINE_AVAILABLE or not self.ride_map_view):
            mode = "table"
        if mode == "map":
            self.ride_view_map_btn.setChecked(True)
            self.ride_view_stack.setCurrentIndex(1)
            self._render_map_view()
        else:
            self.ride_view_table_btn.setChecked(True)
            self.ride_view_stack.setCurrentIndex(0)

    def _map_view_enabled(self) -> bool:
        return (
            WEB_ENGINE_AVAILABLE
            and getattr(self, "ride_view_map_btn", None) is not None
            and self.ride_view_map_btn.isChecked()
            and getattr(self, "ride_map_view", None) is not None
        )

    def _on_map_load_finished(self, ok: bool) -> None:
        self._map_ready = bool(ok)
        if ok:
            # Push the latest markers without reloading the page.
            self._render_map_view()

    def _render_map_view(self) -> None:
        if not self.ride_map_view or not self._map_view_enabled():
            return
        self._last_map_render_ts = time.monotonic()
        # Build a simple Leaflet page; pulls assets from CDN (must have network at runtime).
        markers = []
        for ride in self.rides_payload:
            rider_loc = self._user_location(ride.get("riderId"))
            sharer_loc = self._user_location(ride.get("sharerId"))
            target = self._current_target_for_ride(ride)
            if rider_loc:
                lat = float(rider_loc.get("latitude"))
                lon = float(rider_loc.get("longitude"))
                markers.append(
                    {
                        "lat": lat,
                        "lon": lon,
                        "label": f"Rider {ride.get('riderId')} (ride {ride.get('id')})",
                        "popup": f"Rider {ride.get('riderId')}<br>Lat {lat:.5f}, Lon {lon:.5f}",
                        "color": "blue",
                    }
                )
            if sharer_loc:
                lat = float(sharer_loc.get("latitude"))
                lon = float(sharer_loc.get("longitude"))
                markers.append(
                    {
                        "lat": lat,
                        "lon": lon,
                        "label": f"Sharer {ride.get('sharerId')} (ride {ride.get('id')})",
                        "popup": f"Sharer {ride.get('sharerId')}<br>Lat {lat:.5f}, Lon {lon:.5f}",
                        "color": "green",
                    }
                )
            if target:
                lat = float(target.get("latitude"))
                lon = float(target.get("longitude"))
                markers.append(
                    {
                        "lat": lat,
                        "lon": lon,
                        "label": f"Target (ride {ride.get('id')})",
                        "popup": f"Target<br>Lat {lat:.5f}, Lon {lon:.5f}",
                        "color": "red",
                    }
                )
        center_lat = 39.30
        center_lon = -76.61
        if markers:
            center_lat = float(markers[0].get("lat") or center_lat)
            center_lon = float(markers[0].get("lon") or center_lon)
        marker_json = json.dumps(markers)
        center_json = json.dumps({"lat": center_lat, "lon": center_lon})
        if not self._map_initialized:
            self._map_initialized = True
            html = f"""
<!DOCTYPE html>
<html>
  <head>
    <meta charset="utf-8" />
    <style>
      html, body, #map {{ height: 100%; margin: 0; padding: 0; background:#0f0f0f; }}
    </style>
    <link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.3/dist/leaflet.css" />
    <script src="https://unpkg.com/leaflet@1.9.3/dist/leaflet.js"></script>
  </head>
  <body>
    <div id="map"></div>
    <script>
      const map = L.map('map').setView([{center_lat}, {center_lon}], 11);
      map.getContainer().style.backgroundColor = '#0f0f0f';
      L.tileLayer('https://{{s}}.tile.openstreetmap.org/{{z}}/{{x}}/{{y}}.png', {{
        maxZoom: 19,
        attribution: '&copy; OpenStreetMap'
      }}).addTo(map);
      const layer = L.layerGroup().addTo(map);
      window.updateMarkers = function(markers, center) {{
        layer.clearLayers();
        if (Array.isArray(markers)) {{
          markers.forEach(m => {{
            if (m.lat == null || m.lon == null) return;
            const opts = {{radius: 6, color: m.color || '#4ea4ff', fillColor: m.color || '#4ea4ff', fillOpacity: 0.85}};
            const marker = L.circleMarker([m.lat, m.lon], opts);
            if (m.popup) {{
              marker.bindPopup(m.popup);
              marker.on('mouseover', function() {{ this.openPopup(); }});
            }}
            layer.addLayer(marker);
          }});
        }}
        if (center && center.lat != null && center.lon != null) {{
          map.setView([center.lat, center.lon]);
        }}
      }};
      window.updateMarkers({marker_json}, {center_json});
    </script>
  </body>
</html>
"""
            self.ride_map_view.setHtml(html)
            return

        if not self._map_ready:
            return
        try:
            self.ride_map_view.page().runJavaScript(
                f"window.updateMarkers({marker_json}, {center_json});"
            )
        except Exception:
            pass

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
        self.refresh_timer.timeout.connect(lambda: self._refresh_rides("auto"))
        self.refresh_timer.timeout.connect(lambda: self._refresh_conversation_list("auto"))
        self.refresh_timer.timeout.connect(lambda: self._refresh_conversation("auto"))
        self.refresh_timer.timeout.connect(lambda: self._refresh_login_status("auto"))

        self.queue_timer = QtCore.QTimer(self)
        self.queue_timer.setInterval(200)
        self.queue_timer.timeout.connect(self._process_queues)
        self.queue_timer.start()

        self.status_timer = QtCore.QTimer(self)
        self.status_timer.setInterval(1000)
        self.status_timer.timeout.connect(self._sync_server_status)
        self.status_timer.start()

        self.refresh_spin.valueChanged.connect(self._update_refresh_interval)

        self.server_log_timer = None
        if self.server_logs_enabled:
            self.server_log_timer = QtCore.QTimer(self)
            self.server_log_timer.setInterval(int(self.log_refresh_seconds * 1000))
            self.server_log_timer.timeout.connect(
                lambda: self._refresh_server_logs("auto")
            )

        if self.auto_refresh_enabled:
            self._toggle_auto_refresh(True)

        if self.server_logs_enabled and self.auto_log_refresh and self.server_log_timer:
            self.server_log_timer.start()

        self.persistence_timer = QtCore.QTimer(self)
        self.persistence_timer.setInterval(1500)
        self.persistence_timer.timeout.connect(self._refresh_persistence_status)
        self.persistence_timer.start()

        # Kick off initial fetch
        QtCore.QTimer.singleShot(100, lambda: self._refresh_health("manual"))
        QtCore.QTimer.singleShot(100, lambda: self._refresh_users("manual"))
        QtCore.QTimer.singleShot(100, lambda: self._refresh_validations("manual"))
        QtCore.QTimer.singleShot(100, lambda: self._refresh_rides("manual"))
        QtCore.QTimer.singleShot(100, lambda: self._refresh_events("manual"))
        if self.server_logs_enabled:
            QtCore.QTimer.singleShot(100, lambda: self._refresh_server_logs("manual"))
        QtCore.QTimer.singleShot(200, self._refresh_persistence_status)

    # REFRESH HANDLERS ----------------------------------------------------

    def _refresh_health(self, source: str) -> None:
        if not self.controller.is_running:
            if source == "manual":
                self.queue_log("/health skipped: server not running")
            return
        self._set_loading("health", True)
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
            finally:
                self.event_queue.put(("loading_done", "health"))

        threading.Thread(target=task, daemon=True).start()

    def _refresh_users(self, source: str, include_all: bool = False) -> None:
        if not self.controller.is_running:
            if source == "manual":
                self.queue_log("/users skipped: server not running")
            return
        params = []
        if include_all:
            params.append("includeSimulated=true")
        else:
            if self.verified_checkbox.isChecked():
                params.append("verified=true")
            if self.sharing_checkbox.isChecked():
                params.append("isSharing=true")
            if self.simulated_checkbox.isChecked():
                params.append("includeSimulated=true")
        url_suffix = "/users"
        if params:
            url_suffix += "?" + "&".join(params)

        self._set_loading("users", True)
        def task():
            try:
                data = self._fetch_json_any(
                    url_suffix, headers=self._request_headers(source)
                )
                if not isinstance(data, list):
                    raise ValueError("Expected a JSON array.")
                self.event_queue.put(("users", data))
                # Also refresh login heartbeats so UI reflects server truth.
                self._refresh_login_status(source)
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
            finally:
                self.event_queue.put(("loading_done", "users"))

        threading.Thread(target=task, daemon=True).start()
        # Refresh dev flags alongside users
        self._refresh_dev_flags(source)

    def _refresh_dev_flags(self, source: str) -> None:
        if not self.controller.is_running:
            return
        def task():
            try:
                data = self._fetch_json_any(
                    "/dev/users", headers=self._request_headers(source)
                )
                if isinstance(data, list):
                    self.dev_flags = {int(entry.get("userId")): bool(entry.get("isDev")) for entry in data if entry.get("userId") is not None}
            except Exception:
                return
        threading.Thread(target=task, daemon=True).start()

    def _refresh_login_status(self, source: str) -> None:
        if not self.controller.is_running:
            return
        def task():
            try:
                data = self._fetch_json_any(
                    "/sessions/status", headers=self._request_headers(source)
                )
                if not isinstance(data, list):
                    raise ValueError("Expected a JSON array.")
                self.event_queue.put(("login_statuses", data))
            except Exception as exc:  # pylint: disable=broad-except
                self.event_queue.put(("login_statuses_error", str(exc)))
        threading.Thread(target=task, daemon=True).start()

    def _refresh_validations(self, source: str) -> None:
        if not self.controller.is_running:
            if source == "manual":
                self.queue_log("/validations skipped: server not running")
            return
        status = self.validation_status_combo.currentData()
        path = "/validations"
        if status and status != "all":
            path += f"?status={status}"

        self._set_loading("validations", True)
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
            finally:
                self.event_queue.put(("loading_done", "validations"))

        threading.Thread(target=task, daemon=True).start()

    def _refresh_server_logs(self, source: str) -> None:
        if not self.controller.is_running:
            if source == "manual":
                self.queue_log("/logs skipped: server not running")
            return
        self._set_loading("logs", True)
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
            finally:
                self.event_queue.put(("loading_done", "logs"))

        threading.Thread(target=task, daemon=True).start()

    def _refresh_persistence_status(self) -> None:
        if not self.controller.is_running:
            return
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

    def _refresh_rides(self, source: str) -> None:
        path = "/rides"
        params = []
        if getattr(self, "ride_active_only_checkbox", None) and self.ride_active_only_checkbox.isChecked():
            params.append("active=true")
        if params:
            path += "?" + "&".join(params)

        self._set_loading("rides", True)
        def task():
            try:
                data = self._fetch_json_any(path, headers=self._request_headers(source))
                if not isinstance(data, list):
                    raise ValueError("Expected a JSON array.")
                self.event_queue.put(("rides", data))
                if source != "auto":
                    self.queue_log(f"/rides returned {len(data)} record(s).")
            except error.URLError as exc:
                self.event_queue.put(("rides_error", f"Connection error: {exc.reason}"))
                if source != "auto":
                    self.queue_log(f"/rides failed: {exc}")
            except Exception as exc:  # pylint: disable=broad-except
                self.event_queue.put(("rides_error", str(exc)))
                if source != "auto":
                    self.queue_log(f"/rides failed: {exc}")
            finally:
                self.event_queue.put(("loading_done", "rides"))

        threading.Thread(target=task, daemon=True).start()

    def _refresh_ride_history(self, source: str) -> None:
        self._set_loading("ride_history", True)
        def task():
            try:
                data = self._fetch_json_any(
                    "/rides/history", headers=self._request_headers(source)
                )
                if not isinstance(data, list):
                    raise ValueError("Expected a JSON array.")
                self.event_queue.put(("ride_history", data))
                if source != "auto":
                    self.queue_log(f"/rides/history returned {len(data)} record(s).")
            except error.URLError as exc:
                self.event_queue.put(("ride_history_error", f"Connection error: {exc.reason}"))
                if source != "auto":
                    self.queue_log(f"/rides/history failed: {exc}")
            except Exception as exc:  # pylint: disable=broad-except
                self.event_queue.put(("ride_history_error", str(exc)))
                if source != "auto":
                    self.queue_log(f"/rides/history failed: {exc}")
            finally:
                self.event_queue.put(("loading_done", "ride_history"))

        threading.Thread(target=task, daemon=True).start()

    def _import_towson_events(self) -> None:
        def task():
            try:
                result = self._post_json_any(
                    "/events/import/towson", {}, headers=self._request_headers("manual")
                )
                imported = result.get("imported", 0) if isinstance(result, dict) else 0
                self.queue_log(f"Imported {imported} Towson events")
                self.event_queue.put(("events_refresh", None))
            except Exception as exc:  # pylint: disable=broad-except
                self.queue_log(f"Event import failed: {exc}")
                self.event_queue.put(("events_error", str(exc)))

        threading.Thread(target=task, daemon=True).start()

    def _create_event_from_form(self) -> None:
        payload = {
            "name": self.event_name_edit.text().strip(),
            "host": self.event_host_edit.text().strip(),
            "location": self.event_location_edit.text().strip(),
            "latitude": float(self.event_lat_edit.text() or 0) if self.event_lat_edit.text() else None,
            "longitude": float(self.event_lon_edit.text() or 0) if self.event_lon_edit.text() else None,
            "start": self.event_start_edit.text().strip() or None,
            "end": self.event_end_edit.text().strip() or None,
            "description": self.event_desc_edit.toPlainText().strip(),
          }
        if not payload["name"]:
            QtWidgets.QMessageBox.information(self, "Events", "Enter a name for the event.")
            return

        def task():
            try:
                created = self._post_json_any(
                    "/events", payload, headers=self._request_headers("manual")
                )
                self.queue_log(f"Event created id {created.get('id')}")
                self.event_queue.put(("events_refresh", None))
            except Exception as exc:  # pylint: disable=broad-except
                self.queue_log(f"Event create failed: {exc}")
                self.event_queue.put(("events_error", str(exc)))

        threading.Thread(target=task, daemon=True).start()

    def _create_random_event(self) -> None:
        def task():
            try:
                created = self._post_json_any(
                    "/events/random", {}, headers=self._request_headers("manual")
                )
                self.queue_log(f"Random event created id {created.get('id')}")
                self.event_queue.put(("events_refresh", None))
            except Exception as exc:  # pylint: disable=broad-except
                self.queue_log(f"Random event failed: {exc}")
                self.event_queue.put(("events_error", str(exc)))

        threading.Thread(target=task, daemon=True).start()

    def _delete_selected_event(self) -> None:
        if not hasattr(self, "events_table"):
            return
        row = self.events_table.currentRow()
        if row < 0 or row >= len(self.events_payload):
            QtWidgets.QMessageBox.information(self, "Events", "Select an event first.")
            return
        event_id = self.events_payload[row].get("id")
        if event_id is None:
            QtWidgets.QMessageBox.warning(self, "Events", "Event id missing.")
            return

        def task():
            try:
                self._send_request_any(
                    f"/events/{event_id}",
                    "DELETE",
                    headers=self._request_headers("manual"),
                )
                self.queue_log(f"Event {event_id} deleted")
                self.event_queue.put(("events_refresh", None))
            except Exception as exc:  # pylint: disable=broad-except
                self.queue_log(f"Delete event failed: {exc}")
                self.event_queue.put(("events_error", str(exc)))

        threading.Thread(target=task, daemon=True).start()

    def _delete_all_events(self) -> None:
        reply = QtWidgets.QMessageBox.question(
            self,
            "Delete all events",
            "Delete ALL events?",
            QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.No,
        )
        if reply != QtWidgets.QMessageBox.Yes:
            return

        def task():
            try:
                self._send_request_any(
                    "/events",
                    "DELETE",
                    headers=self._request_headers("manual"),
                )
                self.queue_log("All events deleted")
                self.event_queue.put(("events_refresh", None))
            except Exception as exc:  # pylint: disable=broad-except
                self.queue_log(f"Delete all events failed: {exc}")
                self.event_queue.put(("events_error", str(exc)))

        threading.Thread(target=task, daemon=True).start()

    def _refresh_events(self, source: str) -> None:
        self._set_loading("events", True)
        def task():
            try:
                data = self._fetch_json_any(
                    "/events", headers=self._request_headers(source)
                )
                if not isinstance(data, list):
                    raise ValueError("Expected a JSON array.")
                self.event_queue.put(("events", data))
                if source != "auto":
                    self.queue_log(f"/events returned {len(data)} record(s).")
            except error.URLError as exc:
                self.event_queue.put(("events_error", f"Connection error: {exc.reason}"))
                if source != "auto":
                    self.queue_log(f"/events failed: {exc}")
            except Exception as exc:  # pylint: disable=broad-except
                self.event_queue.put(("events_error", str(exc)))
                if source != "auto":
                    self.queue_log(f"/events failed: {exc}")
            finally:
                self.event_queue.put(("loading_done", "events"))

        threading.Thread(target=task, daemon=True).start()

    def _random_towson_point(self) -> Tuple[float, float]:
        # Heavily favor Towson box but allow a small chance of straying.
        if random.random() < 0.9:
            lat = random.uniform(*BALTIMORE_LAT_RANGE)
            lon = random.uniform(*BALTIMORE_LON_RANGE)
        else:
            lat = random.uniform(39.2, 39.5)
            lon = random.uniform(-76.75, -76.45)
        return lat, lon

    def _random_dest_near(self, lat: float, lon: float, max_km: float = 2.5) -> Tuple[float, float]:
        # Convert km to degrees (rough approximation).
        max_deg_lat = max_km / 111.0
        max_deg_lon = max_km / max(1e-6, 111.0 * math.cos(math.radians(lat)))
        dest_lat = self._clamp(BALTIMORE_LAT_RANGE, lat + random.uniform(-max_deg_lat, max_deg_lat))
        dest_lon = self._clamp(BALTIMORE_LON_RANGE, lon + random.uniform(-max_deg_lon, max_deg_lon))
        return dest_lat, dest_lon

    def _randomize_ride_coords(self) -> None:
        pickup_lat, pickup_lon = self._random_towson_point()
        dest_lat, dest_lon = self._random_dest_near(pickup_lat, pickup_lon)
        self.pickup_lat_edit.setText(f"{pickup_lat:.5f}")
        self.pickup_lon_edit.setText(f"{pickup_lon:.5f}")
        self.dest_lat_edit.setText(f"{dest_lat:.5f}")
        self.dest_lon_edit.setText(f"{dest_lon:.5f}")

    def _use_rider_location_for_pickup(self) -> None:
        rider_id = self._combo_user_id(getattr(self, "ride_rider_combo", None))
        if rider_id is None:
            QtWidgets.QMessageBox.warning(self, "Ride", "Select a rider first.")
            return
        rider = next((u for u in self.users_payload if u.get("id") == rider_id), None)
        location = rider.get("location") if rider else None
        if not location:
            QtWidgets.QMessageBox.warning(self, "Ride", "Rider has no location.")
            return
        self.pickup_lat_edit.setText(str(location.get("latitude", "")))
        self.pickup_lon_edit.setText(str(location.get("longitude", "")))

    def _parsed_coord_fields(self) -> Optional[Tuple[float, float, float, float]]:
        try:
            pickup_lat = float(self.pickup_lat_edit.text())
            pickup_lon = float(self.pickup_lon_edit.text())
            dest_lat = float(self.dest_lat_edit.text())
            dest_lon = float(self.dest_lon_edit.text())
            return pickup_lat, pickup_lon, dest_lat, dest_lon
        except (TypeError, ValueError):
            return None

    def _selected_price(self) -> float:
        if hasattr(self, "ride_free_checkbox") and self.ride_free_checkbox.isChecked():
            return 0.0
        try:
            return float(self.ride_price_spin.value())
        except Exception:
            return 0.0

    def _start_ride_search(self) -> None:
        rider_id = self._combo_user_id(getattr(self, "ride_rider_combo", None))
        coords = self._parsed_coord_fields()
        if rider_id is None:
            QtWidgets.QMessageBox.warning(self, "Ride", "Select a rider.")
            return
        if coords is None:
            QtWidgets.QMessageBox.warning(self, "Ride", "Enter valid pickup/destination coords.")
            return
        pickup_lat, pickup_lon, dest_lat, dest_lon = coords
        payload = {
            "riderId": rider_id,
            "pickup": {"latitude": pickup_lat, "longitude": pickup_lon},
            "destination": {"latitude": dest_lat, "longitude": dest_lon},
            "price": self._selected_price(),
        }

        def task():
            try:
                ride = self._post_json_any(
                    "/rides/search", payload, headers=self._request_headers("manual")
                )
                self.queue_log(f"Ride search created id {ride.get('id')}")
                self.event_queue.put(("rides_refresh", None))
                self.event_queue.put(("ride_status", f"Ride {ride.get('id')} created ({ride.get('status')})"))
            except Exception as exc:  # pylint: disable=broad-except
                self.event_queue.put(("ride_status", f"Ride search failed: {exc}"))

        threading.Thread(target=task, daemon=True).start()

    def _create_waiting_ride(self) -> None:
        """Create a ride that stays in 'searching' for sharer testing."""
        rider_id = self._combo_user_id(getattr(self, "ride_rider_combo", None))
        if rider_id is None:
            QtWidgets.QMessageBox.warning(self, "Ride", "Select a rider for the waiting ride.")
            return
        rider = next((u for u in self.users_payload if u.get("id") == rider_id), None)
        rider_loc = (rider or {}).get("location") or {}
        try:
            pickup_lat = float(rider_loc.get("latitude"))
            pickup_lon = float(rider_loc.get("longitude"))
        except (TypeError, ValueError):
            pickup_lat, pickup_lon = self._random_towson_point()
        dest_lat, dest_lon = self._random_dest_near(pickup_lat, pickup_lon)
        payload = {
            "riderId": rider_id,
            "pickup": {"latitude": pickup_lat, "longitude": pickup_lon},
            "destination": {"latitude": dest_lat, "longitude": dest_lon},
            "price": 0,
            "forceSearch": True,
        }

        def task():
            try:
                ride = self._post_json_any(
                    "/rides/search?forceSearch=true",
                    payload,
                    headers=self._request_headers("manual"),
                )
                self.queue_log(
                    f"Waiting ride {ride.get('id')} created for rider {rider_id} ({ride.get('status')})"
                )
                self.event_queue.put(("rides_refresh", None))
                self.event_queue.put(
                    ("ride_status", f"Waiting ride {ride.get('id')} searching for sharer")
                )
            except Exception as exc:  # pylint: disable=broad-except
                self.event_queue.put(("ride_status", f"Waiting ride failed: {exc}"))

        threading.Thread(target=task, daemon=True).start()

    def _active_user_ids(self) -> set[int]:
        active = set()
        for ride in self.rides_payload:
            if ride.get("status") in {"searching", "offered", "accepted", "enroute"}:
                if ride.get("riderId"):
                    active.add(ride.get("riderId"))
                if ride.get("sharerId"):
                    active.add(ride.get("sharerId"))
        return active

    def _start_random_ride_sim(self) -> None:
        if not self.users_payload:
            QtWidgets.QMessageBox.information(
                self,
                "Ride",
                "No users loaded. Refresh users or create rider/sharer first.",
            )
            return
        active = self._active_user_ids()
        riders = [
            u
            for u in self.users_payload
            if u.get("id") not in active and not u.get("simulated")
        ]
        sharers = [
            u
            for u in self.users_payload
            if u.get("id") not in active
            and u.get("isSharing")
            and u.get("verified")
            and not u.get("simulated")
        ]
        if not riders:
            QtWidgets.QMessageBox.information(
                self,
                "Ride",
                "No riders available. Create a rider (Users tab) or end active rides, then try again.",
            )
            return
        if not sharers:
            QtWidgets.QMessageBox.information(
                self,
                "Ride",
                "No sharers available. Create a verified sharing user (Users tab) or free one from an active ride.",
            )
            return
        rider = random.choice(riders)
        sharer = random.choice(sharers)
        pickup_lat, pickup_lon = self._random_towson_point()
        dest_lat, dest_lon = self._random_dest_near(pickup_lat, pickup_lon)
        price = 0.0

        def task():
            try:
                ride = self._post_json_any(
                    "/rides/search",
                    {
                        "riderId": rider.get("id"),
                        "pickup": {"latitude": pickup_lat, "longitude": pickup_lon},
                        "destination": {"latitude": dest_lat, "longitude": dest_lon},
                        "price": price,
                    },
                    headers=self._request_headers("manual"),
                )
                ride_id = ride.get("id")
                status = ride.get("status")
                assigned_sharer = ride.get("sharerId")
                if ride_id is None:
                    raise ValueError("Ride id missing from response.")
                if assigned_sharer is None:
                    try:
                        ride = self._post_json_any(
                            f"/rides/{ride_id}/accept",
                            {"sharerId": sharer.get("id")},
                            headers=self._request_headers("manual"),
                        )
                        assigned_sharer = ride.get("sharerId")
                        status = ride.get("status", status)
                    except Exception as exc:  # pylint: disable=broad-except
                        self.event_queue.put(("ride_status", f"Ride {ride_id}: accept failed {exc}"))
                self.event_queue.put(("rides_refresh", None))
                self.event_queue.put(
                    ("ride_status", f"Ride {ride_id}: created ({status}) rider={rider.get('id')} sharer={assigned_sharer}")
                )
                if assigned_sharer is None:
                    return
                self._start_route_playback(
                    ride_id,
                    int(rider.get("id")),
                    int(assigned_sharer),
                    ride.get("pickup") or {"latitude": pickup_lat, "longitude": pickup_lon},
                    ride.get("destination") or {"latitude": dest_lat, "longitude": dest_lon},
                    float(self.ride_speed_spin.value()) if hasattr(self, "ride_speed_spin") else 12.0,
                )
            except Exception as exc:  # pylint: disable=broad-except
                self.event_queue.put(("ride_status", f"Auto ride failed: {exc}"))

        threading.Thread(target=task, daemon=True).start()

    def _create_waiting_sharer(self) -> None:
        """Create a ready-to-accept sharer user for client-side testing."""
        if self.controller.is_running is False:
            QtWidgets.QMessageBox.information(
                self, "Create waiting sharer", "Start the server first."
            )
            return

        def task():
            try:
                next_id = self._fetch_next_user_id("manual")
                tu_suffix = random.randint(1000000, 9999999)
                payload = {
                    "id": next_id,
                    "tuId": f"WAIT{tu_suffix}",
                    "fName": "Waiting",
                    "lName": "Sharer",
                    "password": "waiter",
                    "isSharing": True,
                    "verified": True,
                    "profileImage": None,
                    "location": {
                        "latitude": round(random.uniform(*BALTIMORE_LAT_RANGE), 6),
                        "longitude": round(random.uniform(*BALTIMORE_LON_RANGE), 6),
                    },
                    "simulated": False,
                }
                created = self._post_json_any(
                    "/users",
                    payload,
                    headers=self._request_headers("manual"),
                )
                msg = f"Created waiting sharer id {created.get('id')} tuId {created.get('tuId')}"
                self.queue_log(msg)
                self.event_queue.put(("ride_status", msg))
                self.event_queue.put(("users_refresh", None))
            except Exception as exc:  # pylint: disable=broad-except
                self.queue_log(f"Create waiting sharer failed: {exc}")
                self.event_queue.put(("ride_status", f"Waiter create failed: {exc}"))

        threading.Thread(target=task, daemon=True).start()

    def _play_all_active_routes(self) -> None:
        runnable = []
        active_users = self._active_user_ids()
        active_statuses = {"offered", "accepted", "enroute", "searching", "sharing"}
        active_rides = [r for r in self.rides_payload if r.get("status") in active_statuses]
        for r in active_rides:
            rid = r.get("id")
            if rid in self.ride_playbacks:
                continue
            if r.get("riderId") is None:
                continue
            # Try to auto-assign sharer if missing
            sharer_id = r.get("sharerId")
            if sharer_id is None:
                candidates = [
                    u
                    for u in self.users_payload
                    if u.get("isSharing")
                    and u.get("verified")
                    and u.get("id") not in active_users
                    and not u.get("simulated")
                ]
                pickup = r.get("pickup") or {}
                if candidates and pickup:
                    try:
                        candidates.sort(
                            key=lambda u: self._haversine_m(
                                float(u.get("location", {}).get("latitude", 0)),
                                float(u.get("location", {}).get("longitude", 0)),
                                float(pickup.get("latitude", 0)),
                                float(pickup.get("longitude", 0)),
                            )
                        )
                        sharer_id = candidates[0].get("id")
                        if sharer_id is not None:
                            self._post_json_any(
                                f"/rides/{rid}/accept",
                                {"sharerId": sharer_id},
                                headers=self._request_headers("manual"),
                            )
                            r["sharerId"] = sharer_id
                            r["status"] = "accepted"
                    except Exception as exc:  # pylint: disable=broad-except
                        self.queue_log(f"Auto-accept failed for ride {rid}: {exc}")
            if r.get("sharerId") is None:
                continue
            runnable.append(r)
        if not runnable:
            if any(r.get("sharerId") is None for r in active_rides):
                QtWidgets.QMessageBox.information(
                    self, "Ride", "Assign a sharer (or let auto-assign) before playing routes."
                )
            else:
                QtWidgets.QMessageBox.information(self, "Ride", "No active rides ready to play.")
            return
        for ride in runnable:
            self._start_route_playback(
                int(ride.get("id")),
                int(ride.get("riderId")),
                int(ride.get("sharerId")),
                ride.get("pickup") or {},
                ride.get("destination") or {},
                float(self.ride_speed_spin.value()) if hasattr(self, "ride_speed_spin") else 12.0,
            )
        self.event_queue.put(("ride_status", f"Started playback for {len(runnable)} ride(s)"))

    def _current_target_for_ride(self, ride: Dict[str, Any]) -> Dict[str, float]:
        status = (ride.get("status") or "").lower()
        if status in {"searching", "offered", "accepted"}:
            rider_loc = self._user_location(ride.get("riderId"))
            if rider_loc:
                return rider_loc
            return ride.get("pickup") or {}
        return ride.get("destination") or ride.get("pickup") or {}

    def _update_play_controls(self) -> None:
        runnable = self._count_runnable_rides()
        if hasattr(self, "play_all_btn"):
            self.play_all_btn.setEnabled(runnable > 0)
        selected_runnable = False
        row = getattr(self, "ride_table", None).currentRow() if hasattr(self, "ride_table") else -1
        if row is not None and row >= 0 and row < len(self.rides_payload):
            ride = self.rides_payload[row]
            rid = ride.get("id")
            selected_runnable = (
                ride.get("riderId") is not None
                and ride.get("sharerId") is not None
                and rid not in self.ride_playbacks
                and (ride.get("status") or "").lower() in {"searching", "offered", "accepted", "sharing", "enroute"}
            )
        if hasattr(self, "play_ride_btn"):
            self.play_ride_btn.setEnabled(selected_runnable)
        # Indicator updated via _update_playback_ui to avoid recursion between helpers.

    def _count_runnable_rides(self) -> int:
        active_statuses = {"offered", "accepted", "enroute", "searching", "sharing"}
        count = 0
        for r in self.rides_payload:
            if r.get("id") in self.ride_playbacks:
                continue
            if r.get("status") not in active_statuses:
                continue
            if r.get("riderId") is None or r.get("sharerId") is None:
                continue
            count += 1
        return count

    def _user_location(self, user_id: Optional[int]) -> Optional[Dict[str, float]]:
        if user_id is None:
            return None
        for user in self.users_payload:
            if user.get("id") == user_id:
                return user.get("location") or None
        return None

    def _format_timestamp(self, ts: str) -> str:
        try:
            dt = QtCore.QDateTime.fromString(ts, QtCore.Qt.ISODate)
            if not dt.isValid():
                return ts
            return dt.toLocalTime().toString("MMM d, hh:mm AP")
        except Exception:
            return ts

    def _is_user_logged_in(self, user_id: Optional[int]) -> bool:
        if user_id is None:
            return False
        entry = self.login_status_payload.get(int(user_id))
        if not entry:
            return False
        try:
            ts = QtCore.QDateTime.fromString(entry.get("timestamp", ""), QtCore.Qt.ISODate)
            if not ts.isValid():
                return False
            delta_ms = ts.msecsTo(QtCore.QDateTime.currentDateTimeUtc())
            fresh = abs(delta_ms) < 120000  # 2 minutes
            return bool(entry.get("loggedIn")) and fresh
        except Exception:
            return False


    def _ride_id_value(self) -> Optional[int]:
        text = self.ride_id_edit.text().strip()
        if text:
            try:
                return int(text)
            except ValueError:
                return None
        return self.selected_ride_id

    def _accept_ride(self) -> None:
        ride_id = self._ride_id_value()
        sharer_id = self._combo_user_id(getattr(self, "ride_sharer_combo", None))
        if ride_id is None or sharer_id is None:
            QtWidgets.QMessageBox.warning(self, "Ride", "Select ride id and sharer.")
            return

        def task():
            try:
                ride = self._post_json_any(
                    f"/rides/{ride_id}/accept",
                    {"sharerId": sharer_id},
                    headers=self._request_headers("manual"),
                )
                self.queue_log(f"Ride {ride_id} accepted by {sharer_id}")
                self.event_queue.put(("rides_refresh", None))
                self.event_queue.put(("ride_status", f"Ride {ride_id} -> {ride.get('status')}"))
            except Exception as exc:  # pylint: disable=broad-except
                self.event_queue.put(("ride_status", f"Accept failed: {exc}"))

        threading.Thread(target=task, daemon=True).start()

    def _complete_ride(self) -> None:
        ride_id = self._ride_id_value()
        if ride_id is None:
            QtWidgets.QMessageBox.warning(self, "Ride", "Select ride id.")
            return

        def task():
            try:
                ride = self._post_json_any(
                    f"/rides/{ride_id}/finish",
                    {},
                    headers=self._request_headers("manual"),
                )
                self.queue_log(f"Ride {ride_id} finished")
                self.event_queue.put(("rides_refresh", None))
                self.event_queue.put(("ride_status", f"Ride {ride_id} -> {ride.get('status')}"))
            except Exception as exc:  # pylint: disable=broad-except
                self.event_queue.put(("ride_status", f"Finish failed: {exc}"))

        threading.Thread(target=task, daemon=True).start()

    def _force_complete_selected_ride(self) -> None:
        if not hasattr(self, "ride_table"):
            return
        row = self.ride_table.currentRow()
        if row < 0 or row >= len(self.rides_payload):
            QtWidgets.QMessageBox.information(self, "Force complete", "Select a ride first.")
            return
        ride_id = self.rides_payload[row].get("id")
        if ride_id is None:
            QtWidgets.QMessageBox.warning(self, "Force complete", "Ride id missing.")
            return

        def task():
            try:
                ride = self._post_json_any(
                    f"/rides/{ride_id}/finish",
                    {},
                    headers=self._request_headers("manual"),
                )
                self.queue_log(f"Ride {ride_id} force finished")
                self.event_queue.put(("rides_refresh", None))
                self.event_queue.put(("ride_status", f"Ride {ride_id} -> {ride.get('status')} (force complete)"))
            except Exception as exc:  # pylint: disable=broad-except
                self.event_queue.put(("ride_status", f"Force complete failed: {exc}"))

        threading.Thread(target=task, daemon=True).start()

    def _cancel_ride(self) -> None:
        ride_id = self._ride_id_value()
        if ride_id is None:
            QtWidgets.QMessageBox.warning(self, "Ride", "Select ride id.")
            return

        def task():
            try:
                ride = self._post_json_any(
                    f"/rides/{ride_id}/cancel",
                    {},
                    headers=self._request_headers("manual"),
                )
                self.queue_log(f"Ride {ride_id} canceled")
                self.event_queue.put(("rides_refresh", None))
                self.event_queue.put(("ride_status", f"Ride {ride_id} -> {ride.get('status')}"))
            except Exception as exc:  # pylint: disable=broad-except
                self.event_queue.put(("ride_status", f"Cancel failed: {exc}"))

        threading.Thread(target=task, daemon=True).start()

    def _force_cancel_selected_ride(self) -> None:
        if not hasattr(self, "ride_table"):
            return
        row = self.ride_table.currentRow()
        if row < 0 or row >= len(self.rides_payload):
            QtWidgets.QMessageBox.information(self, "Force cancel", "Select a ride first.")
            return
        ride_id = self.rides_payload[row].get("id")
        if ride_id is None:
            QtWidgets.QMessageBox.warning(self, "Force cancel", "Ride id missing.")
            return

        def task():
            try:
                ride = self._post_json_any(
                    f"/rides/{ride_id}/cancel",
                    {},
                    headers=self._request_headers("manual"),
                )
                self.queue_log(f"Ride {ride_id} force canceled")
                self.event_queue.put(("rides_refresh", None))
                self.event_queue.put(("ride_status", f"Ride {ride_id} -> {ride.get('status')} (force cancel)"))
            except Exception as exc:  # pylint: disable=broad-except
                self.event_queue.put(("ride_status", f"Force cancel failed: {exc}"))

        threading.Thread(target=task, daemon=True).start()

    def _delete_ride(self) -> None:
        ride_id = self._ride_id_value()
        if ride_id is None:
            QtWidgets.QMessageBox.warning(self, "Ride", "Select ride id.")
            return
        # Stop any active playback to avoid sending stale updates after deletion.
        self._stop_playbacks([ride_id], "deleted; playback stopped")

        def task():
            try:
                self._send_request_any(
                    f"/rides/{ride_id}",
                    "DELETE",
                    headers=self._request_headers("manual"),
                )
                self.queue_log(f"Ride {ride_id} deleted")
                self.event_queue.put(("rides_refresh", None))
                self.event_queue.put(("ride_status", f"Ride {ride_id} deleted"))
            except Exception as exc:  # pylint: disable=broad-except
                self.event_queue.put(("ride_status", f"Delete failed: {exc}"))

        threading.Thread(target=task, daemon=True).start()

    def _delete_all_rides(self) -> None:
        reply = QtWidgets.QMessageBox.question(
            self,
            "Delete all rides",
            "Delete ALL rides and reset ride ids?",
            QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.No,
        )
        if reply != QtWidgets.QMessageBox.Yes:
            return
        # Stop all running playbacks before clearing rides on the server.
        self._stop_playbacks(list(self.ride_playbacks.keys()), "deleted; playback stopped")

        def task():
            try:
                self._send_request_any(
                    "/rides",
                    "DELETE",
                    headers=self._request_headers("manual"),
                )
                self.queue_log("All rides deleted; ids reset")
                self.event_queue.put(("rides_refresh", None))
                self.event_queue.put(("ride_status", "All rides deleted"))
            except Exception as exc:  # pylint: disable=broad-except
                self.event_queue.put(("ride_status", f"Delete all failed: {exc}"))

        threading.Thread(target=task, daemon=True).start()

    def _ensure_graph_loaded(self) -> bool:
        if self._graph is not None:
            return True
        GRAPH_PATH.parent.mkdir(parents=True, exist_ok=True)
        try:
            if GRAPH_PATH.exists():
                self.queue_log(f"Loading road graph from {GRAPH_PATH}...")
                self._graph = ox.load_graphml(GRAPH_PATH)
            else:
                self.queue_log("Downloading Baltimore County road graph (drive network)...")
                self._graph = ox.graph_from_place(
                    "Baltimore County, Maryland, USA", network_type="drive"
                )
                ox.save_graphml(self._graph, GRAPH_PATH)
                self.queue_log(f"Saved road graph to {GRAPH_PATH}")
            self.graph_error = None
            return True
        except Exception as exc:  # pylint: disable=broad-except
            self.graph_error = str(exc)
            self.queue_log(f"Road graph load failed: {exc}")
            return False

    def _graph_summary(self) -> str:
        if self._graph is None:
            return "Road graph not loaded"
        nodes = len(self._graph.nodes)
        edges = len(self._graph.edges)
        return f"Graph: {nodes} nodes / {edges} edges ({GRAPH_PATH.name})"

    def _ensure_sklearn(self) -> bool:
        try:
            import sklearn  # type: ignore  # noqa: F401

            return True
        except ModuleNotFoundError:
            self.queue_log("scikit-learn missing; installing for routing…")
            try:
                subprocess.check_call([sys.executable, "-m", "pip", "install", "scikit-learn"])
                return True
            except Exception as exc:  # pylint: disable=broad-except
                self.queue_log(f"scikit-learn install failed: {exc}")
                return False
        except Exception as exc:  # pylint: disable=broad-except
            self.queue_log(f"scikit-learn check failed: {exc}")
            return False

    def _haversine_m(self, lat1: float, lon1: float, lat2: float, lon2: float) -> float:
        r = 6371e3
        phi1, phi2 = math.radians(lat1), math.radians(lat2)
        dphi = math.radians(lat2 - lat1)
        dlambda = math.radians(lon2 - lon1)
        a = (
            math.sin(dphi / 2) ** 2
            + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
        )
        return 2 * r * math.atan2(math.sqrt(a), math.sqrt(1 - a))

    def _densify_path(self, coords: List[Tuple[float, float]], step_m: float) -> List[Tuple[float, float]]:
        if len(coords) < 2:
            return coords
        dense: List[Tuple[float, float]] = []
        for (lat1, lon1), (lat2, lon2) in zip(coords, coords[1:]):
            distance = self._haversine_m(lat1, lon1, lat2, lon2)
            steps = max(1, int(distance // step_m))
            for i in range(steps):
                t = i / steps
                dense.append(
                    (lat1 + t * (lat2 - lat1), lon1 + t * (lon2 - lon1))
                )
        dense.append(coords[-1])
        return dense

    def _build_route(self, start_lat: float, start_lon: float, end_lat: float, end_lon: float) -> List[Tuple[float, float]]:
        if not self._ensure_graph_loaded():
            raise RuntimeError(self.graph_error or "Graph unavailable")
        try:
            orig = ox.distance.nearest_nodes(self._graph, start_lon, start_lat)
            dest = ox.distance.nearest_nodes(self._graph, end_lon, end_lat)
            nodes = ox.shortest_path(self._graph, orig, dest, weight="length")
            return [(self._graph.nodes[n]["y"], self._graph.nodes[n]["x"]) for n in nodes]
        except Exception as exc:  # pylint: disable=broad-except
            raise RuntimeError(f"Routing failed: {exc}") from exc

    def _find_ride(self, ride_id: int) -> Optional[Dict[str, Any]]:
        for ride in self.rides_payload:
            if ride.get("id") == ride_id:
                return ride
        return None
    def _start_route_playback(
        self,
        ride_id: int,
        rider_id: int,
        sharer_id: int,
        pickup: Dict[str, Any],
        dest: Dict[str, Any],
        speed: float,
    ) -> None:
        if ride_id in self.ride_playbacks:
            self.queue_log(f"Ride {ride_id} playback already running.")
            return
        try:
            pickup_lat = float(pickup.get("latitude"))
            pickup_lon = float(pickup.get("longitude"))
            dest_lat = float(dest.get("latitude"))
            dest_lon = float(dest.get("longitude"))
        except (TypeError, ValueError):
            QtWidgets.QMessageBox.warning(
                self, "Ride", "Ride pickup/destination are invalid."
            )
            return

        rider_user = next((u for u in self.users_payload if u.get("id") == rider_id), None)
        sharer_user = next((u for u in self.users_payload if u.get("id") == sharer_id), None)
        sharer_loc = (sharer_user or {}).get("location") or {}
        try:
            sharer_lat = float(sharer_loc.get("latitude"))
            sharer_lon = float(sharer_loc.get("longitude"))
        except (TypeError, ValueError):
            sharer_lat, sharer_lon = pickup_lat, pickup_lon

        stop_event = threading.Event()

        def task():
            try:
                if not self._ensure_sklearn():
                    self.event_queue.put(
                        ("ride_status", f"Ride {ride_id}: scikit-learn required (install failed)")
                    )
                    return
                if not self._ensure_graph_loaded():
                    self.event_queue.put(("ride_status", f"Ride {ride_id}: graph unavailable {self.graph_error}"))
                    return
                fps_target = 60.0 if WEB_ENGINE_AVAILABLE else 30.0
                interval = 1.0 / fps_target
                step_m = max(0.5, speed * interval)  # distance per frame to match speed
                leg1 = self._build_route(sharer_lat, sharer_lon, pickup_lat, pickup_lon)
                leg2 = self._build_route(pickup_lat, pickup_lon, dest_lat, dest_lon)
                rider_leg = leg2
            except Exception as exc:  # pylint: disable=broad-except
                self.event_queue.put(("ride_status", f"Ride {ride_id}: route build failed: {exc}"))
                return

            sharer_path = self._densify_path(leg1, step_m) + self._densify_path(leg2, step_m)
            rider_path = self._densify_path(rider_leg, step_m)

            self.event_queue.put(("ride_status", f"Ride {ride_id}: playback started ({self._graph_summary()})"))

            def send_loc(user_id: int, lat: float, lon: float, step_idx: int) -> None:
                headers = self._request_headers("manual")
                headers["Content-Type"] = "application/json"
                headers["X-TUR-DEV-OVERRIDE"] = "1"
                payload = json.dumps({"latitude": lat, "longitude": lon}).encode("utf-8")
                try:
                    self._send_request_any(
                        f"/users/{user_id}/location",
                        "PATCH",
                        headers=headers,
                        data=payload,
                    )
                    self.event_queue.put(("user_loc_update", (user_id, lat, lon, step_idx)))
                except Exception as exc:  # pylint: disable=broad-except
                    self.queue_log(f"Location update failed for user {user_id}: {exc}")

            try:
                for idx, (lat, lon) in enumerate(sharer_path):
                    if stop_event.is_set():
                        break
                    send_loc(sharer_id, lat, lon, idx)
                    time.sleep(interval)

                if not stop_event.is_set():
                    try:
                        self._post_json_any(
                            f"/rides/{ride_id}/pickup",
                            {},
                            headers=self._request_headers("manual"),
                        )
                        self.event_queue.put(("ride_status", f"Ride {ride_id}: sharing (picked up)"))
                        self.event_queue.put(("rides_refresh", None))
                    except Exception as exc:  # pylint: disable=broad-except
                        self.event_queue.put(("ride_status", f"Ride {ride_id}: pickup mark failed: {exc}"))

                self.event_queue.put(("ride_status", f"Ride {ride_id}: enroute"))
                for idx, (lat, lon) in enumerate(rider_path):
                    if stop_event.is_set():
                        break
                    send_loc(sharer_id, lat, lon, idx)
                    send_loc(rider_id, lat, lon, idx)
                    time.sleep(interval)

                if not stop_event.is_set():
                    try:
                        self._post_json_any(
                            f"/rides/{ride_id}/arrived",
                            {},
                            headers=self._request_headers("manual"),
                        )
                        self.event_queue.put(("ride_status", f"Ride {ride_id}: arrived"))
                        self.event_queue.put(("rides_refresh", None))
                        # Simulate driver confirming finish immediately.
                        try:
                            self._post_json_any(
                                f"/rides/{ride_id}/finish",
                                {},
                                headers=self._request_headers("manual"),
                            )
                            self.event_queue.put(("ride_status", f"Ride {ride_id}: completed"))
                            self.event_queue.put(("rides_refresh", None))
                        except Exception as finish_exc:  # pylint: disable=broad-except
                            self.event_queue.put(("ride_status", f"Ride {ride_id}: completion failed: {finish_exc}"))
                    except Exception as exc:  # pylint: disable=broad-except
                        self.event_queue.put(("ride_status", f"Ride {ride_id}: completion failed: {exc}"))
            finally:
                self.ride_playbacks.pop(ride_id, None)
                if stop_event.is_set():
                    self.event_queue.put(("ride_status", f"Ride {ride_id}: playback stopped"))
                self.event_queue.put(("playback_update", None))

        thread = threading.Thread(target=task, daemon=True)
        self.ride_playbacks[ride_id] = {"stop": stop_event, "thread": thread}
        thread.start()
        self.event_queue.put(("playback_update", None))

    def _play_ride_route(self) -> None:
        ride_id = self._ride_id_value()
        if ride_id is None:
            QtWidgets.QMessageBox.warning(self, "Ride", "Select a ride first.")
            return
        ride = self._find_ride(ride_id)
        if not ride:
            QtWidgets.QMessageBox.warning(self, "Ride", f"Ride {ride_id} not found.")
            return
        rider_id = ride.get("riderId")
        sharer_id = ride.get("sharerId")
        if rider_id is None or sharer_id is None:
            QtWidgets.QMessageBox.warning(
                self, "Ride", "Ride needs both rider and sharer to simulate."
            )
            return
        pickup = ride.get("pickup") or {}
        dest = ride.get("destination") or {}
        speed = float(self.ride_speed_spin.value()) if hasattr(self, "ride_speed_spin") else 12.0
        self._start_route_playback(ride_id, rider_id, sharer_id, pickup, dest, speed)
        self.event_queue.put(("playback_update", None))

    def _stop_playbacks(self, ride_ids: Iterable[int], reason: str = "playback stopped") -> None:
        targets = [int(rid) for rid in ride_ids if rid is not None]
        for rid in targets:
            entry = self.ride_playbacks.get(rid)
            if not entry:
                continue
            stop = entry.get("stop")
            thread = entry.get("thread")
            if stop:
                stop.set()
            if thread:
                thread.join(timeout=2)
            if rid in self.ride_playbacks:
                self.ride_playbacks.pop(rid, None)
            self.event_queue.put(("ride_status", f"Ride {rid}: {reason}"))
            self.event_queue.put(("playback_update", None))

    def _stop_ride_playback(self) -> None:
        ride_id = self._ride_id_value()
        if ride_id is not None and ride_id in self.ride_playbacks:
            self._stop_playbacks([ride_id])
        elif ride_id is None:
            self._stop_playbacks(list(self.ride_playbacks.keys()))

    def _refresh_conversation(self, source: str) -> None:
        if not hasattr(self, "msg_user_a_combo") or not hasattr(
            self, "msg_user_b_combo"
        ):
            return
        if len(self.users_payload) < 2:
            self._refresh_users(source, include_all=True)
            if source == "manual":
                QtWidgets.QMessageBox.information(
                    self, "Messaging", "Loading users for conversation… try again."
                )
            return
        user_a, user_b = self._ensure_conversation_selection()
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
        self._set_loading("messages", True)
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
            finally:
                self.event_queue.put(("loading_done", "messages"))

        threading.Thread(target=task, daemon=True).start()

    def _refresh_conversation_list(self, source: str) -> None:
        base_user = self._combo_user_id(getattr(self, "adv_user_combo", None))
        if base_user is None:
            # Auto-pick the first user if none selected.
            for user in self.users_payload:
                if user.get("id") is not None:
                    base_user = int(user.get("id"))
                    self._set_combo_selection(self.adv_user_combo, base_user)
                    break
        if base_user is None:
            if source == "manual":
                QtWidgets.QMessageBox.information(
                    self, "Messaging", "Select a primary user (no users loaded yet)."
                )
            return
        self._set_loading("messages", True)

        def task():
            try:
                data = self._fetch_json_any(
                    f"/messages/conversations?userId={base_user}",
                    headers=self._request_headers(source),
                )
                if not isinstance(data, list):
                    raise ValueError("Expected a JSON array.")
                self.conv_list_payload = data
                self.conv_list_error = None
                self.event_queue.put(("messages_refresh", None))
                self.event_queue.put(("conv_list", None))
                self.event_queue.put(("conv_thread_refresh", None))
                if source != "auto":
                    self.queue_log(f"/messages/conversations returned {len(data)} for user {base_user}")
            except Exception as exc:  # pylint: disable=broad-except
                self.conv_list_error = str(exc)
                self.event_queue.put(("conv_list_error", str(exc)))
            finally:
                self.event_queue.put(("loading_done", "messages"))

        threading.Thread(target=task, daemon=True).start()

    def _refresh_conversation_thread(self) -> None:
        base_user = self._combo_user_id(getattr(self, "adv_user_combo", None))
        partner = self.conv_partner_id
        if base_user is None or partner is None:
            return
        self._set_loading("messages", True)

        def task():
            try:
                data = self._fetch_json_any(
                    f"/messages?userA={base_user}&userB={partner}",
                    headers=self._request_headers("manual"),
                )
                if not isinstance(data, list):
                    raise ValueError("Expected a JSON array.")
                self.conv_thread_payload = data
                self.conv_thread_error = None
                self.event_queue.put(("conv_thread", None))
                if True:
                    self.queue_log(f"/messages thread {base_user}<->{partner} returned {len(data)}")
            except Exception as exc:  # pylint: disable=broad-except
                self.conv_thread_error = str(exc)
                self.event_queue.put(("conv_thread_error", str(exc)))
            finally:
                self.event_queue.put(("loading_done", "messages"))

        threading.Thread(target=task, daemon=True).start()

    def _toggle_adv_direction(self) -> None:
        self.conv_direction_primary = not self.conv_direction_primary
        self.adv_direction_btn.setChecked(self.conv_direction_primary)
        self.adv_direction_btn.setText(
            "Send as primary" if self.conv_direction_primary else "Send as partner"
        )

    def _set_msg_view(self, view: str) -> None:
        if view == "simple":
            self.msg_simple_btn.setChecked(True)
            self.msg_adv_btn.setChecked(False)
            self.msg_stack.setCurrentIndex(0)
            self._refresh_conversation_list("manual")
        else:
            self.msg_simple_btn.setChecked(False)
            self.msg_adv_btn.setChecked(True)
            self.msg_stack.setCurrentIndex(1)
            self._refresh_conversation("manual")

    def _adv_convo_selected(self) -> None:
        row = self.adv_convo_table.currentRow()
        if row < 0 or row >= len(self.conv_list_payload):
            self.conv_partner_id = None
            return
        partner = self.conv_list_payload[row].get("userId")
        self.conv_partner_id = int(partner) if partner is not None else None
        self._refresh_conversation_thread()

    def _send_adv_message(self) -> None:
        base_user = self._combo_user_id(getattr(self, "adv_user_combo", None))
        partner = self.conv_partner_id
        if base_user is None or partner is None:
            QtWidgets.QMessageBox.information(self, "Messaging", "Select a conversation first.")
            return
        sender = base_user if self.conv_direction_primary else partner
        receiver = partner if self.conv_direction_primary else base_user
        body = self.adv_message_edit.text().strip()
        if not body:
            QtWidgets.QMessageBox.information(self, "Messaging", "Type a message.")
            return

        def task():
            try:
                self._post_json_any(
                    "/messages",
                    {"senderId": sender, "receiverId": receiver, "message": body},
                    headers=self._request_headers("manual"),
                )
                self.queue_log(f"Message {sender}->{receiver} sent")
                self.event_queue.put(("messages_refresh", None))
                self._refresh_conversation_list("manual")
                self._refresh_conversation_thread()
                QtCore.QTimer.singleShot(0, lambda: self.adv_message_edit.clear())
            except Exception as exc:  # pylint: disable=broad-except
                self.queue_log(f"Advanced send failed: {exc}")
                self.event_queue.put(("message_status", f"Send failed: {exc}"))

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

    def _selected_validation_changed(self) -> None:
        tu_id = self._selected_validation_tu_id()
        if not tu_id:
            self.validation_text_label.setText("Select a validation entry")
            self.validation_image_label.setText("No image")
            self.validation_image_label.setPixmap(QtGui.QPixmap())
            return
        record = next((r for r in self.validations_payload if str(r.get("tuId")) == tu_id), None)
        if not record:
            return
        name = "Pending user"
        user = next((u for u in self.users_payload if str(u.get("tuId")) == tu_id), None)
        if user:
            name = f"{user.get('fName','')} {user.get('lName','')}".strip() or name
        self.validation_text_label.setText(f"{name}\nTU Id: {tu_id}")

        url = record.get("imageUrl")
        if not url:
            self.validation_image_label.setText("No image")
            self.validation_image_label.setPixmap(QtGui.QPixmap())
            self.validation_loading.setVisible(False)
            return

        self.validation_loading.setVisible(True)
        def fetch():
            try:
                with request.urlopen(url, timeout=8) as resp:
                    data = resp.read()
                pix = QtGui.QPixmap()
                if pix.loadFromData(data):
                    scaled = pix.scaled(
                        self.validation_image_label.width(),
                        self.validation_image_label.height(),
                        QtCore.Qt.KeepAspectRatio,
                        QtCore.Qt.SmoothTransformation,
                    )
                    QtCore.QTimer.singleShot(
                        0,
                        lambda: (
                            self.validation_image_label.setPixmap(scaled),
                            self.validation_loading.setVisible(False),
                        ),
                    )
                else:
                    QtCore.QTimer.singleShot(
                        0,
                        lambda: (
                            self.validation_image_label.setText("Image failed"),
                            self.validation_loading.setVisible(False),
                        ),
                    )
            except Exception:
                QtCore.QTimer.singleShot(
                    0,
                    lambda: (
                        self.validation_image_label.setText("Image failed"),
                        self.validation_loading.setVisible(False),
                    ),
                )

        threading.Thread(target=fetch, daemon=True).start()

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

    def _decide_all_validations(self, verified: bool) -> None:
        if not self.validations_payload:
            QtWidgets.QMessageBox.information(
                self, "Validation", "No validation entries to process."
            )
            return
        def task():
            processed = 0
            for entry in list(self.validations_payload):
                tu_id = entry.get("tuId")
                if not tu_id:
                    continue
                try:
                    self._post_json_any(
                        f"/validations/{tu_id}/decision",
                        {"verified": verified},
                        headers=self._request_headers("manual"),
                    )
                    processed += 1
                except Exception as exc:  # pylint: disable=broad-except
                    self.queue_log(f"/validations/{tu_id}/decision failed: {exc}")
            if processed:
                self.queue_log(
                    f"Validation bulk -> {'approved' if verified else 'rejected'} ({processed})"
                )
                self.event_queue.put(("validation_refresh", None))
                self.event_queue.put(("users_refresh", None))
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
            if lat_text:
                latitude = float(lat_text)
            else:
                latitude, _ = self._random_towson_point()
            if lon_text:
                longitude = float(lon_text)
            else:
                _, longitude = self._random_towson_point()
        except ValueError:
            self.event_queue.put(("add_status", "Add user error: invalid coordinates."))
            return

        image_url = self.add_image_edit.text().strip()
        should_request = self.add_request_checkbox.isChecked()
        simulated = self.add_simulated_checkbox.isChecked()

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
            "profileImage": image_url or None,
            "simulated": simulated,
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
                latitude, longitude = self._random_towson_point()
                latitude = round(latitude, 6)
                longitude = round(longitude, 6)
                payload = {
                    "tuId": tu_id,
                    "fName": first,
                    "lName": last,
                    "password": f"pass{tu_id}",
                    "isSharing": random.random() > 0.5,
                    "verified": random.random() > 0.5,
                    "location": {"latitude": latitude, "longitude": longitude},
                    "simulated": False,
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

    def _selected_ride_changed(self) -> None:
        if not hasattr(self, "ride_table"):
            return
        row = self.ride_table.currentRow()
        if row < 0 or row >= len(self.rides_payload):
            self.selected_ride_id = None
            return
        ride = self.rides_payload[row]
        ride_id = ride.get("id")
        self.selected_ride_id = int(ride_id) if ride_id is not None else None
        if self.selected_ride_id is not None and self.ride_id_edit:
            self.ride_id_edit.setText(str(self.selected_ride_id))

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

    def _start_login_pulse(self) -> None:
        if self.login_pulse_timer and self.login_pulse_running:
            return
        if not self.login_pulse_timer:
            self.login_pulse_timer = QtCore.QTimer(self)
            self.login_pulse_timer.setInterval(3000)
            self.login_pulse_timer.timeout.connect(self._send_login_pulse)
        self.login_pulse_running = True
        self.login_pulse_timer.start()
        self.queue_log("Login pulse started for all users")

    def _stop_login_pulse(self) -> None:
        if self.login_pulse_timer:
            self.login_pulse_timer.stop()
            self.login_pulse_timer = None
        self.login_pulse_running = False
        self.queue_log("Login pulse stopped (no logout sent)")

    def _logout_all_users(self) -> None:
        self._stop_login_pulse()
        self._stop_single_login_pulse()
        def task():
            for user in self.users_payload:
                uid = user.get("id")
                if uid is None:
                    continue
                try:
                    self._post_json_any(
                        "/sessions/heartbeat",
                        {"userId": uid, "loggedIn": False},
                        headers=self._request_headers("manual"),
                    )
                except Exception:
                    continue
            self._refresh_login_status("manual")
            self.queue_log("All users logged out")
        threading.Thread(target=task, daemon=True).start()

    def _set_dev_flag(self, is_dev: bool) -> None:
        row = self.user_table.currentRow()
        if row < 0 or row >= len(self.users_payload):
            QtWidgets.QMessageBox.information(self, "Dev flag", "Select a user first.")
            return
        user_id = self.users_payload[row].get("id")
        if user_id is None:
            QtWidgets.QMessageBox.warning(self, "Dev flag", "User id missing.")
            return

        def task():
            try:
                result = self._post_json_any(
                    f"/dev/users/{user_id}",
                    {"isDev": is_dev},
                    headers=self._request_headers("manual"),
                )
                self.queue_log(f"User {user_id} dev set to {result.get('isDev')}")
                self.event_queue.put(("users_refresh", None))
            except Exception as exc:  # pylint: disable=broad-except
                self.queue_log(f"Dev flag update failed: {exc}")

        threading.Thread(target=task, daemon=True).start()

    def _send_login_pulse(self) -> None:
        if not self.login_pulse_running or not self.login_pulse_timer:
            return
        def task():
            for user in self.users_payload:
                uid = user.get("id")
                if uid is None:
                    continue
                try:
                    self._post_json_any(
                        "/sessions/heartbeat",
                        {"userId": uid, "loggedIn": True},
                        headers=self._request_headers("manual"),
                    )
                except Exception:
                    continue
            self._refresh_login_status("auto")
        threading.Thread(target=task, daemon=True).start()

    def _start_single_login_pulse(self) -> None:
        uid = self.login_single_id_edit.text().strip()
        if not uid and hasattr(self, "user_table"):
            row = self.user_table.currentRow()
            if row is not None and row >= 0 and row < len(self.users_payload):
                uid = str(self.users_payload[row].get("id") or "")
        try:
            uid_int = int(uid)
        except Exception:
            QtWidgets.QMessageBox.information(self, "Login pulse", "Enter a valid user id.")
            return
        self.login_single_pulse_user = uid_int
        if not self.login_single_pulse_timer:
            self.login_single_pulse_timer = QtCore.QTimer(self)
            self.login_single_pulse_timer.setInterval(3000)
            self.login_single_pulse_timer.timeout.connect(self._send_single_login_pulse)
        self.login_single_pulse_timer.start()
        self.queue_log(f"Login pulse started for user {uid_int}")

    def _stop_single_login_pulse(self) -> None:
        if self.login_single_pulse_timer:
            self.login_single_pulse_timer.stop()
            self.login_single_pulse_timer = None
        self.login_single_pulse_user = None
        self.queue_log("Single login pulse stopped")

    def _send_single_login_pulse(self) -> None:
        if self.login_single_pulse_user is None or self.login_single_pulse_timer is None:
            return
        uid = self.login_single_pulse_user
        if uid is None:
            return
        def task():
            try:
                self._post_json_any(
                    "/sessions/heartbeat",
                    {"userId": uid, "loggedIn": True},
                    headers=self._request_headers("manual"),
                )
            except Exception:
                return
            self._refresh_login_status("auto")
        threading.Thread(target=task, daemon=True).start()

    # DEV RIDE HELPERS ---------------------------------------------------
    def _int_from_edit(self, edit: Optional[QtWidgets.QLineEdit]) -> Optional[int]:
        if edit is None:
            return None
        try:
            return int(edit.text().strip())
        except Exception:
            return None

    def _user_by_id(self, user_id: Optional[int]) -> Optional[Dict[str, Any]]:
        if user_id is None:
            return None
        for user in self.users_payload:
            try:
                if int(user.get("id")) == int(user_id):
                    return user
            except Exception:
                continue
        return None

    def _active_ride_for_user(self, user_id: int, role: str = "rider") -> Optional[Dict[str, Any]]:
        active_status = {"searching", "offered", "accepted", "sharing", "enroute", "arrived"}
        field = "riderId" if role == "rider" else "sharerId"
        for ride in self.rides_payload:
            if ride.get(field) == user_id and ride.get("status") in active_status:
                return ride
        return None

    def _dev_user_status(self, user_id: int, role: str) -> str:
        ride = self._active_ride_for_user(user_id, role=role)
        if ride:
            phase = ""
            state = self.dev_simulations.get(int(ride.get("id") or -1))
            if state:
                phase = f" dev:{state.get('phase')}"
            return f"{ride.get('status')} (ride {ride.get('id')}){phase}"
        return "Idle"

    def _update_dev_ride_view(self) -> None:
        if not hasattr(self, "dev_rider_table"):
            return
        dev_riders = [
            u for u in self.users_payload if self.dev_flags.get(int(u.get("id") or -1), False)
        ]
        rider_rows = [
            (
                str(u.get("id", "")),
                self._user_display_name(u.get("id")),
                self._dev_user_status(int(u.get("id")), "rider"),
            )
            for u in dev_riders
        ]
        self.dev_rider_table.setRowCount(len(rider_rows))
        for row, vals in enumerate(rider_rows):
            for col, value in enumerate(vals):
                self.dev_rider_table.setItem(row, col, QtWidgets.QTableWidgetItem(value))

        dev_sharers = [
            u
            for u in self.users_payload
            if self.dev_flags.get(int(u.get("id") or -1), False) and u.get("isSharing")
        ]
        sharer_rows = [
            (
                str(u.get("id", "")),
                self._user_display_name(u.get("id")),
                self._dev_user_status(int(u.get("id")), "sharer"),
            )
            for u in dev_sharers
        ]
        self.dev_sharer_table.setRowCount(len(sharer_rows))
        for row, vals in enumerate(sharer_rows):
            for col, value in enumerate(vals):
                self.dev_sharer_table.setItem(row, col, QtWidgets.QTableWidgetItem(value))

    def _dev_lock_user(self, user_id: int) -> None:
        try:
            self._post_json_any(
                f"/dev/sim-lock/{user_id}", {}, headers=self._request_headers("manual")
            )
        except Exception:
            return

    def _dev_unlock_users(self, user_ids: Iterable[int]) -> None:
        for uid in user_ids or []:
            try:
                self._post_json_any(
                    f"/dev/sim-unlock/{uid}", {}, headers=self._request_headers("manual")
                )
            except Exception:
                continue

    def _dev_current_ride_ids(self) -> Tuple[Optional[Dict[str, Any]], Optional[int], Optional[int]]:
        rider_id = self._int_from_edit(getattr(self, "dev_rider_id_edit", None))
        driver_id = self._int_from_edit(getattr(self, "dev_driver_id_edit", None))
        ride = self._active_ride_for_user(rider_id, role="rider") if rider_id is not None else None
        if ride and driver_id is None:
            driver_id = ride.get("sharerId")
        return ride, rider_id, driver_id

    def _create_temp_rider_near(self, driver: Dict[str, Any]) -> Optional[int]:
        loc = driver.get("location") or {}
        try:
            lat = float(loc.get("latitude"))
            lon = float(loc.get("longitude"))
        except Exception:
            lat, lon = self._random_towson_point()
        # small offset so pickup is near driver
        dest_lat, dest_lon = self._random_dest_near(lat, lon, max_km=0.6)
        suffix = random.randint(1000, 9999)
        payload = {
            "tuId": f"dev-rider-{suffix}",
            "fName": "Dev",
            "lName": f"Rider{suffix}",
            "password": "password",
            "verified": True,
            "isSharing": False,
            "simulated": True,
            "location": {"latitude": dest_lat, "longitude": dest_lon},
        }
        try:
            created = self._post_json_any("/users", payload, headers=self._request_headers("manual"))
            self.queue_log(f"Created temp rider {created.get('id')} for dev sharer {driver.get('id')}")
            return int(created.get("id"))
        except Exception as exc:  # pylint: disable=broad-except
            QtWidgets.QMessageBox.warning(self, "Dev rides", f"Temp rider create failed: {exc}")
            return None

    def _start_dev_pickup_drive(self, ride: Dict[str, Any], rider_id: int, driver_id: int) -> None:
        ride_id = int(ride.get("id"))
        if ride_id in self.dev_simulations:
            existing = self.dev_simulations.pop(ride_id, None)
            self._dev_unlock_users((existing or {}).get("locked_ids", []))
        pickup = ride.get("pickup") or {}
        dest = ride.get("destination") or {}
        rider_loc = self._user_location(rider_id) or pickup
        driver_loc = self._user_location(driver_id) or pickup
        try:
            pickup_lat = float(pickup.get("latitude"))
            pickup_lon = float(pickup.get("longitude"))
            dest_lat = float(dest.get("latitude"))
            dest_lon = float(dest.get("longitude"))
            driver_lat = float(driver_loc.get("latitude"))
            driver_lon = float(driver_loc.get("longitude"))
        except Exception:
            QtWidgets.QMessageBox.warning(self, "Dev rides", "Invalid coordinates for ride.")
            return
        if not self._ensure_graph_loaded():
            QtWidgets.QMessageBox.warning(self, "Dev rides", f"Graph unavailable: {self.graph_error}")
            return

        speed = float(self.ride_speed_spin.value()) if hasattr(self, "ride_speed_spin") else 12.0
        fps_target = 30.0
        interval = 1.0 / fps_target
        step_m = max(0.5, speed * interval)
        try:
            leg1 = self._build_route(driver_lat, driver_lon, pickup_lat, pickup_lon)
            leg2 = self._build_route(pickup_lat, pickup_lon, dest_lat, dest_lon)
        except Exception as exc:  # pylint: disable=broad-except
            QtWidgets.QMessageBox.warning(self, "Dev rides", f"Route build failed: {exc}")
            return
        path_to_pickup = self._densify_path(leg1, step_m)
        enroute_path = self._densify_path(leg2, step_m)

        stop_event = threading.Event()
        state = {
            "ride_id": ride_id,
            "rider_id": rider_id,
            "driver_id": driver_id,
            "phase": "to_pickup",
            "stop": stop_event,
            "enroute_path": enroute_path,
            "locked_ids": [],
        }
        self.dev_simulations[ride_id] = state

        def send_loc(user_id: int, lat: float, lon: float, step_idx: int) -> None:
            headers = self._request_headers("manual")
            headers["Content-Type"] = "application/json"
            headers["X-TUR-DEV-OVERRIDE"] = "1"
            payload = json.dumps({"latitude": lat, "longitude": lon}).encode("utf-8")
            try:
                self._send_request_any(
                    f"/users/{user_id}/location", "PATCH", headers=headers, data=payload
                )
                self.event_queue.put(("user_loc_update", (user_id, lat, lon, step_idx)))
            except Exception as exc:  # pylint: disable=broad-except
                self.queue_log(f"Dev ride location update failed for {user_id}: {exc}")

        def worker():
            try:
                for idx, (lat, lon) in enumerate(path_to_pickup):
                    if stop_event.is_set():
                        break
                    send_loc(driver_id, lat, lon, idx)
                    time.sleep(interval)
                if stop_event.is_set():
                    return
                state["phase"] = "await_pickup"
                self.event_queue.put(("ride_status", f"Ride {ride_id}: driver reached rider"))
                self.event_queue.put(("rides_refresh", None))
                self.event_queue.put(("simulation_update", None))
            finally:
                state["thread"] = None

        thread = threading.Thread(target=worker, daemon=True)
        state["thread"] = thread
        thread.start()
        self.event_queue.put(("simulation_update", None))

    def _start_dev_enroute_drive(
        self, ride: Dict[str, Any], rider_id: int, driver_id: int, state: Dict[str, Any]
    ) -> None:
        ride_id = int(ride.get("id"))
        enroute_path = state.get("enroute_path") or []
        if not enroute_path:
            QtWidgets.QMessageBox.warning(self, "Dev rides", "No route cached for destination.")
            return
        stop_event = state.get("stop") or threading.Event()
        state["stop"] = stop_event
        state["phase"] = "enroute"
        fps_target = 30.0
        interval = 1.0 / fps_target

        def send_loc(user_id: int, lat: float, lon: float, step_idx: int) -> None:
            headers = self._request_headers("manual")
            headers["Content-Type"] = "application/json"
            headers["X-TUR-DEV-OVERRIDE"] = "1"
            payload = json.dumps({"latitude": lat, "longitude": lon}).encode("utf-8")
            try:
                self._send_request_any(
                    f"/users/{user_id}/location", "PATCH", headers=headers, data=payload
                )
                self.event_queue.put(("user_loc_update", (user_id, lat, lon, step_idx)))
            except Exception as exc:  # pylint: disable=broad-except
                self.queue_log(f"Dev ride location update failed for {user_id}: {exc}")

        def worker():
            try:
                for idx, (lat, lon) in enumerate(enroute_path):
                    if stop_event.is_set():
                        break
                    send_loc(driver_id, lat, lon, idx)
                    send_loc(rider_id, lat, lon, idx)
                    time.sleep(interval)
                if stop_event.is_set():
                    return
                state["phase"] = "arrived"
                try:
                    self._post_json_any(
                        f"/rides/{ride_id}/arrived", {}, headers=self._request_headers("manual")
                    )
                    self.event_queue.put(("ride_status", f"Ride {ride_id}: arrived"))
                except Exception as exc:  # pylint: disable=broad-except
                    self.queue_log(f"Dev ride arrived failed: {exc}")
                self.event_queue.put(("rides_refresh", None))
                self.event_queue.put(("simulation_update", None))
            finally:
                state["thread"] = None

        thread = threading.Thread(target=worker, daemon=True)
        state["thread"] = thread
        thread.start()
        self.event_queue.put(("simulation_update", None))

    # DEV SIM HANDLERS ----------------------------------------------------
    def _dev_rider_selected(self) -> None:
        if not hasattr(self, "dev_rider_table"):
            return
        row = self.dev_rider_table.currentRow()
        if row is None or row < 0:
            return
        try:
            user_id = int(self.dev_rider_table.item(row, 0).text())
            if hasattr(self, "dev_rider_id_edit"):
                self.dev_rider_id_edit.setText(str(user_id))
        except Exception:
            return

    def _dev_sharer_selected(self) -> None:
        if not hasattr(self, "dev_sharer_table"):
            return
        row = self.dev_sharer_table.currentRow()
        if row is None or row < 0:
            return
        try:
            user_id = int(self.dev_sharer_table.item(row, 0).text())
            if hasattr(self, "dev_driver_id_edit"):
                self.dev_driver_id_edit.setText(str(user_id))
        except Exception:
            return

    def _dev_assign_driver(self) -> None:
        rider_id = self._int_from_edit(getattr(self, "dev_rider_id_edit", None))
        driver_id = self._int_from_edit(getattr(self, "dev_driver_id_edit", None))
        if driver_id is None and rider_id is None:
            QtWidgets.QMessageBox.warning(self, "Dev rides", "Select at least a dev rider or sharer.")
            return
        driver = self._user_by_id(driver_id) if driver_id is not None else None
        rider = self._user_by_id(rider_id) if rider_id is not None else None
        if driver is None:
            QtWidgets.QMessageBox.warning(self, "Dev rides", "Select a sharer (driver) first.")
            return
        if not driver.get("isSharing"):
            QtWidgets.QMessageBox.warning(self, "Dev rides", "Selected driver is not marked as sharing.")
            return
        driver_identifier = None
        try:
            driver_identifier = int(driver.get("id"))
        except Exception:
            driver_identifier = None
        busy = self._active_ride_for_user(driver_identifier, role="sharer") if driver_identifier is not None else None
        if busy:
            QtWidgets.QMessageBox.warning(
                self,
                "Dev rides",
                f"Driver already on ride {busy.get('id')}. Finish or cancel that first.",
            )
            return

        # Auto-create a rider near the dev sharer if none provided.
        if rider is None:
            created_id = self._create_temp_rider_near(driver)
            if created_id is None:
                return
            rider_id = created_id
            rider = self._user_by_id(rider_id)
            if hasattr(self, "dev_rider_id_edit"):
                self.dev_rider_id_edit.setText(str(rider_id))
            self.event_queue.put(("users_refresh", None))

        if rider_id is None or rider is None:
            QtWidgets.QMessageBox.warning(self, "Dev rides", "Unable to resolve rider.")
            return
        if not self.dev_flags.get(int(rider_id), False):
            QtWidgets.QMessageBox.warning(self, "Dev rides", "Rider is not marked as a dev user.")
            return

        # Find or create a ride for this dev rider.
        ride = self._active_ride_for_user(rider_id, role="rider")
        if ride is None:
            pickup_loc = rider.get("location") or {}
            try:
                pickup_lat = float(pickup_loc.get("latitude"))
                pickup_lon = float(pickup_loc.get("longitude"))
            except (TypeError, ValueError):
                pickup_lat, pickup_lon = self._random_towson_point()
            dest_lat, dest_lon = self._random_dest_near(pickup_lat, pickup_lon)
            try:
                ride = self._post_json_any(
                    "/rides/create-waiting",
                    {
                        "riderId": rider_id,
                        "pickup": {"latitude": pickup_lat, "longitude": pickup_lon},
                        "destination": {"latitude": dest_lat, "longitude": dest_lon},
                        "price": 0,
                    },
                    headers=self._request_headers("manual"),
                )
                self.event_queue.put(("rides_refresh", None))
            except Exception as exc:  # pylint: disable=broad-except
                QtWidgets.QMessageBox.warning(self, "Dev rides", f"Failed to create ride: {exc}")
                return
        ride_id = int(ride.get("id"))

        # Accept with selected driver if not already.
        if ride.get("sharerId") != driver_id:
            try:
                ride = self._post_json_any(
                    f"/rides/{ride_id}/accept",
                    {"sharerId": driver_id},
                    headers=self._request_headers("manual"),
                )
                self.event_queue.put(("rides_refresh", None))
            except Exception as exc:  # pylint: disable=broad-except
                QtWidgets.QMessageBox.warning(self, "Dev rides", f"Accept failed: {exc}")
                return

        # Kick off simulated drive to pickup.
        self._start_dev_pickup_drive(ride, rider_id, driver_id)

    def _dev_sim_pickup(self) -> None:
        ride, rider_id, driver_id = self._dev_current_ride_ids()
        if ride is None:
            QtWidgets.QMessageBox.warning(self, "Dev rides", "No active dev ride for selected rider.")
            return
        ride_id = int(ride.get("id"))
        state = self.dev_simulations.get(ride_id) or {}
        phase = state.get("phase")
        if phase not in {"await_pickup"}:
            QtWidgets.QMessageBox.information(self, "Dev rides", "Driver has not reached rider yet.")
            return
        # Lock dev users so iOS updates do not override.
        locked_ids = []
        if rider_id is not None and self.dev_flags.get(int(rider_id), False):
            self._dev_lock_user(rider_id)
            locked_ids.append(int(rider_id))
        if driver_id is not None and self.dev_flags.get(int(driver_id), False):
            self._dev_lock_user(driver_id)
            locked_ids.append(int(driver_id))
        state["locked_ids"] = locked_ids
        try:
            self._post_json_any(f"/rides/{ride_id}/pickup", {}, headers=self._request_headers("manual"))
            self.event_queue.put(("ride_status", f"Ride {ride_id}: picked up"))
            self.event_queue.put(("rides_refresh", None))
        except Exception as exc:  # pylint: disable=broad-except
            QtWidgets.QMessageBox.warning(self, "Dev rides", f"Pickup failed: {exc}")
            return
        self._start_dev_enroute_drive(ride, rider_id, driver_id, state)

    def _dev_sim_finish(self) -> None:
        ride, rider_id, driver_id = self._dev_current_ride_ids()
        if ride is None:
            QtWidgets.QMessageBox.warning(self, "Dev rides", "No active dev ride for selected rider.")
            return
        ride_id = int(ride.get("id"))
        try:
            if ride.get("status") != "arrived":
                self._post_json_any(
                    f"/rides/{ride_id}/arrived", {}, headers=self._request_headers("manual")
                )
            self._post_json_any(
                f"/rides/{ride_id}/finish",
                {"sharerId": driver_id} if driver_id is not None else {},
                headers=self._request_headers("manual"),
            )
            self.event_queue.put(("ride_status", f"Ride {ride_id}: finished"))
            self.event_queue.put(("rides_refresh", None))
        except Exception as exc:  # pylint: disable=broad-except
            QtWidgets.QMessageBox.warning(self, "Dev rides", f"Finish failed: {exc}")
        finally:
            state = self.dev_simulations.pop(ride_id, None)
            self._dev_unlock_users((state or {}).get("locked_ids", []))
            self.event_queue.put(("simulation_update", None))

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
        return f"http://localhost:{self.local_port}"

    def _create_user_combo(self) -> QtWidgets.QComboBox:
        combo = QtWidgets.QComboBox()
        combo.setSizeAdjustPolicy(QtWidgets.QComboBox.AdjustToContents)
        combo.addItem("Select user", None)
        return combo

    def _populate_user_combos(self) -> None:
        combo_names = [
            "msg_user_a_combo",
            "msg_user_b_combo",
            "ride_rider_combo",
            "ride_sharer_combo",
            "adv_user_combo",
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

    def _ensure_conversation_selection(self) -> Tuple[Optional[int], Optional[int]]:
        user_a, user_b = self._selected_conversation_ids()
        if user_a and user_b and user_a != user_b:
            return user_a, user_b
        available = [u.get("id") for u in self.users_payload if u.get("id") is not None]
        if len(available) >= 2:
            user_a, user_b = available[0], available[1]
            self._set_combo_selection(self.msg_user_a_combo, user_a)
            self._set_combo_selection(self.msg_user_b_combo, user_b)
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
        self.auto_start_server = data.get("auto_start_server", self.auto_start_server)

    def _save_preferences(self) -> None:
        data = {
            "refresh": self.refresh_seconds,
            "auto_refresh": self.auto_refresh_checkbox.isChecked()
            if hasattr(self, "auto_refresh_checkbox")
            else self.auto_refresh_enabled,
            "local_port": self.local_port,
            "log_refresh": self.log_refresh_seconds,
            "auto_log_refresh": self.auto_log_refresh,
            "auto_start_server": self.auto_start_server,
        }
        try:
            PREFS_FILE.write_text(json.dumps(data, indent=2), encoding="utf-8")
        except Exception:
            pass

    def _toggle_auto_refresh(self, checked: bool) -> None:
        self.auto_refresh_enabled = checked
        self._apply_refresh_state(self.controller.is_running)
        self._save_preferences()

    def _toggle_auto_start(self, checked: bool) -> None:
        self.auto_start_server = bool(checked)
        self._save_preferences()

    def _local_port_changed(self, value: int) -> None:
        self.local_port = int(value)
        self._update_base_label()
        self._save_preferences()
        self._sync_server_status()

    def _apply_refresh_state(self, running: bool) -> None:
        if hasattr(self, "refresh_timer"):
            if running and self.auto_refresh_enabled:
                self.refresh_timer.start()
                # kick once when enabling
                self._refresh_health("manual")
                self._refresh_users("manual")
                self._refresh_validations("manual")
            else:
                self.refresh_timer.stop()

        if getattr(self, "server_log_timer", None):
            if running and self.auto_log_refresh:
                self.server_log_timer.start()
            else:
                self.server_log_timer.stop()

        if hasattr(self, "persistence_timer"):
            if running:
                self.persistence_timer.start()
            else:
                self.persistence_timer.stop()

    def _start_local_server(self) -> None:
        self.controller.start(self.local_port)
        self._sync_server_status()

    def _stop_local_server(self) -> None:
        self.controller.stop()
        self.health_payload = None
        self.health_error = None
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
        if hasattr(self, "header_start_btn"):
            self.header_start_btn.setEnabled(not running)
        if hasattr(self, "header_stop_btn"):
            self.header_stop_btn.setEnabled(running)
        self._apply_refresh_state(running)
        if self._first_sync:
            self._first_sync = False
            if self.auto_start_server and not running:
                QtCore.QTimer.singleShot(50, self._start_local_server)
        if not running:
            self.health_status.setText("Health: — (server stopped)")
        if running and not self.sharer_wander_thread:
            self._start_sharer_wander()
        if not running and self.sharer_wander_thread:
            self._stop_sharer_wander()
        self._update_server_indicator()
        self._update_base_label()

    def _update_refresh_interval(self, value: float) -> None:
        self.refresh_seconds = max(float(value), MIN_REFRESH_SECONDS)
        self.refresh_timer.setInterval(int(self.refresh_seconds * 1000))
        self._save_preferences()

    def _update_log_refresh_interval(self, value: float) -> None:
        self.log_refresh_seconds = max(float(value), 0.5)
        if self.server_log_timer:
            self.server_log_timer.setInterval(int(self.log_refresh_seconds * 1000))
        self._save_preferences()

    def _toggle_server_log_auto(self, checked: bool) -> None:
        self.auto_log_refresh = checked
        if not self.server_log_timer:
            return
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
        if self.sharer_wander_thread:
            # Legacy jitter sim not needed when dedicated wander is running.
            self._stop_sharer_wander()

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
        if not self.controller.is_running:
            self._stop_sharer_wander()
        elif not self.sharer_wander_thread:
            self._start_sharer_wander()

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

    # Auto-wander for sharers (road-based). Ride playback overrides movement.
    def _start_sharer_wander(self) -> None:
        if self.sharer_wander_thread:
            return
        self.sharer_wander_stop.clear()
        self.sharer_wander_thread = threading.Thread(
            target=self._sharer_wander_loop, daemon=True
        )
        self.sharer_wander_thread.start()

    def _stop_sharer_wander(self) -> None:
        if not self.sharer_wander_thread:
            return
        self.sharer_wander_stop.set()
        self.sharer_wander_thread.join(timeout=2)
        self.sharer_wander_thread = None
        self.sharer_wander_state.clear()

    def _sharer_wander_loop(self) -> None:
        interval = 0.5
        step_m = 12.0 * interval  # ~27 mph default wander speed
        while not self.sharer_wander_stop.is_set():
            sharers = [
                u
                for u in self.users_payload
                if u.get("isSharing")
                and u.get("verified")
                and not u.get("simulated")
                and u.get("id") is not None
            ]
            active_sharers = {
                r.get("sharerId")
                for r in self.rides_payload
                if (r.get("status") or "").lower()
                in {"searching", "offered", "accepted", "sharing", "enroute"}
            }
            for user in sharers:
                if self.sharer_wander_stop.is_set():
                    break
                user_id = int(user.get("id"))
                if user_id in active_sharers:
                    # Ride sim takes priority.
                    self.sharer_wander_state.pop(user_id, None)
                    continue
                state = self.sharer_wander_state.get(user_id, {})
                path: List[Tuple[float, float]] = state.get("path") or []
                idx = int(state.get("idx") or 0)
                if not path or idx >= len(path):
                    try:
                        path = self._build_wander_path(user, step_m)
                        idx = 0
                        self.sharer_wander_state[user_id] = {"path": path, "idx": idx}
                    except Exception as exc:  # pylint: disable=broad-except
                        self.queue_log(f"Wander route failed for sharer {user_id}: {exc}")
                        continue
                if not path or idx >= len(path):
                    continue
                lat, lon = path[idx]
                headers = self._request_headers("manual")
                headers["Content-Type"] = "application/json"
                try:
                    self._send_request_any(
                        f"/users/{user_id}/location",
                        "PATCH",
                        headers=headers,
                        data=json.dumps({"latitude": lat, "longitude": lon}).encode("utf-8"),
                    )
                    self.sharer_wander_state[user_id]["idx"] = idx + 1
                except Exception as exc:  # pylint: disable=broad-except
                    self.queue_log(f"Wander move failed for sharer {user_id}: {exc}")
                    self.sharer_wander_state.pop(user_id, None)
            time.sleep(interval)

    def _build_wander_path(self, user: Dict[str, Any], step_m: float) -> List[Tuple[float, float]]:
        loc = user.get("location") or {}
        try:
            start_lat = float(loc.get("latitude"))
            start_lon = float(loc.get("longitude"))
        except (TypeError, ValueError):
            start_lat, start_lon = self._random_towson_point()
        dest_lat, dest_lon = self._random_dest_near(start_lat, start_lon)
        route = self._build_route(start_lat, start_lon, dest_lat, dest_lon)
        if not route:
            raise RuntimeError("Empty route")
        return self._densify_path(route, step_m)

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
                "latitude": float(location.get("latitude") or self._random_towson_point()[0]),
                "longitude": float(location.get("longitude") or self._random_towson_point()[1]),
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
        update_rides = False
        update_ride_history = False
        update_events = False
        update_login_status = False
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
                self._set_loading("health", False)
            elif kind == "health_error":
                self.health_payload = None
                self.health_error = payload
                update_health = True
                self._set_loading("health", False)
            elif kind == "users":
                self.users_payload = payload
                self.users_error = None
                update_users = True
                self._set_loading("users", False)
            elif kind == "users_error":
                self.users_error = payload
                update_users = True
                self._set_loading("users", False)
            elif kind == "validations":
                self.validations_payload = payload
                self.validations_error = None
                update_validations = True
                self._set_loading("validations", False)
            elif kind == "validations_error":
                self.validations_error = payload
                self.validations_payload = []
                update_validations = True
                self._set_loading("validations", False)
            elif kind == "messages":
                self.messages_payload = payload
                self.messages_error = None
                update_messages = True
                self._set_loading("messages", False)
            elif kind == "messages_error":
                self.messages_error = payload
                self.messages_payload = []
                update_messages = True
                self._set_loading("messages", False)
            elif kind == "rides":
                self.rides_payload = payload
                self.rides_error = None
                update_rides = True
                self._set_loading("rides", False)
            elif kind == "rides_error":
                self.rides_error = payload
                self.rides_payload = []
                update_rides = True
                self._set_loading("rides", False)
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
                self._set_loading("logs", False)
            elif kind == "server_logs_error":
                self.server_logs_error = payload
                self.server_logs_payload = []
                update_server_logs = True
                self._set_loading("logs", False)
            elif kind == "validation_refresh":
                self._refresh_validations("manual")
            elif kind == "users_refresh":
                self._refresh_users("manual")
            elif kind == "messages_refresh":
                self._refresh_conversation("manual")
            elif kind == "rides_refresh":
                self._refresh_rides("manual")
                self._refresh_ride_history("manual")
            elif kind == "conv_list":
                self._update_conv_list_view()
            elif kind == "conv_list_error":
                self.conv_list_error = str(payload)
                self._update_conv_list_view()
            elif kind == "conv_thread":
                self._update_conv_thread_view()
            elif kind == "conv_thread_error":
                self.conv_thread_error = str(payload)
                self._update_conv_thread_view()
            elif kind == "conv_thread_refresh":
                self._refresh_conversation_thread()
            elif kind == "ride_history":
                self.ride_history_payload = payload
                self.ride_history_error = None
                update_ride_history = True
                self._set_loading("ride_history", False)
            elif kind == "ride_history_error":
                self.ride_history_error = payload
                self.ride_history_payload = []
                update_ride_history = True
                self._set_loading("ride_history", False)
            elif kind == "events":
                self.events_payload = payload
                self.events_error = None
                update_events = True
                self._set_loading("events", False)
            elif kind == "events_error":
                self.events_error = payload
                self.events_payload = []
                update_events = True
                self._set_loading("events", False)
            elif kind == "events_refresh":
                self._refresh_events("manual")
            elif kind == "login_statuses":
                if isinstance(payload, list):
                    self.login_status_payload = {
                        int(item.get("userId")): item for item in payload if item.get("userId") is not None
                    }
                update_login_status = True
            elif kind == "login_statuses_error":
                update_login_status = True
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
            elif kind == "ride_status" and hasattr(self, "ride_status_label"):
                self.ride_status_label.setText(f"Rides: {payload}")
            elif kind == "loading_done":
                self._set_loading(str(payload), False)
            elif kind == "user_loc_update":
                try:
                    user_id, lat, lon, _step_idx = payload
                except Exception:
                    continue
                self._update_local_user_location(int(user_id), float(lat), float(lon))
                update_rides = True
                if self._map_view_enabled():
                    now = time.monotonic()
                    if now - self._last_map_render_ts >= (1.0 / MAP_RENDER_MAX_FPS):
                        self._render_map_view()
            elif kind == "playback_update":
                self._update_playback_ui()

        if update_health:
            self._update_health_label()
        if update_users:
            self._update_users_view()
            update_simulation = True
        if update_validations:
            self._update_validations_view()
        if update_messages:
            self._update_messages_view()
            self._update_conv_list_view()
            self._update_conv_thread_view()
        if update_rides:
            # Stop any local playback threads for rides that no longer exist on the server.
            active_ids = set()
            for ride in self.rides_payload:
                try:
                    active_ids.add(int(ride.get("id")))
                except Exception:
                    continue
            stale_ids = [rid for rid in list(self.ride_playbacks.keys()) if rid not in active_ids]
            if stale_ids:
                self._stop_playbacks(stale_ids, "removed; playback stopped")
            self._update_rides_view()
        if update_ride_history:
            self._update_ride_history_view()
        if update_events:
            self._update_events_view()
        if update_login_status:
            self._update_users_view()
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
        self._update_server_indicator()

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
            is_dev = self.dev_flags.get(int(user.get("id") or -1), False)
            data = [
                str(user.get("id", "")),
                str(user.get("tuId", "")),
                str(user.get("password", "")),
                full_name,
                "Yes" if user.get("isSharing") else "No",
                "Yes" if user.get("verified") else "No",
                "Yes" if is_dev else "No",
                "Yes" if self._is_user_logged_in(user.get("id")) else "No",
                "Yes" if user.get("simulated") else "No",
                str(location.get("latitude", "")),
                str(location.get("longitude", "")),
            ]
            for col, value in enumerate(data):
                item = QtWidgets.QTableWidgetItem(value)
                if col == 6 and is_dev:
                    item.setForeground(QtGui.QColor("#f5c542"))
                    item.setBackground(QtGui.QColor("#2b200f"))
                self.user_table.setItem(row, col, item)
        self._selected_user_changed()
        self._populate_user_combos()
        self._update_dev_ride_view()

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

    def _update_rides_view(self) -> None:
        if not hasattr(self, "ride_table"):
            return
        if self.rides_error:
            self.ride_status_label.setText(f"Rides: {self.rides_error}")
            self.ride_table.setRowCount(0)
            return
        self.ride_status_label.setText(f"Rides: {len(self.rides_payload)} record(s)")
        self.ride_table.setRowCount(len(self.rides_payload))
        map_enabled = self._map_view_enabled()
        active_ids = set()
        for row, ride in enumerate(self.rides_payload):
            if ride.get("status") in {"searching", "offered", "accepted", "sharing", "enroute", "arrived"}:
                rid = ride.get("id")
                if rid is not None:
                    active_ids.add(int(rid))
            pickup = ride.get("pickup") or {}
            dest = ride.get("destination") or {}
            target = self._current_target_for_ride(ride)
            rider_loc = self._user_location(ride.get("riderId"))
            sharer_loc = self._user_location(ride.get("sharerId"))
            rider_dist = (
                self._haversine_m(
                    float(rider_loc.get("latitude")),
                    float(rider_loc.get("longitude")),
                    float(target.get("latitude") or 0),
                    float(target.get("longitude") or 0),
                )
                if rider_loc and target
                else None
            )
            sharer_dist = (
                self._haversine_m(
                    float(sharer_loc.get("latitude")),
                    float(sharer_loc.get("longitude")),
                    float(target.get("latitude") or 0),
                    float(target.get("longitude") or 0),
                )
                if sharer_loc and target
                else None
            )

            def color_for_distance(dist: Optional[float]) -> QtGui.QColor:
                if dist is None:
                    return QtGui.QColor("#999")
                if dist > 5000:
                    return QtGui.QColor("#c0392b")  # red
                if dist > 1000:
                    return QtGui.QColor("#f39c12")  # amber
                return QtGui.QColor("#27ae60")  # green

            rider_loc_text = (
                f"{rider_loc.get('latitude', ''):.5f}, {rider_loc.get('longitude', ''):.5f}"
                if rider_loc
                else "—"
            )
            sharer_loc_text = (
                f"{sharer_loc.get('latitude', ''):.5f}, {sharer_loc.get('longitude', ''):.5f}"
                if sharer_loc
                else "—"
            )
            target_text = (
                f"{target.get('latitude', '')}, {target.get('longitude', '')}"
                if target
                else "—"
            )
            updated_at = ride.get("updatedAt", ride.get("createdAt", "")) or ""
            updated_text = self._format_timestamp(updated_at)
            dist_text = ""
            if rider_dist is not None or sharer_dist is not None:
                r_txt = f"R:{int(rider_dist)}m" if rider_dist is not None else "R:—"
                s_txt = f"S:{int(sharer_dist)}m" if sharer_dist is not None else "S:—"
                dist_text = f"{r_txt} {s_txt}"

            values = [
                str(ride.get("id", "")),
                ride.get("status", ""),
                self._user_display_name(ride.get("riderId")),
                self._user_display_name(ride.get("sharerId")),
                f"${float(ride.get('price', 0) or 0):.2f}"
                if (ride.get("price", 0) or 0) > 0
                else "Free",
                rider_loc_text,
                sharer_loc_text,
                target_text,
                updated_text,
                dist_text,
            ]
            for col, value in enumerate(values):
                item = QtWidgets.QTableWidgetItem(str(value))
                if not map_enabled:
                    if col == 5:
                        item.setForeground(color_for_distance(rider_dist))
                    if col == 6:
                        item.setForeground(color_for_distance(sharer_dist))
                self.ride_table.setItem(row, col, item)
        self._selected_ride_changed()
        if map_enabled:
            self._render_map_view()
        # Clear stale dev simulations when rides are gone or inactive.
        stale = [rid for rid in list(self.dev_simulations.keys()) if rid not in active_ids]
        for rid in stale:
            state = self.dev_simulations.pop(rid, None)
            if state:
                self._dev_unlock_users(state.get("locked_ids", []))
        self._update_dev_ride_view()

    def _update_ride_history_view(self) -> None:
        if not hasattr(self, "ride_history_table"):
            return
        if self.ride_history_error:
            self.ride_history_table.setRowCount(0)
            return
        table = self.ride_history_table
        table.setRowCount(len(self.ride_history_payload))
        for row, ride in enumerate(self.ride_history_payload):
            done = ride.get("completedAt") or ride.get("canceledAt") or ""
            price = ride.get("price", 0) or 0
            values = [
                str(ride.get("id", "")),
                str(ride.get("status", "")),
                self._user_display_name(ride.get("riderId")),
                self._user_display_name(ride.get("sharerId")),
                f"${float(price):.2f}" if price > 0 else "Free",
                self._format_timestamp(ride.get("createdAt", "") or ""),
                self._format_timestamp(ride.get("updatedAt", "") or ""),
                self._format_timestamp(done) if done else "—",
            ]
            for col, value in enumerate(values):
                item = QtWidgets.QTableWidgetItem(str(value))
                table.setItem(row, col, item)

    def _update_events_view(self) -> None:
        if not hasattr(self, "events_table"):
            return
        if self.events_error:
            self.events_table.setRowCount(0)
            return
        table = self.events_table
        table.setRowCount(len(self.events_payload))
        for row, ev in enumerate(self.events_payload):
            values = [
                str(ev.get("id", "")),
                ev.get("name", ""),
                ev.get("host", ""),
                self._format_timestamp(ev.get("start", "") or ""),
                self._format_timestamp(ev.get("end", "") or ""),
                str(ev.get("latitude", "")),
                str(ev.get("longitude", "")),
                ev.get("source", "") or "",
            ]
            for col, value in enumerate(values):
                item = QtWidgets.QTableWidgetItem(str(value))
                table.setItem(row, col, item)

    def _update_conv_list_view(self) -> None:
        if not hasattr(self, "adv_convo_table"):
            return
        if self.conv_list_error:
            self.adv_convo_table.setRowCount(0)
            return
        table = self.adv_convo_table
        table.setRowCount(len(self.conv_list_payload))
        for row, convo in enumerate(self.conv_list_payload):
            values = [
                self._user_display_name(convo.get("userId")),
                convo.get("lastMessage", ""),
                self._format_timestamp(convo.get("lastTimestamp", "") or ""),
            ]
            for col, value in enumerate(values):
                item = QtWidgets.QTableWidgetItem(str(value))
                table.setItem(row, col, item)
        if table.rowCount() > 0 and self.conv_partner_id is None:
            table.selectRow(0)
            self._adv_convo_selected()

    def _update_conv_thread_view(self) -> None:
        if not hasattr(self, "adv_chat_table"):
            return
        table = self.adv_chat_table
        if self.conv_thread_error:
            table.setRowCount(0)
            return
        base_user = self._combo_user_id(getattr(self, "adv_user_combo", None))
        table.setRowCount(len(self.conv_thread_payload))
        for row, msg in enumerate(self.conv_thread_payload):
            sender = msg.get("senderId")
            direction = "→" if sender == base_user else "←"
            values = [
                direction,
                msg.get("message", ""),
                self._format_timestamp(msg.get("timestamp", "") or ""),
            ]
            for col, value in enumerate(values):
                item = QtWidgets.QTableWidgetItem(str(value))
                if col == 1:
                    item.setFlags(item.flags() ^ QtCore.Qt.ItemIsEditable)
                    if sender == base_user:
                        # Blue bubble, right aligned
                        item.setBackground(QtGui.QColor("#2d7ef7"))
                        item.setForeground(QtGui.QColor("#fff"))
                        item.setTextAlignment(QtCore.Qt.AlignRight | QtCore.Qt.AlignVCenter)
                        item.setFont(QtGui.QFont("Helvetica", 10))
                        item.setData(QtCore.Qt.UserRole, "bubble-primary")
                    else:
                        # Gray bubble, left aligned
                        item.setBackground(QtGui.QColor("#444"))
                        item.setForeground(QtGui.QColor("#fff"))
                        item.setTextAlignment(QtCore.Qt.AlignLeft | QtCore.Qt.AlignVCenter)
                        item.setFont(QtGui.QFont("Helvetica", 10))
                        item.setData(QtCore.Qt.UserRole, "bubble-partner")
                table.setItem(row, col, item)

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
        self._update_dev_ride_view()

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
            if not self._log_entry_allowed(entry):
                continue
            timestamp = entry.get("timestamp", "")
            message = entry.get("message", "")
            level = entry.get("level") or entry.get("severity") or ""
            level_txt = f" {str(level).upper()}" if level else ""
            lines.append(f"[{timestamp}{level_txt}] {message}")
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

    def _log_entry_allowed(self, entry: Dict[str, Any]) -> bool:
        if not hasattr(self, "log_filter_info"):
            return True
        level = str(entry.get("level") or entry.get("severity") or "").lower()
        message = str(entry.get("message") or "")
        if not level:
            if message.startswith("[") and "]" in message:
                level = message.split("]", 1)[0].lstrip("[").lower()
        if "error" in level:
            return self.log_filter_error.isChecked()
        if "warn" in level:
            return self.log_filter_warn.isChecked()
        if "info" in level:
            return self.log_filter_info.isChecked()
        return self.log_filter_other.isChecked()

    def _client_log_allowed(self, line: str) -> bool:
        text = line.lower()
        # Category filters (login/rides override severity filters)
        if "login" in text:
            return self.log_filter_login.isChecked()
        if "ride" in text:
            return self.log_filter_rides.isChecked()
        # Severity-ish filters
        if ("error" in text or "fail" in text) and not self.log_filter_error.isChecked():
            return False
        if "warn" in text and not self.log_filter_warn.isChecked():
            return False
        if ("info" in text or ("error" not in text and "warn" not in text)) and not self.log_filter_info.isChecked():
            return False
        return self.log_filter_other.isChecked()

    def _refresh_client_log_view(self) -> None:
        if not hasattr(self, "log_output"):
            return
        filtered = [line for line in self.log_lines if self._client_log_allowed(line)]
        self.log_output.setPlainText("\n".join(filtered))
        self.log_output.verticalScrollBar().setValue(
            self.log_output.verticalScrollBar().maximum()
        )

    def _append_visible_logs(self, lines: List[str]) -> None:
        if not lines:
            return
        for line in lines:
            self.log_lines.append(line)
        self._refresh_client_log_view()

    def _set_loading(self, name: str, is_loading: bool) -> None:
        if is_loading:
            self.loading_flags.add(name)
        else:
            self.loading_flags.discard(name)

    def _update_local_user_location(self, user_id: int, lat: float, lon: float) -> None:
        for user in self.users_payload:
            if int(user.get("id")) == user_id:
                user["location"] = {"latitude": lat, "longitude": lon}
                break

    def _update_playback_indicator(self) -> None:
        running = len(self.ride_playbacks)
        if hasattr(self, "playback_state_label"):
            if running:
                self.playback_state_label.setText(f"Playback: running ({running})")
            else:
                self.playback_state_label.setText("Playback: idle")

    def _update_playback_ui(self) -> None:
        """Refresh both the play controls and playback indicator safely."""
        self._update_play_controls()
        self._update_playback_indicator()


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
