"""Page "Reader settings": every setting that the reader has."""

from __future__ import annotations

import re

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QComboBox, QHeaderView, QLabel, QTableWidget, QTableWidgetItem,
                               QVBoxLayout, QWidget)

from ..reader.protocol import MAX_COMMAND, Timing, check_sweep, format_time
from .widgets import button, row

# A setting of a newer firmware shows with its own name.
NAMES = {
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
# Settings with the values 0 and 1.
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
ROLE = Qt.ItemDataRole.UserRole  # key of a name, and value in the reader of a cell


class SettingsPage(QWidget):
    problem = Signal(str)
    changed = Signal()  # a value changed: the expected times are out of date
    load_requested = Signal()
    apply_requested = Signal(list)  # commands

    def __init__(self) -> None:
        super().__init__()
        self.table = QTableWidget(0, 2)
        self.table.setHorizontalHeaderLabels(["Setting", "Value"])
        self.table.verticalHeader().hide()
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.table.itemChanged.connect(self._edited)
        self.time = QLabel(wordWrap=True)
        self.load_button = button("Read from reader", self.load_requested.emit)
        self.apply_button = button("Apply changes", self._apply)

        layout = QVBoxLayout(self)
        layout.addWidget(self.table, 1)
        layout.addWidget(self.time)
        layout.addLayout(row(self.load_button, self.apply_button))
        self.allow(False)

    def fill(self, values: dict[str, str]) -> None:
        # In the order of NAMES, so that each AGC is next to its levels.
        keys = [key for key in NAMES if key in values]
        keys += [key for key in values if key not in NAMES]
        self.table.blockSignals(True)
        self.table.setRowCount(0)  # also removes the lists of choices
        self.table.setRowCount(len(keys))
        for index, key in enumerate(keys):
            self._fill_row(index, key, values[key])
        self.table.blockSignals(False)
        self._edited()

    def _fill_row(self, index: int, key: str, value: str) -> None:
        name = QTableWidgetItem(NAMES.get(key, key))
        name.setToolTip(key)
        name.setData(ROLE, key)
        name.setFlags(Qt.ItemFlag.ItemIsEnabled)
        cell = QTableWidgetItem(value)
        cell.setData(ROLE, value)
        self.table.setItem(index, 0, name)
        self.table.setItem(index, 1, cell)
        if key in CHOICES and value in ("0", "1"):
            box = QComboBox()
            box.addItems(CHOICES[key])
            box.setCurrentIndex(int(value))
            box.currentIndexChanged.connect(lambda choice: cell.setText(str(choice)))
            self.table.setCellWidget(index, 1, box)

    def clear(self) -> None:
        self.fill({})

    def rows(self) -> dict[str, int]:
        return {self.table.item(index, 0).data(ROLE): index
                for index in range(self.table.rowCount())}

    def allow(self, idle: bool) -> None:
        self.load_button.setEnabled(idle)
        self.apply_button.setEnabled(idle and self.table.rowCount() > 0)

    def whole(self, key: str, default: int = 1) -> int | None:
        """Whole number in the table, also before it is applied. None while it is
        not a number, and `default` if the reader does not have the setting."""
        index = self.rows().get(key)
        if index is None:
            return default
        text = self.table.item(index, 1).text().strip()
        return int(text) if re.fullmatch(r"\d+", text, re.ASCII) else None

    def _edited(self) -> None:
        """Shows only the levels in force."""
        rows = self.rows()
        for agc, (with_agc, without) in AGC.items():
            if agc in rows:
                on = self.table.item(rows[agc], 1).text() != "0"
                for key, shown in ((with_agc, on), (without, not on)):
                    if key in rows:
                        self.table.setRowHidden(rows[key], not shown)
        self.changed.emit()

    def show_time(self, timing: Timing | None) -> None:
        self.time.clear()
        keys = ("start_hz", "stop_hz", "step_hz", "register_sweeps", "register_samples",
                "verify_sweeps", "verify_samples")
        values = [self.whole(key) for key in keys]
        if timing is None or None in values or check_sweep("TX", *values[:3]):
            return
        start, stop, step, register_sweeps, register_samples, verify_sweeps, verify_samples = values
        points = (stop - start) // step + 1
        register = timing.seconds(points, register_sweeps, register_samples)
        verify = timing.seconds(points, verify_sweeps, verify_samples)
        self.time.setText(
            f"Expected time with these values ({points} points):\n"
            f"Register: {format_time(register)}\n"
            f"Verify, for a tag registered with this range: {format_time(verify)}")

    def _apply(self) -> None:
        together, commands = [], []
        for key, index in self.rows().items():
            cell = self.table.item(index, 1)
            value = cell.text().strip()
            if value == cell.data(ROLE):
                continue
            if not re.fullmatch(r"[!-~]+", value):
                self.problem.emit(f"{value!r} is not a valid value for "
                                  f"\"{self.table.item(index, 0).text()}\".")
                return
            if key.endswith("_hz"):
                together.append(f"{key} {value}")
            else:
                commands.append(f"SET {key} {value}")
        if together:
            # The limits of the range depend on each other, so they go in one command.
            commands.insert(0, "SET " + " ".join(together))
        if any(len(command) > MAX_COMMAND for command in commands):
            self.problem.emit("A value is too long.")
            return
        self.apply_requested.emit(commands)
