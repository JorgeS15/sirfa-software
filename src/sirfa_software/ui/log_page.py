"""Page "Log": the lines exchanged with the reader, and commands written by hand.
It is the tool for the first tests of a board."""

from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (QCheckBox, QFileDialog, QLineEdit, QPlainTextEdit, QVBoxLayout,
                               QWidget)

from ..reader.protocol import MAX_COMMAND
from .widgets import button, row

MAX_LINES = 20_000


class LogPage(QWidget):
    problem = Signal(str)
    command_requested = Signal(str)

    def __init__(self) -> None:
        super().__init__()
        self.text = QPlainTextEdit(readOnly=True, maximumBlockCount=MAX_LINES)
        self.points = QCheckBox("Show the points")
        self.points.setToolTip("Lines *POINT and *DATA, which are many")
        self.save_button = button("Save log...", self._save)
        self.command = QLineEdit(placeholderText="Command, for example STATUS")
        self.command.returnPressed.connect(self._send)
        self.send_button = button("Send", self._send)

        layout = QVBoxLayout(self)
        layout.addWidget(self.text, 1)
        layout.addLayout(row(self.points, self.save_button))
        layout.addLayout(row(self.command, self.send_button))
        self.allow(False)

    def allow(self, connected: bool) -> None:
        self.command.setEnabled(connected)
        self.send_button.setEnabled(connected)

    def add(self, direction: str, line: str) -> None:
        """`direction` is ">" to the reader, "<" from the reader, or "-" for a note."""
        if self.points.isChecked() or not line.startswith(("*POINT", "*DATA")):
            time = datetime.now().strftime("%H:%M:%S.%f")[:-3]
            self.text.appendPlainText(f"{time} {direction} {line}")

    def _send(self) -> None:
        command = self.command.text().strip()
        if not command:
            return
        if len(command) > MAX_COMMAND or any(not " " <= char <= "~" for char in command):
            self.problem.emit(f"A command has up to {MAX_COMMAND} characters, without accents.")
            return
        self.command.clear()
        self.command_requested.emit(command)

    def _save(self) -> None:
        name = f"SIRFA log {datetime.now():%Y-%m-%d %H%M%S}.txt"
        path, _ = QFileDialog.getSaveFileName(self, "Save log", name, "Text file (*.txt)")
        if not path:
            return
        try:
            with open(path, "w", encoding="utf-8") as file:
                file.write(self.text.toPlainText() + "\n")
        except OSError as error:
            self.problem.emit(f"Could not save the file: {error}")
