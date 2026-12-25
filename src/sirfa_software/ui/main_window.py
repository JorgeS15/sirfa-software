"""Main window. It owns the connection: turns what the pages ask into commands,
and what the reader says into changes of the pages."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import (QFileDialog, QListWidgetItem, QMainWindow, QMessageBox, QSplitter,
                               QTabWidget, QVBoxLayout, QWidget)

from .. import __version__
from ..data.export import TagExport
from ..data.trace import Trace
from ..reader.protocol import DamagedProfile, ProfileInfo, Response
from ..reader.session import Session
from ..reader.transport import TransportError
from .connection_bar import ConnectionBar
from .graph_panel import GraphPanel
from .log_page import LogPage
from .manual_page import ManualPage
from .settings_page import SettingsPage
from .tags_page import TagsPage
from .texts import RESULT_STYLE, measurement_result

POLL_MS = 20


class MainWindow(QMainWindow):
    def __init__(self, simulator: list[str] | None = None) -> None:
        super().__init__()
        self.session: Session | None = None
        self._export: TagExport | None = None  # running export of all the tags
        self._profile_items: dict[int, QListWidgetItem] = {}  # traces of profiles, by slot

        self.bar = ConnectionBar(simulator or [])
        self.tags = TagsPage()
        self.manual = ManualPage()
        self.settings = SettingsPage()
        self.log = LogPage()
        self.graph = GraphPanel()
        self._arrange()
        self._connect_signals()
        self._update()

        self._timer = QTimer(self, interval=POLL_MS)
        self._timer.timeout.connect(self._poll)
        self._timer.start()

    def _arrange(self) -> None:
        self.setWindowTitle(f"SIRFA reader {__version__}")
        self.resize(1200, 760)
        self.pages = QTabWidget()
        self.pages.addTab(self.tags, "Tags")
        self.pages.addTab(self.manual, "Manual control")
        self.pages.addTab(self.settings, "Reader settings")
        self.pages.addTab(self.log, "Log")
        splitter = QSplitter()
        splitter.addWidget(self.pages)
        splitter.addWidget(self.graph)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([360, 840])
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.addWidget(self.bar)
        layout.addWidget(splitter, 1)
        self.setCentralWidget(page)

    def _connect_signals(self) -> None:
        for part in (self.tags, self.manual, self.settings, self.log, self.graph):
            part.problem.connect(self.show_error)

        self.bar.connect_pressed.connect(self.toggle_connection)
        self.bar.rf_pressed.connect(self._toggle_rf)
        self.bar.stop_pressed.connect(self._stop)

        self.tags.register_requested.connect(lambda name: self._measure(f"REGISTER {name}", name))
        self.tags.identify_requested.connect(lambda: self._measure("IDENTIFY"))
        self.tags.read_requested.connect(self._read_tag)
        self.tags.verify_requested.connect(self._verify)
        self.tags.show_requested.connect(self._show_profile)
        self.tags.delete_requested.connect(self._delete_profile)
        self.tags.export_requested.connect(self._export_all)

        self.manual.sweep_requested.connect(self._measure)
        self.manual.tone_requested.connect(self._measure)
        self.manual.changed.connect(self._update_times)

        self.settings.changed.connect(self._update_times)
        self.settings.load_requested.connect(self._load_settings)
        self.settings.apply_requested.connect(self._apply_settings)

        self.log.command_requested.connect(self._send_by_hand)

    # State of the window

    def show_error(self, text: str) -> None:
        self.log.add("-", text)
        QMessageBox.warning(self, "SIRFA reader", text)

    def _update(self) -> None:
        """Buttons that can be used now."""
        session = self.session
        ready = session is not None and session.ready
        idle = ready and session.task == "none" and self._export is None
        measure = idle and session.rf == "ready"
        self.bar.show_session(session)
        self.tags.allow(measure, idle)
        self.manual.allow(measure)
        self.settings.allow(idle)
        self.log.allow(ready)
        self._update_times()

    def _update_times(self) -> None:
        timing = self.session.timing if self.session is not None else None
        self.settings.show_time(timing)
        self.manual.show_time(timing, self.settings.whole("register_samples"))

    # Connection

    def toggle_connection(self) -> None:
        if self.session is not None:
            self.disconnect_reader()
            return
        self.graph.show_result()
        self.log.add("-", f"Connecting to {self.bar.port.currentText()}")
        transport = None
        try:
            transport = self.bar.port.open()
            self.session = Session(transport, self._changed, self.log.add)
        except TransportError as error:
            if transport is not None:
                transport.close()
            self.show_error(f"Could not connect: {error}")
        self._update()

    def disconnect_reader(self, stop: bool = True) -> None:
        """With `stop`, does not leave the reader transmitting without the program."""
        session, self.session = self.session, None
        if session is None:
            return
        session.client.close(stop=stop and session.ready)
        self.log.add("-", "Disconnected")
        self.graph.live = None
        self._cancel_export()
        self._profile_items.clear()
        self.tags.fill([], [])
        self.settings.clear()
        self._update()

    def closeEvent(self, event) -> None:  # noqa: N802 (name given by Qt)
        self.disconnect_reader()
        super().closeEvent(event)

    def _talk(self, action: Callable[[Session], None]) -> None:
        """Runs something that uses the connection, which may be lost meanwhile."""
        if self.session is None:
            return
        try:
            action(self.session)
        except TransportError as error:
            self.disconnect_reader(stop=False)
            self.show_error(str(error))

    def _poll(self) -> None:
        self._talk(lambda session: session.client.poll())

    # News from the reader

    def _changed(self, what: str) -> None:
        session = self.session
        if session is None:
            return
        if what == "error":
            text = session.error
            if not session.ready:
                self.disconnect_reader(stop=False)
            self._show_error_later(text)
        elif what == "hello":
            self._load_settings()
        elif what == "profiles":
            self.tags.fill(session.profiles, session.damaged)
        elif what == "start":
            self._show_measuring(session)
            self.graph.live = self.graph.add(session.trace)
        elif what == "sweep":
            self._show_measuring(session)
        elif what in ("point", "stored"):
            self.graph.mark_dirty()
            return  # there are many, and they do not change the buttons
        elif what == "done":
            self._measurement_done(session)
        self._update()

    def _show_error_later(self, text: str) -> None:
        """A message box here would stop the conversation in the middle."""
        QTimer.singleShot(0, lambda: self.show_error(text))

    def _show_measuring(self, session: Session) -> None:
        count = f" sweep {session.sweep} of {session.sweeps}" if session.sweeps > 1 else ""
        self.graph.show_result(f"Measuring{count}...")

    def _measurement_done(self, session: Session) -> None:
        match = session.matched_profile()
        missing = session.trace.missing if session.trace is not None else 0
        self.graph.show_result(measurement_result(session.done, match, missing),
                               RESULT_STYLE.get(session.done.result, ""))
        self.graph.live = None
        self.graph.mark_dirty()
        if match is not None:
            self._show_profile(match)

    # Commands

    def _measure(self, command: str, name: str = "") -> None:
        self._talk(lambda session: session.measure(command, name))

    def _toggle_rf(self) -> None:
        def toggle(session: Session) -> None:
            session.command({"off": "RF ON", "fault": "RF CONFIRM"}.get(session.rf, "RF OFF"))

        self._talk(toggle)

    def _stop(self) -> None:
        self._cancel_export()
        self._talk(lambda session: session.stop())
        self._update()

    def _read_tag(self, name: str) -> None:
        self.manual.output.setCurrentText("TX")
        if command := self.manual.sweep_command():
            self._measure(command, name)

    def _verify(self, info: ProfileInfo) -> None:
        """Shows the profile together with the new measurement."""
        self._show_profile(info)
        self._measure(f"VERIFY {info.slot}", f"{info.name} (verify)")

    def _show_profile(self, info: ProfileInfo) -> None:
        def received(trace: Trace) -> None:
            trace.name = f"{trace.name} (profile)"
            if info.slot in self._profile_items:
                self.graph.remove(self._profile_items[info.slot])
            self._profile_items[info.slot] = self.graph.add(trace)

        self._talk(lambda session: session.fetch_profile(info, received))

    def _delete_profile(self, info: ProfileInfo | DamagedProfile) -> None:
        name = f"\"{info.name}\"" if isinstance(info, ProfileInfo) else f"in slot {info.slot}"
        answer = QMessageBox.question(
            self, "Delete profile", f"Delete the profile {name} from the reader?")
        if answer == QMessageBox.StandardButton.Yes:
            self._talk(lambda session: session.command(
                f"DELETE {info.slot}", lambda _: session.refresh_profiles()))

    def _load_settings(self) -> None:
        def received(answer: Response) -> None:
            self.settings.fill(answer.fields)
            self._update()

        self._talk(lambda session: session.command("GET", received))

    def _apply_settings(self, commands: list[str]) -> None:
        for command in commands:
            self._talk(lambda session, command=command: session.command(command))
        self._load_settings()

    def _send_by_hand(self, command: str) -> None:
        self._talk(lambda session: session.raw(command))
        if command.startswith("SET "):
            self._load_settings()

    # Export of all the tags

    def _export_all(self) -> None:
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
        self._talk(lambda _: self._export.start())
        self._update()

    def _export_progress(self) -> None:
        export = self._export
        if not export.finished:
            self.graph.show_result(f"Exporting tag {export.done + 1} of {export.total}...")
            return
        self._export = None
        self.graph.show_result(
            f"{export.saved} of {export.total} tags exported to {export.folder}")
        self._update()
        if export.errors:
            self._show_error_later("These tags were not exported:\n" + "\n".join(export.errors))

    def _cancel_export(self) -> None:
        if self._export is not None:
            export, self._export = self._export, None
            export.cancelled = True
            self.graph.show_result(f"Export stopped: {export.saved} of {export.total} tags are "
                                   f"in {export.folder}")
