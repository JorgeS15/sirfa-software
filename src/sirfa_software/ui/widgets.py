"""Small helpers shared by the pages."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtWidgets import QDoubleSpinBox, QHBoxLayout, QPushButton, QWidget


def button(text: str, action: Callable[[], object]) -> QPushButton:
    widget = QPushButton(text)
    widget.clicked.connect(lambda: action())  # without the "checked" argument of Qt
    return widget


def row(*widgets: QWidget) -> QHBoxLayout:
    layout = QHBoxLayout()
    for widget in widgets:
        layout.addWidget(widget)
    return layout


def megahertz(value: float, low: float = 62.5) -> QDoubleSpinBox:
    box = QDoubleSpinBox(decimals=2, minimum=low, maximum=32000.0, value=value, suffix=" MHz")
    box.setSingleStep(10.0)
    return box


def hertz(box: QDoubleSpinBox) -> int:
    return round(box.value() * 1e6)
