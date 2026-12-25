"""Page "Tags": register, identify and verify, and the profiles of the reader."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QLabel, QLineEdit, QListWidget, QListWidgetItem, QVBoxLayout, QWidget

from ..reader.protocol import DamagedProfile, ProfileInfo, check_name
from .widgets import button, row


class TagsPage(QWidget):
    problem = Signal(str)
    register_requested = Signal(str)  # name
    read_requested = Signal(str)      # name, which may be empty
    identify_requested = Signal()
    verify_requested = Signal(object)  # ProfileInfo
    show_requested = Signal(object)    # ProfileInfo
    delete_requested = Signal(object)  # ProfileInfo or DamagedProfile
    export_requested = Signal()

    def __init__(self) -> None:
        super().__init__()
        self._measure = self._idle = False
        self.name = QLineEdit(placeholderText="Name of the tag")
        self.name.returnPressed.connect(self._register)
        self.register_button = button("Register tag", self._register)
        self.identify_button = button("Identify tag", self.identify_requested.emit)
        self.identify_button.setToolTip("Compares the tag with every profile of the reader")
        self.read_button = button("Read tag without saving",
                                  lambda: self.read_requested.emit(self.name.text().strip()))
        self.read_button.setToolTip("Sweep with the range of the page Manual control")
        self.profiles = QListWidget()
        self.profiles.itemSelectionChanged.connect(self._update_buttons)
        self.verify_button = button("Verify against this profile",
                                    lambda: self.verify_requested.emit(self.chosen()))
        self.show_button = button("Show", lambda: self.show_requested.emit(self.chosen()))
        self.delete_button = button("Delete", lambda: self.delete_requested.emit(self.chosen()))
        self.export_button = button("Export all tags...", self.export_requested.emit)

        layout = QVBoxLayout(self)
        layout.addWidget(self.name)
        layout.addWidget(self.register_button)
        layout.addWidget(self.identify_button)
        layout.addWidget(self.read_button)
        layout.addWidget(QLabel("Profiles stored in the reader"))
        layout.addWidget(self.profiles, 1)
        layout.addWidget(self.verify_button)
        layout.addLayout(row(self.show_button, self.delete_button))
        layout.addWidget(self.export_button)
        self._update_buttons()

    def fill(self, profiles: list[ProfileInfo], damaged: list[DamagedProfile]) -> None:
        self.profiles.clear()
        for info in profiles:
            other = "" if info.origin == "this" else "  (made by another reader)"
            self._add(f"{info.slot}: {info.name}{other}", info)
        for info in damaged:
            self._add(f"{info.slot}: damaged, can only be deleted", info)
        self._update_buttons()

    def _add(self, text: str, info: ProfileInfo | DamagedProfile) -> None:
        item = QListWidgetItem(text)
        item.setData(Qt.ItemDataRole.UserRole, info)
        self.profiles.addItem(item)

    def chosen(self) -> ProfileInfo | DamagedProfile | None:
        items = self.profiles.selectedItems()
        return items[0].data(Qt.ItemDataRole.UserRole) if items else None

    def allow(self, measure: bool, idle: bool) -> None:
        """`measure`: a measurement can start. `idle`: the memory can be used."""
        self._measure, self._idle = measure, idle
        self._update_buttons()

    def _update_buttons(self) -> None:
        chosen = self.chosen()
        readable = isinstance(chosen, ProfileInfo)
        stored = any(isinstance(self.profiles.item(i).data(Qt.ItemDataRole.UserRole), ProfileInfo)
                     for i in range(self.profiles.count()))
        self.register_button.setEnabled(self._measure)
        self.read_button.setEnabled(self._measure)
        self.identify_button.setEnabled(self._measure and stored)
        self.verify_button.setEnabled(self._measure and readable)
        self.show_button.setEnabled(self._idle and readable)
        self.delete_button.setEnabled(self._idle and chosen is not None)
        self.export_button.setEnabled(self._idle and stored)

    def _register(self) -> None:
        if not self.register_button.isEnabled():
            return  # Enter in the name
        name = self.name.text().strip()
        if error := check_name(name):
            self.problem.emit(error)
        else:
            self.register_requested.emit(name)
