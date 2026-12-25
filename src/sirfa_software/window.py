"""Main window of the program."""

from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path

from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg, NavigationToolbar2QT
from matplotlib.figure import Figure
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor, QIcon, QPixmap
from PySide6.QtWidgets import (QComboBox, QDoubleSpinBox, QFileDialog, QFormLayout, QGroupBox,
                               QHBoxLayout, QHeaderView, QLabel, QLineEdit, QListWidget,
                               QListWidgetItem, QMainWindow, QMessageBox, QPlainTextEdit,
                               QPushButton, QSpinBox, QSplitter, QTableWidget, QTableWidgetItem,
                               QTabWidget, QVBoxLayout, QWidget)

from . import __version__
from .demo import DemoReader
from .export import TagExport
from .plot import COLORS, IMAGE_FORMATS, draw, save_image
from .protocol import (MAX_COMMAND, OUTPUT_LIMITS, OUTPUTS, DamagedProfile, ProfileInfo,
                       check_name, check_sweep, format_time)
from .session import Session
from .trace import QUANTITIES, Trace, TraceFileError, safe_name
from .transport import (ProcessTransport, SerialTransport, Transport, TransportError, list_ports)

POLL_MS = 20
REDRAW_MS = 100
DEMO, SIMULATOR = "demo", "simulator"

RESULTS = {
    "done": "Finished",
    "pass": "PASS",
    "fail": "FAIL",
    "no_data": "No result: too many points without a usable reading",
    "stopped": "Stopped",
    "rf_fault": "The RF chain failed during the measurement",
    "lock_lost": "The synthesizer lost its lock",
    "ambiguous": "No result: two profiles are too similar to this tag",
    "no_profiles": "No profile of the reader has the range and step of Register",
    "not_saved": "Measured, but not saved: the memory is full or failed",
}
FAULTS = {
    "supply": "no power supply for the RF chain",
    "rail": "a supply rail did not start",
    "lock": "the synthesizer did not lock",
}
# A setting of a newer firmware shows with its own name.
SETTINGS = {
    "start_hz": "Register: start (Hz)",
    "stop_hz": "Register: stop (Hz)",
    "step_hz": "Register: step (Hz)",
    "register_samples": "Register: readings per point",
    "register_sweeps": "Register: sweeps averaged",
    "verify_threshold": "Verify: NCC needed for PASS",
    "verify_samples": "Verify: readings per point",
    "verify_sweeps": "Verify: sweeps averaged",
    "identify_margin": "Identify: NCC margin to the second profile",
    "min_usable_pct": "Points needed for a result (%)",
    "tx_agc": "TX level control (AGC)",
    "tx_target_dbm": "TX power at the antenna (dBm)",
    "tx_att_db": "TX attenuation (dB)",
    "rx_agc": "RX level control (AGC)",
    "rx_target_dbm": "Level at the RX detector (dBm)",
    "rx_att_db": "RX attenuation (dB)",
    "rf_idle_minutes": "RF off without use (min, 0 = never)",
    "brightness_pct": "Display brightness (%)",
    "language": "Language of the reader display",
    "privacy": "Privacy: hide the graph on the reader",
}
CHOICES = {
    "tx_agc": ("Off", "On"),
    "rx_agc": ("Off", "On"),
    "privacy": ("Off", "On"),
    "language": ("English", "Portugu\u00eas"),
}
# AGC setting: the one in force with the AGC on, and with it off.
AGC = {
    "tx_agc": ("tx_target_dbm", "tx_att_db"),
    "rx_agc": ("rx_target_dbm", "rx_att_db"),
}
RESULT_STYLE = {
    "pass": "background: #006c10; color: white;",
    "fail": "background: #dc3c3d; color: white;",
}


def _button(text: str, action) -> QPushButton:
    button = QPushButton(text)
    button.clicked.connect(lambda: action())
    return button


def _row(*widgets: QWidget) -> QHBoxLayout:
    row = QHBoxLayout()
    for widget in widgets:
        row.addWidget(widget)
    return row


def _megahertz(value: float, low: float = 62.5) -> QDoubleSpinBox:
    box = QDoubleSpinBox(decimals=2, minimum=low, maximum=32000.0, value=value, suffix=" MHz")
    box.setSingleStep(10.0)
    return box


