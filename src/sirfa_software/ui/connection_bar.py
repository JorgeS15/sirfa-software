"""The bar at the top: serial port, RF chain and STOP."""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QComboBox, QHBoxLayout, QLabel, QWidget

from ..reader.demo import DemoReader
from ..reader.session import Session
from ..reader.transport import ProcessTransport, SerialTransport, Transport, list_ports
from .texts import rf_state
from .widgets import button

DEMO, SIMULATOR = "demo", "simulator"


class PortBox(QComboBox):
    """Looks for the serial ports each time it opens."""

    def __init__(self, simulator: list[str]) -> None:
        super().__init__()
        self._simulator = simulator
        self.setMinimumWidth(300)
        self.refresh()

    def showPopup(self) -> None:  # noqa: N802 (name given by Qt)
        self.refresh()
        super().showPopup()

    def refresh(self) -> None:
        """Keeps the choice. Without one, chooses the port of a reader."""
        chosen = self.currentData()
        self.clear()
        found = None
        for port in list_ports():
            mark = "SIRFA reader, " if port.is_reader else ""
            self.addItem(f"{port.name}  {mark}{port.description}", port.name)
            if port.is_reader and found is None:
                found = port.name
        if self._simulator:
            self.addItem("Simulator program", SIMULATOR)
        self.addItem("Demo reader (no board)", DEMO)
        for wanted in (chosen if chosen != DEMO else None, found, chosen):
            index = self.findData(wanted) if wanted else -1
            if index >= 0:
                self.setCurrentIndex(index)
                return

    def open(self) -> Transport:
        """Raises TransportError."""
        choice = self.currentData()
        if choice == DEMO:
            return DemoReader()
        if choice == SIMULATOR:
            return ProcessTransport(self._simulator)
        return SerialTransport(choice)


class ConnectionBar(QWidget):
    connect_pressed = Signal()
    rf_pressed = Signal()
    stop_pressed = Signal()

    def __init__(self, simulator: list[str]) -> None:
        super().__init__()
        self.port = PortBox(simulator)
        self.connect_button = button("Connect", self.connect_pressed.emit)
        self.rf_button = button("RF on", self.rf_pressed.emit)
        self.state = QLabel()
        self.stop_button = button("STOP", self.stop_pressed.emit)
        self.stop_button.setStyleSheet(
            "QPushButton:enabled { background: #dc3c3d; color: white; font-weight: bold; }")

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(QLabel("Reader"))
        layout.addWidget(self.port)
        layout.addWidget(self.connect_button)
        layout.addSpacing(20)
        layout.addWidget(self.rf_button)
        layout.addWidget(self.state, 1)
        layout.addWidget(self.stop_button)

    def show_session(self, session: Session | None) -> None:
        ready = session is not None and session.ready
        self.port.setEnabled(session is None)
        self.connect_button.setText("Connect" if session is None else "Disconnect")
        self.rf_button.setEnabled(ready)
        self.stop_button.setEnabled(ready)
        self.rf_button.setText("RF on")
        if session is None:
            self.state.setText("Not connected")
        elif not ready:
            self.state.setText("Connecting...")
        else:
            words = {"off": "RF on", "fault": "Clear fault"}
            self.rf_button.setText(words.get(session.rf, "RF off"))
            text = rf_state(session.rf, session.fault, session.rail)
            text += f"  |  firmware {session.firmware}"
            if session.simulated:
                text += "  |  simulated reader"
            self.state.setText(text)
