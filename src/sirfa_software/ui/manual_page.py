"""Page "Manual control": linear sweep and single frequency."""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (QComboBox, QFormLayout, QGroupBox, QLabel, QSpinBox, QVBoxLayout,
                               QWidget)

from ..reader.protocol import OUTPUT_LIMITS, OUTPUTS, Timing, check_sweep, format_time
from .widgets import button, hertz, megahertz, row


class ManualPage(QWidget):
    problem = Signal(str)
    changed = Signal()  # a value changed: the expected time is out of date
    sweep_requested = Signal(str)  # command
    tone_requested = Signal(str)   # command

    def __init__(self) -> None:
        super().__init__()
        self.output = QComboBox()
        self.output.addItems(OUTPUTS)
        self.note = QLabel(wordWrap=True)
        self.start = megahertz(4000)
        self.stop = megahertz(8000)
        self.step = megahertz(10, 0.01)
        self.dwell = QSpinBox(maximum=1_000_000, value=1000, suffix=" us")
        self.time = QLabel("-")
        self.sweep_button = button("Start sweep", self._sweep)
        self.frequency = megahertz(6000)
        self.tone_button = button("Output on", self._tone)

        sweep = QGroupBox("Linear sweep")
        form = QFormLayout(sweep)
        form.addRow("Start", self.start)
        form.addRow("Stop", self.stop)
        form.addRow("Step", self.step)
        form.addRow("Time per point", self.dwell)
        form.addRow("Expected time", self.time)
        form.addRow(self.sweep_button)
        tone = QGroupBox("Single frequency")
        form = QFormLayout(tone)
        form.addRow("Frequency", self.frequency)
        form.addRow(self.tone_button)

        layout = QVBoxLayout(self)
        layout.addLayout(row(QLabel("Output"), self.output))
        layout.addWidget(self.note)
        layout.addWidget(sweep)
        layout.addWidget(tone)
        layout.addStretch(1)

        self._output_changed("TX")
        self.output.currentTextChanged.connect(self._output_changed)
        for box in (self.start, self.stop, self.step, self.dwell):
            box.valueChanged.connect(lambda _: self.changed.emit())
        self.allow(False)

    def _output_changed(self, output: str) -> None:
        low, high, _ = OUTPUT_LIMITS[output]
        for box in (self.start, self.stop, self.frequency):
            box.setRange(low / 1e6, high / 1e6)
        self.start.setValue(low / 1e6)
        self.stop.setValue(high / 1e6)
        self.step.setValue(max(10.0, (high - low) / 1e6 / 400))
        self.dwell.setEnabled(output != "TX")
        self.note.setText(
            "TX antenna: the reader measures the levels at each point." if output == "TX" else
            "This output has no detector: the signal comes out, but there is no graph.")
        self.changed.emit()

    def allow(self, measure: bool) -> None:
        self.sweep_button.setEnabled(measure)
        self.tone_button.setEnabled(measure)

    def show_time(self, timing: Timing | None, samples: int | None) -> None:
        """`samples` is the number of readings per point, or None if not known."""
        output, *limits = self._limits()
        if timing is None or samples is None or check_sweep(output, *limits):
            self.time.setText("-")
            return
        start, stop, step = limits
        points = (stop - start) // step + 1
        if output == "TX":
            seconds = timing.seconds(points, samples=samples)
        else:
            seconds = timing.seconds(points, dwell_us=self.dwell.value())
        self.time.setText(format_time(seconds))

    def _limits(self) -> tuple[str, int, int, int]:
        return (self.output.currentText(), hertz(self.start), hertz(self.stop), hertz(self.step))

    def sweep_command(self) -> str:
        """Command of the sweep in the page, or an empty string if it is not valid."""
        limits = self._limits()
        if error := check_sweep(*limits):
            self.problem.emit(error)
            return ""
        return "SWEEP {} {} {} {} {}".format(*limits, self.dwell.value())

    def _sweep(self) -> None:
        if command := self.sweep_command():
            self.sweep_requested.emit(command)

    def _tone(self) -> None:
        self.tone_requested.emit(f"TONE {self.output.currentText()} {hertz(self.frequency)}")