def _hz(box: QDoubleSpinBox) -> int:
    return round(box.value() * 1e6)


class MainWindow(QMainWindow):
    def __init__(self, simulator: list[str] | None = None) -> None:
        super().__init__()
        self.simulator = simulator or []
        self.session: Session | None = None
        self._live: QListWidgetItem | None = None  # trace of the running measurement
        self._profile_items: dict[int, QListWidgetItem] = {}
        self._export: TagExport | None = None  # running export of all the tags
        self._dirty = True

        self.setWindowTitle(f"SIRFA reader {__version__}")
        self.resize(1200, 760)
        self._build()
        self.refresh_ports()
        self._update_controls()

        self._poll_timer = QTimer(self, interval=POLL_MS)
        self._poll_timer.timeout.connect(self._poll)
        self._poll_timer.start()
        self._redraw_timer = QTimer(self, interval=REDRAW_MS)
        self._redraw_timer.timeout.connect(self._redraw)
        self._redraw_timer.start()

    # Window

    def _build(self) -> None:
        self.port = QComboBox()
        self.port.setMinimumWidth(280)
        self.refresh_button = _button("Refresh", self.refresh_ports)
        self.connect_button = _button("Connect", self.toggle_connection)
        self.rf_button = _button("RF on", self.toggle_rf)
        self.stop_button = _button("STOP", self.stop)
        self.stop_button.setStyleSheet(
            "QPushButton:enabled { background: #dc3c3d; color: white; font-weight: bold; }")
        self.state = QLabel()
        top = _row(QLabel("Reader"), self.port, self.refresh_button, self.connect_button)
        top.addSpacing(20)
        top.addWidget(self.rf_button)
        top.addWidget(self.state, 1)
        top.addWidget(self.stop_button)

        settings = self._build_settings()  # first: the other pages show times that need it
        tabs = QTabWidget()
        tabs.addTab(self._build_tags(), "Tags")
        tabs.addTab(self._build_manual(), "Manual control")
        tabs.addTab(settings, "Reader settings")
        tabs.addTab(self._build_log(), "Log")

        splitter = QSplitter()
        splitter.addWidget(tabs)
        splitter.addWidget(self._build_graph())
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([340, 860])

        page = QWidget()
        layout = QVBoxLayout(page)
        layout.addLayout(top)
        layout.addWidget(splitter, 1)
        self.setCentralWidget(page)

    def _build_tags(self) -> QWidget:
        self.tag_name = QLineEdit(placeholderText="Name of the tag")
        self.tag_name.returnPressed.connect(self.register)
        self.register_button = _button("Register tag", self.register)
        self.identify_button = _button("Identify tag", self.identify)
        self.identify_button.setToolTip("Compares the tag with every profile of the reader")
        self.read_button = _button("Read tag without saving", self.read_tag)
        self.profiles = QListWidget()
        self.profiles.itemSelectionChanged.connect(self._update_controls)
        self.verify_button = _button("Verify against this profile", self.verify)
        self.show_button = _button("Show", self.show_profile)
        self.delete_button = _button("Delete", self.delete_profile)
        self.export_all_button = _button("Export all tags...", self.export_all)

        page = QWidget()
        layout = QVBoxLayout(page)
        layout.addWidget(self.tag_name)
        layout.addWidget(self.register_button)
        layout.addWidget(self.identify_button)
        layout.addWidget(self.read_button)
        layout.addWidget(QLabel("Profiles stored in the reader"))
        layout.addWidget(self.profiles, 1)
        layout.addWidget(self.verify_button)
        layout.addLayout(_row(self.show_button, self.delete_button))
        layout.addWidget(self.export_all_button)
        return page

    def _build_manual(self) -> QWidget:
        self.output = QComboBox()
        self.output.addItems(OUTPUTS)
        self.output.currentTextChanged.connect(self._output_changed)
        self.start = _megahertz(4000)
        self.stop_at = _megahertz(8000)
        self.step = _megahertz(10, 0.01)
        self.dwell = QSpinBox(maximum=1_000_000, value=1000, suffix=" us")
        self.sweep_button = _button("Start sweep", self.sweep)
        self.tone_freq = _megahertz(6000)
        self.tone_button = _button("Output on", self.tone)
        self.output_note = QLabel(wordWrap=True)
        self.sweep_time = QLabel()
        for box in (self.start, self.stop_at, self.step, self.dwell):
            box.valueChanged.connect(self._update_times)

        sweep = QGroupBox("Linear sweep")
        form = QFormLayout(sweep)
        form.addRow("Start", self.start)
        form.addRow("Stop", self.stop_at)
        form.addRow("Step", self.step)
        form.addRow("Time per point", self.dwell)
        form.addRow("Expected time", self.sweep_time)
        form.addRow(self.sweep_button)
        tone = QGroupBox("Single frequency")
        form = QFormLayout(tone)
        form.addRow("Frequency", self.tone_freq)
        form.addRow(self.tone_button)

        page = QWidget()
        layout = QVBoxLayout(page)
        layout.addLayout(_row(QLabel("Output"), self.output))
        layout.addWidget(self.output_note)
        layout.addWidget(sweep)
        layout.addWidget(tone)
        layout.addStretch(1)
        self._output_changed("TX")
        return page

    def _build_settings(self) -> QWidget:
        self.settings = QTableWidget(0, 2)
        self.settings.setHorizontalHeaderLabels(["Setting", "Value"])
        self.settings.verticalHeader().hide()
        self.settings.horizontalHeader().setSectionResizeMode(
            0, QHeaderView.ResizeMode.Stretch)
        self.settings.itemChanged.connect(self._setting_changed)
        self.settings_time = QLabel(wordWrap=True)
        self.load_button = _button("Read from reader", self.load_settings)
        self.apply_button = _button("Apply changes", self.apply_settings)
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.addWidget(self.settings, 1)
        layout.addWidget(self.settings_time)
        layout.addLayout(_row(self.load_button, self.apply_button))
        return page

    def _build_log(self) -> QWidget:
        self.log = QPlainTextEdit(readOnly=True, maximumBlockCount=2000)
        return self.log

    def _build_graph(self) -> QWidget:
        self.quantity = QComboBox()
        for key, (title, _) in QUANTITIES.items():
            self.quantity.addItem(title, key)
        self.quantity.currentIndexChanged.connect(self._mark_dirty)
        self.figure = Figure(layout="constrained")
        self.canvas = FigureCanvasQTAgg(self.figure)
        self.toolbar = NavigationToolbar2QT(self.canvas, self)
        for action in self.toolbar.actions():
            # Images are exported with the button below, always in the same format.
            if action.text() in ("Save", "Subplots", "Customize"):
                self.toolbar.removeAction(action)

        self.result = QLabel(alignment=Qt.AlignmentFlag.AlignCenter)
        self.result.setMinimumHeight(34)
        self.traces = QListWidget()
        self.traces.setMaximumHeight(130)
        self.traces.itemChanged.connect(self._trace_changed)
        self.traces.itemSelectionChanged.connect(self._update_controls)
        self.image_button = _button("Export image...", self.export_image)
        self.csv_button = _button("Export CSV...", self.export_csv)
        self.open_button = _button("Open CSV...", self.open_csv)
        self.remove_button = _button("Remove", self.remove_trace)

        page = QWidget()
        layout = QVBoxLayout(page)
        layout.addLayout(_row(QLabel("Magnitude"), self.quantity, self.toolbar))
        layout.addWidget(self.canvas, 1)
        layout.addWidget(self.result)
        layout.addWidget(QLabel("Traces (double-click to rename)"))
        layout.addWidget(self.traces)
        layout.addLayout(_row(self.image_button, self.csv_button, self.open_button,
                              self.remove_button))
        return page

    def _update_controls(self) -> None:
        self._update_times()
        session = self.session
        ready = session is not None and session.ready
        idle = ready and session.task == "none" and self._export is None
        measure = idle and session.rf == "ready"
        self.port.setEnabled(session is None)
        self.refresh_button.setEnabled(session is None)
        self.connect_button.setText("Connect" if session is None else "Disconnect")
        self.rf_button.setEnabled(ready)
        self.stop_button.setEnabled(ready)
        for button in (self.register_button, self.read_button, self.sweep_button,
                       self.tone_button):
            button.setEnabled(measure)
        chosen = bool(self.profiles.selectedItems())
        readable = chosen and isinstance(self._chosen_profile(), ProfileInfo)
        self.identify_button.setEnabled(measure and bool(session.profiles))
        self.verify_button.setEnabled(measure and readable)
        self.show_button.setEnabled(idle and readable)
        self.delete_button.setEnabled(idle and chosen)
        self.export_all_button.setEnabled(idle and bool(session.profiles))
        self.load_button.setEnabled(idle)
        self.apply_button.setEnabled(idle and self.settings.rowCount() > 0)
        self.image_button.setEnabled(bool(self.visible_traces()))
        self.csv_button.setEnabled(self.traces.currentItem() is not None)
        self.remove_button.setEnabled(self.traces.currentItem() is not None)

        if session is None:
            self.rf_button.setText("RF on")
            self.state.setText("Not connected")
            return
        if not ready:
            self.state.setText("Connecting...")
            return
        self.rf_button.setText({"off": "RF on", "fault": "Clear fault"}.get(session.rf, "RF off"))
        text = f"RF {session.rf}"
        if session.rf == "fault":
            text += f": {FAULTS.get(session.fault, session.fault)}"
            if session.rail != "none":
                text += f" ({session.rail})"
        if session.simulated:
            text += "  |  simulated reader"
        self.state.setText(text)

    def _setting(self, key: str, default: int = 1) -> int:
        """Value in the table, also before it is applied. ValueError if it is not a
        whole number."""
        for row in range(self.settings.rowCount()):
            name, cell = self.settings.item(row, 0), self.settings.item(row, 1)
            if name is not None and cell is not None \
                    and name.data(Qt.ItemDataRole.UserRole) == key:
                return int(cell.text())
        return default

    def _update_times(self) -> None:
        """Expected times, from the times that the reader gives and the settings."""
        self.sweep_time.setText("-")
        self.settings_time.clear()
        timing = self.session.timing if self.session is not None else None
        if timing is None or self.settings.rowCount() == 0:
            return
        try:
            samples = self._setting("register_samples")
            output = self.output.currentText()
            sweep = (_hz(self.start), _hz(self.stop_at), _hz(self.step))
            if not check_sweep(output, *sweep):
                points = (sweep[1] - sweep[0]) // sweep[2] + 1
                on_tx = output == "TX"
                self.sweep_time.setText(format_time(timing.seconds(
                    points, samples=samples if on_tx else 0,
                    dwell_us=0 if on_tx else self.dwell.value())))

            tag = [self._setting(key, 0) for key in ("start_hz", "stop_hz", "step_hz")]
            if check_sweep("TX", *tag):
                return
            points = (tag[1] - tag[0]) // tag[2] + 1
            register = timing.seconds(points, self._setting("register_sweeps"), samples)
            verify = timing.seconds(points, self._setting("verify_sweeps"),
                                    self._setting("verify_samples"))
            self.settings_time.setText(
                f"Expected time with these values ({points} points):\n"
                f"Register: {format_time(register)}\n"
                f"Verify, for a tag registered with this range: {format_time(verify)}")
        except ValueError:
            pass  # a value is still being written

    def show_error(self, text: str) -> None:
        QMessageBox.warning(self, "SIRFA reader", text)

    def _show_result(self, text: str = "", style: str = "") -> None:
        self.result.setText(text)
        self.result.setStyleSheet(f"font-size: 16px; font-weight: bold; {style}")

    # Connection

    def refresh_ports(self) -> None:
        self.port.clear()
        for name, description in list_ports():
            self.port.addItem(f"{name}  {description}", name)
        if self.simulator:
            self.port.addItem("Simulator program", SIMULATOR)
        self.port.addItem("Demo reader (no board)", DEMO)

    def _open(self) -> Transport:
        choice = self.port.currentData()
        if choice == DEMO:
            return DemoReader()
        if choice == SIMULATOR:
            return ProcessTransport(self.simulator)
        return SerialTransport(choice)

    def toggle_connection(self) -> None:
        if self.session is not None:
            self.disconnect_reader()
            return
        self._show_result()
        transport = None
        try:
            transport = self._open()
            self.session = Session(transport, self._changed, self._log_line)
        except TransportError as error:
            if transport is not None:
                transport.close()
            self.show_error(f"Could not connect: {error}")
        self._update_controls()

    def disconnect_reader(self, stop: bool = True) -> None:
        """Does not leave the reader transmitting without the program."""
        session, self.session = self.session, None
        if session is None:
            return
        session.client.close(stop=stop and session.ready)
        self._live = None
        self._cancel_export()
        self._profile_items.clear()
        self.profiles.clear()
        self.settings.setRowCount(0)
        self._update_controls()

    def closeEvent(self, event) -> None:  # noqa: N802 (name given by Qt)
        self.disconnect_reader()
        super().closeEvent(event)

    def _guard(self, action) -> None:
        """Runs something that talks to the reader."""
        try:
            action()
        except TransportError as error:
            self.disconnect_reader(stop=False)
            self.show_error(str(error))

    def _poll(self) -> None:
        if self.session is not None:
            self._guard(self.session.client.poll)

    def _log_line(self, direction: str, line: str) -> None:
        if not line.startswith(("*POINT", "*DATA")):
            self.log.appendPlainText(f"{direction} {line}")

    def _changed(self, what: str) -> None:
        session = self.session
        if session is None:
            return
        if what == "error":
            text = session.error
            if not session.ready:
                self.disconnect_reader(stop=False)
            # Later, so that the message does not stop the conversation.
            QTimer.singleShot(0, lambda: self.show_error(text))
        elif what == "hello":
            self.load_settings()
        elif what == "profiles":
            self._fill_profiles()
        elif what == "start":
            self._show_measuring()
            self._live = self.add_trace(session.trace)
        elif what == "sweep":
            self._show_measuring()
        elif what in ("point", "stored"):
            self._mark_dirty()
        elif what == "done":
            self._measurement_done()
        self._update_controls()

    def _show_measuring(self) -> None:
        session = self.session
        count = f" sweep {session.sweep} of {session.sweeps}" if session.sweeps > 1 else ""
        self._show_result(f"Measuring{count}...")

    def _measurement_done(self) -> None:
        done, trace = self.session.done, self.session.trace
        text = RESULTS.get(done.result, done.result)
        unit = "points"
        if done.task == "identify":
            unit = "profiles compared"
            match = self.session.matched_profile()
            if match is not None or "slot" in done.fields:
                name = match.name if match is not None else f"slot {done.fields['slot']}"
                text += f": {name}" if done.result == "pass" else f": the closest is {name}"
            if match is not None:
                self._fetch_and_show(match)
        details = []
        if "ncc" in done.fields:
            details.append(f"NCC {done.fields['ncc']}")
        if done.fields.get("second_slot", "-1") != "-1":
            details.append(f"second {done.fields.get('second_ncc', '?')}")
        if "compared" in done.fields:
            details.append(f"{done.fields['compared']} {unit}")
        if details:
            text += f"  ({', '.join(details)})"
        if done.fields.get("skipped", "0") != "0":
            text += f"  |  {done.fields['skipped']} not compared (other range, or damaged)"
        # After Register the points come from the memory of the reader.
        if trace is not None and trace.missing and done.result != "stopped" \
                and done.task != "register":
            text += f"  |  {trace.missing} points did not reach the PC"
        self._show_result(text, RESULT_STYLE.get(done.result, ""))
        self._live = None
        self._mark_dirty()

    # Commands

    def toggle_rf(self) -> None:
        command = {"off": "RF ON", "fault": "RF CONFIRM"}.get(self.session.rf, "RF OFF")
        self._guard(lambda: self.session.command(command))

    def stop(self) -> None:
        self._cancel_export()
        self._guard(lambda: self.session.stop())
        self._update_controls()

    def register(self) -> None:
        if not self.register_button.isEnabled():
            return
        name = self.tag_name.text().strip()
        if error := check_name(name):
            self.show_error(error)
            return
        self._guard(lambda: self.session.measure(f"REGISTER {name}", name))

    def _run_sweep(self, output: str, start: int, stop: int, step: int, name: str) -> None:
        if error := check_sweep(output, start, stop, step):
            self.show_error(error)
            return
        command = f"SWEEP {output} {start} {stop} {step} {self.dwell.value()}"
        self._guard(lambda: self.session.measure(command, name))

    def read_tag(self) -> None:
        """Sweep of the TX antenna with the range of the Manual control page."""
        if self.output.currentText() != "TX":
            self.output.setCurrentText("TX")
        self._run_sweep("TX", _hz(self.start), _hz(self.stop_at), _hz(self.step),
                        self.tag_name.text().strip())

    def sweep(self) -> None:
        self._run_sweep(self.output.currentText(), _hz(self.start), _hz(self.stop_at),
                        _hz(self.step), "")

    def tone(self) -> None:
        command = f"TONE {self.output.currentText()} {_hz(self.tone_freq)}"
        self._guard(lambda: self.session.measure(command, ""))

    def _output_changed(self, output: str) -> None:
        low, high, _ = OUTPUT_LIMITS[output]
        for box in (self.start, self.stop_at, self.tone_freq):
            box.setRange(low / 1e6, high / 1e6)
        self.start.setValue(low / 1e6)
        self.stop_at.setValue(high / 1e6)
        self.step.setValue(max(10.0, (high - low) / 1e6 / 400))
        self.dwell.setEnabled(output != "TX")
        self.output_note.setText(
            "TX antenna: the reader measures the levels at each point." if output == "TX" else
            "This output has no detector: the signal comes out, but there is no graph.")
        self._update_times()

    def _fill_profiles(self) -> None:
        self.profiles.clear()
        for info in self.session.profiles:
            other = "" if info.origin == "this" else "  (made by another reader)"
            item = QListWidgetItem(f"{info.slot}: {info.name}{other}")
            item.setData(Qt.ItemDataRole.UserRole, info)
            self.profiles.addItem(item)
        for damaged in self.session.damaged:
            item = QListWidgetItem(f"{damaged.slot}: damaged, can only be deleted")
            item.setData(Qt.ItemDataRole.UserRole, damaged)
            self.profiles.addItem(item)

    def _chosen_profile(self) -> ProfileInfo | DamagedProfile:
        return self.profiles.selectedItems()[0].data(Qt.ItemDataRole.UserRole)

    def show_profile(self) -> None:
        self._fetch_and_show(self._chosen_profile())

    def _fetch_and_show(self, info: ProfileInfo) -> None:
        self._guard(lambda: self.session.fetch_profile(
            info, lambda trace: self._profile_received(info.slot, trace)))

    def _profile_received(self, slot: int, trace: Trace) -> None:
        trace.name = f"{trace.name} (profile)"
        item = self._profile_items.get(slot)
        if item is not None:
            self._take_trace(item)
        self._profile_items[slot] = self.add_trace(trace)

    def identify(self) -> None:
        self._guard(lambda: self.session.measure("IDENTIFY", ""))

    def verify(self) -> None:
        """Shows the profile below the new measurement."""
        info = self._chosen_profile()
        self.show_profile()
        if self.session is not None:
            self._guard(lambda: self.session.measure(f"VERIFY {info.slot}",
                                                     f"{info.name} (verify)"))

    def delete_profile(self) -> None:
        info = self._chosen_profile()
        name = f"\"{info.name}\"" if isinstance(info, ProfileInfo) else f"in slot {info.slot}"
        answer = QMessageBox.question(
            self, "Delete profile", f"Delete the profile {name} from the reader?")
        if answer == QMessageBox.StandardButton.Yes and self.session is not None:
            self._guard(lambda: self.session.command(
                f"DELETE {info.slot}", lambda _: self.session.refresh_profiles()))

    def export_all(self) -> None:
        """Every profile of the reader, in a new folder."""
        parent = QFileDialog.getExistingDirectory(self, "Folder for the exported tags")
        if not parent or self.session is None:
            return
        folder = Path(parent) / f"SIRFA tags {datetime.now():%Y-%m-%d %H%M%S}"
        try:
            folder.mkdir()
        except OSError as error:
            self.show_error(f"Could not create the folder: {error}")
            return
        self._export = TagExport(self.session, folder, self._export_progress)
        self._guard(self._export.start)
        self._update_controls()

    def _export_progress(self) -> None:
        export = self._export
        if not export.finished:
            self._show_result(f"Exporting tag {export.done + 1} of {export.total}...")
            return
        self._export = None
        self._show_result(f"{export.saved} of {export.total} tags exported to {export.folder}")
        self._update_controls()
        if export.errors:
            text = "These tags were not exported:\n" + "\n".join(export.errors)
            QTimer.singleShot(0, lambda: self.show_error(text))

    def _cancel_export(self) -> None:
        if self._export is not None:
            self._export.cancelled = True
            self._show_result(f"Export stopped: {self._export.saved} of {self._export.total} "
                              f"tags are in {self._export.folder}")
            self._export = None

    def load_settings(self) -> None:
        self._guard(lambda: self.session.command("GET", lambda a: self._fill_settings(a.fields)))

    def _fill_settings(self, fields: dict[str, str]) -> None:
        # In the order of SETTINGS, so that each AGC is next to its values.
        order = [key for key in SETTINGS if key in fields]
        order += [key for key in fields if key not in SETTINGS]
        self.settings.setRowCount(0)  # also removes the lists of choices
        self.settings.setRowCount(len(order))
        for row, key in enumerate(order):
            value = fields[key]
            name = QTableWidgetItem(SETTINGS.get(key, key))
            name.setToolTip(key)
            name.setData(Qt.ItemDataRole.UserRole, key)
            name.setFlags(Qt.ItemFlag.ItemIsEnabled)
            cell = QTableWidgetItem(value)
            cell.setData(Qt.ItemDataRole.UserRole, value)
            self.settings.setItem(row, 0, name)
            self.settings.setItem(row, 1, cell)
            if key in CHOICES and value in ("0", "1"):
                box = QComboBox()
                box.addItems(CHOICES[key])
                box.setCurrentIndex(int(value))
                box.currentIndexChanged.connect(
                    lambda index, cell=cell: cell.setText(str(index)))
                self.settings.setCellWidget(row, 1, box)
        self._setting_changed()

    def _setting_changed(self) -> None:
        """Shows only the levels in force, and the times of the new values."""
        rows = {}
        for row in range(self.settings.rowCount()):
            name, cell = self.settings.item(row, 0), self.settings.item(row, 1)
            if name is None or cell is None:
                return  # the table is being filled
            rows[name.data(Qt.ItemDataRole.UserRole)] = row
        for agc, (with_agc, without) in AGC.items():
            if agc in rows:
                on = self.settings.item(rows[agc], 1).text() != "0"
                for key, shown in ((with_agc, on), (without, not on)):
                    if key in rows:
                        self.settings.setRowHidden(rows[key], not shown)
        self._update_times()

    def apply_settings(self) -> None:
        changed = []
        for row in range(self.settings.rowCount()):
            name, cell = self.settings.item(row, 0), self.settings.item(row, 1)
            key = name.data(Qt.ItemDataRole.UserRole)
            value = cell.text().strip()
            if value == cell.data(Qt.ItemDataRole.UserRole):
                continue
            if not re.fullmatch(r"[!-~]+", value):
                self.show_error(f"{value!r} is not a valid value for \"{name.text()}\".")
                return
            changed.append((key, value))
        # The limits of the range depend on each other, so they go in one command.
        together = [f"{key} {value}" for key, value in changed if key.endswith("_hz")]
        commands = ["SET " + " ".join(together)] if together else []
        commands += [f"SET {key} {value}" for key, value in changed if not key.endswith("_hz")]
        if any(len(command) > MAX_COMMAND for command in commands):
            self.show_error("A value is too long.")
            return
        for command in commands:
            if self.session is not None:
                self._guard(lambda command=command: self.session.command(command))
        if self.session is not None:
            self.load_settings()

    # Traces

    def add_trace(self, trace: Trace) -> QListWidgetItem:
        item = QListWidgetItem(trace.name)
        item.setData(Qt.ItemDataRole.UserRole, trace)
        item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsEditable)
        item.setCheckState(Qt.CheckState.Unchecked)
        self.traces.addItem(item)
        item.setCheckState(Qt.CheckState.Checked)  # _trace_changed() gives it a colour
        self.traces.setCurrentItem(item)
        return item

    def _items(self) -> list[QListWidgetItem]:
        return [self.traces.item(row) for row in range(self.traces.count())]

    def visible_traces(self) -> list[tuple[Trace, str]]:
        return [(item.data(Qt.ItemDataRole.UserRole), item.data(Qt.ItemDataRole.UserRole + 1))
                for item in self._items() if item.checkState() == Qt.CheckState.Checked]

    def _trace_changed(self, item: QListWidgetItem) -> None:
        """The user, or add_trace(), changed the name or the check box."""
        color_role = Qt.ItemDataRole.UserRole + 1
        checked = item.checkState() == Qt.CheckState.Checked
        if checked and not item.data(color_role):
            others = [other for other in self._items() if other.data(color_role)]
            if len(others) == len(COLORS):  # hide the oldest one
                oldest = next(other for other in others if other is not self._live)
                oldest.setCheckState(Qt.CheckState.Unchecked)
                others.remove(oldest)
            used = {other.data(color_role) for other in others}
            color = next(color for color in COLORS if color not in used)
        elif checked:
            color = item.data(color_role)
        else:
            color = None
        name = item.text().strip()
        self.traces.blockSignals(True)
        if name:
            item.data(Qt.ItemDataRole.UserRole).name = name
        else:
            item.setText(item.data(Qt.ItemDataRole.UserRole).name)
        item.setData(color_role, color)
        square = QPixmap(14, 14)
        square.fill(QColor(color) if color else Qt.GlobalColor.transparent)
        item.setIcon(QIcon(square))
        self.traces.blockSignals(False)
        self._mark_dirty()
        self._update_controls()

    def _take_trace(self, item: QListWidgetItem) -> None:
        self.traces.takeItem(self.traces.row(item))
        for slot in [slot for slot, kept in self._profile_items.items() if kept is item]:
            del self._profile_items[slot]
        self._mark_dirty()
        self._update_controls()

    def remove_trace(self) -> None:
        item = self.traces.currentItem()
        if item is not self._live:
            self._take_trace(item)

    def _mark_dirty(self) -> None:
        self._dirty = True

    def _redraw(self) -> None:
        if not self._dirty:
            return
        self._dirty = False
        axes = draw(self.figure, self.visible_traces(), self.quantity.currentData())
        axes.format_coord = lambda x, y: f"{x:.4f} GHz, {y:.2f}"
        self.toolbar.update()  # the zoom history belongs to the old axes
        self.canvas.draw_idle()

    # Files

    def _ask_path(self, title: str, name: str, filters: str) -> str:
        path, chosen = QFileDialog.getSaveFileName(self, title, safe_name(name), filters)
        if path and not Path(path).suffix:
            path += re.search(r"\*(\.\w+)", chosen).group(1)
        return path

    def export_image(self) -> None:
        path = self._ask_path("Export image", self.visible_traces()[0][0].name + ".png",
                              "PNG image (*.png);;SVG drawing (*.svg);;PDF document (*.pdf)")
        if not path:
            return
        if Path(path).suffix.lower() not in IMAGE_FORMATS:
            self.show_error("Choose a PNG, SVG or PDF file.")
            return
        self._save(lambda: save_image(path, self.visible_traces(), self.quantity.currentData()))

    def export_csv(self) -> None:
        trace = self.traces.currentItem().data(Qt.ItemDataRole.UserRole)
        path = self._ask_path("Export CSV", trace.name + ".csv", "CSV file (*.csv)")
        if path:
            self._save(lambda: trace.save_csv(path))

    def _save(self, action) -> None:
        try:
            action()
        except OSError as error:
            self.show_error(f"Could not save the file: {error}")

    def open_csv(self) -> None:
        paths, _ = QFileDialog.getOpenFileNames(self, "Open CSV", "", "CSV file (*.csv)")
        for path in paths:
            try:
                self.add_trace(Trace.load_csv(path))
            except (OSError, UnicodeDecodeError, TraceFileError) as error:
                self.show_error(f"Could not open {Path(path).name}: {error}")
