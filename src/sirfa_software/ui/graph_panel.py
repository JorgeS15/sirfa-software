"""The graph, the result of the last measurement and the list of traces."""

from __future__ import annotations

import re
from collections.abc import Callable
from pathlib import Path

from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg, NavigationToolbar2QT
from matplotlib.figure import Figure
from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QColor, QIcon, QPixmap
from PySide6.QtWidgets import (QComboBox, QFileDialog, QLabel, QListWidget, QListWidgetItem,
                               QVBoxLayout, QWidget)

from ..data.plot import COLORS, IMAGE_FORMATS, draw, save_image
from ..data.trace import QUANTITIES, Trace, TraceFileError, safe_name
from .widgets import button, row

REDRAW_MS = 100
TRACE = Qt.ItemDataRole.UserRole
COLOR = Qt.ItemDataRole.UserRole + 1


class GraphPanel(QWidget):
    problem = Signal(str)

    def __init__(self) -> None:
        super().__init__()
        self.live: QListWidgetItem | None = None  # trace of the running measurement
        self.dirty = True  # the graph is out of date

        self.quantity = QComboBox()
        for key, (title, _) in QUANTITIES.items():
            self.quantity.addItem(title, key)
        self.quantity.currentIndexChanged.connect(lambda _: self.mark_dirty())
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
        self.traces.itemChanged.connect(self._item_changed)
        self.traces.itemSelectionChanged.connect(self._update_buttons)
        self.image_button = button("Export image...", self._export_image)
        self.csv_button = button("Export CSV...", self._export_csv)
        self.open_button = button("Open CSV...", self._open_csv)
        self.remove_button = button("Remove", self._remove_current)

        layout = QVBoxLayout(self)
        layout.addLayout(row(QLabel("Magnitude"), self.quantity, self.toolbar))
        layout.addWidget(self.canvas, 1)
        layout.addWidget(self.result)
        layout.addWidget(QLabel("Traces (double-click to rename)"))
        layout.addWidget(self.traces)
        layout.addLayout(row(self.image_button, self.csv_button, self.open_button,
                             self.remove_button))
        self._update_buttons()

        # Points arrive faster than the graph can be drawn.
        self._timer = QTimer(self, interval=REDRAW_MS)
        self._timer.timeout.connect(self._redraw)
        self._timer.start()

    def show_result(self, text: str = "", style: str = "") -> None:
        self.result.setText(text)
        self.result.setStyleSheet(f"font-size: 16px; font-weight: bold; {style}")

    # Graph

    def mark_dirty(self) -> None:
        self.dirty = True

    def _redraw(self) -> None:
        if not self.dirty:
            return
        self.dirty = False
        axes = draw(self.figure, self.visible(), self.quantity.currentData())
        axes.format_coord = lambda x, y: f"{x:.4f} GHz, {y:.2f}"
        self.toolbar.update()  # the zoom history belongs to the old axes
        self.canvas.draw_idle()

    # List of traces

    def add(self, trace: Trace) -> QListWidgetItem:
        item = QListWidgetItem(trace.name)
        item.setData(TRACE, trace)
        item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsEditable)
        item.setCheckState(Qt.CheckState.Unchecked)
        self.traces.addItem(item)
        item.setCheckState(Qt.CheckState.Checked)  # _item_changed() gives it a colour
        self.traces.setCurrentItem(item)
        return item

    def remove(self, item: QListWidgetItem) -> None:
        index = self.traces.row(item)
        if index >= 0:  # the user may have removed it before
            self.traces.takeItem(index)
            self.mark_dirty()
            self._update_buttons()

    def _items(self) -> list[QListWidgetItem]:
        return [self.traces.item(index) for index in range(self.traces.count())]

    def visible(self) -> list[tuple[Trace, str]]:
        """Traces with a check mark, and their colours."""
        return [(item.data(TRACE), item.data(COLOR)) for item in self._items()
                if item.checkState() == Qt.CheckState.Checked]

    def _item_changed(self, item: QListWidgetItem) -> None:
        """The user, or add(), changed the name or the check box."""
        color = None
        if item.checkState() == Qt.CheckState.Checked:
            color = item.data(COLOR) or self._free_color()
        trace = item.data(TRACE)
        trace.name = item.text().strip() or trace.name
        square = QPixmap(14, 14)
        square.fill(QColor(color) if color else Qt.GlobalColor.transparent)
        self.traces.blockSignals(True)
        item.setText(trace.name)
        item.setData(COLOR, color)
        item.setIcon(QIcon(square))
        self.traces.blockSignals(False)
        self.mark_dirty()
        self._update_buttons()

    def _free_color(self) -> str:
        """A trace keeps its colour while it is visible. Without a free one, the
        oldest trace is hidden."""
        colored = [item for item in self._items() if item.data(COLOR)]
        if len(colored) == len(COLORS):
            oldest = next(item for item in colored if item is not self.live)
            oldest.setCheckState(Qt.CheckState.Unchecked)
            colored.remove(oldest)
        used = {item.data(COLOR) for item in colored}
        return next(color for color in COLORS if color not in used)

    def _update_buttons(self) -> None:
        self.image_button.setEnabled(bool(self.visible()))
        chosen = self.traces.currentItem() is not None
        self.csv_button.setEnabled(chosen)
        self.remove_button.setEnabled(chosen)

    def _remove_current(self) -> None:
        item = self.traces.currentItem()
        if item is not self.live:
            self.remove(item)

    # Files

    def _ask_path(self, title: str, name: str, filters: str) -> str:
        path, chosen = QFileDialog.getSaveFileName(self, title, safe_name(name), filters)
        if path and not Path(path).suffix:
            path += re.search(r"\*(\.\w+)", chosen).group(1)
        return path

    def _save(self, action: Callable[[], None]) -> None:
        try:
            action()
        except OSError as error:
            self.problem.emit(f"Could not save the file: {error}")

    def _export_image(self) -> None:
        path = self._ask_path("Export image", self.visible()[0][0].name + ".png",
                              "PNG image (*.png);;SVG drawing (*.svg);;PDF document (*.pdf)")
        if not path:
            return
        if Path(path).suffix.lower() not in IMAGE_FORMATS:
            self.problem.emit("Choose a PNG, SVG or PDF file.")
            return
        self._save(lambda: save_image(path, self.visible(), self.quantity.currentData()))

    def _export_csv(self) -> None:
        trace = self.traces.currentItem().data(TRACE)
        path = self._ask_path("Export CSV", trace.name + ".csv", "CSV file (*.csv)")
        if path:
            self._save(lambda: trace.save_csv(path))

    def _open_csv(self) -> None:
        paths, _ = QFileDialog.getOpenFileNames(self, "Open CSV", "", "CSV file (*.csv)")
        for path in paths:
            try:
                self.add(Trace.load_csv(path))
            except (OSError, UnicodeDecodeError, TraceFileError) as error:
                self.problem.emit(f"Could not open {Path(path).name}: {error}")
