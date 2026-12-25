"""Uses the real window, with the demo reader. In CI it also leaves a screenshot
and an exported image in the folder of SIRFA_SCREENSHOTS."""

import os
import time
from pathlib import Path

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox  # noqa: E402

from sirfa_software.data.plot import COLORS  # noqa: E402
from sirfa_software.data.trace import Trace  # noqa: E402
from sirfa_software.reader.transport import Port, TransportError  # noqa: E402
from sirfa_software.ui import connection_bar  # noqa: E402
from sirfa_software.ui.main_window import MainWindow  # noqa: E402


@pytest.fixture
def window(monkeypatch):
    app = QApplication.instance() or QApplication([])
    errors = []
    monkeypatch.setattr(MainWindow, "show_error", lambda self, text: errors.append(text))
    monkeypatch.setattr(QMessageBox, "question",
                        lambda *args: QMessageBox.StandardButton.Yes)
    window = MainWindow()
    window.errors = errors
    window.app = app
    window.show()
    yield window
    window.close()


def wait(window, condition, seconds=15):
    end = time.monotonic() + seconds
    while not condition():
        assert time.monotonic() < end, "timeout"
        window.app.processEvents()
        time.sleep(0.005)


def connect(window):
    window.bar.port.setCurrentIndex(window.bar.port.findData("demo"))
    window.bar.connect_button.click()
    wait(window, lambda: window.settings.table.rowCount() > 0)
    window.bar.rf_button.click()
    wait(window, lambda: window.tags.register_button.isEnabled())


def finish(window):
    wait(window, lambda: window.session.task != "none")
    wait(window, lambda: window.session.task == "none")
    wait(window, lambda: not window.graph.dirty)


def test_register_verify_and_export(window, monkeypatch, tmp_path):
    connect(window)
    window.tags.name.setText("Tag A")
    window.tags.register_button.click()
    finish(window)
    wait(window, lambda: window.tags.profiles.count() == 1)

    window.tags.profiles.setCurrentRow(0)
    window.tags.verify_button.click()
    finish(window)
    assert window.graph.result.text().startswith("PASS")
    assert [trace.name for trace, _ in window.graph.visible()] == [
        "Tag A", "Tag A (profile)", "Tag A (verify)"]

    folder = Path(os.environ.get("SIRFA_SCREENSHOTS", tmp_path))
    folder.mkdir(parents=True, exist_ok=True)
    window.app.processEvents()
    assert window.grab().save(str(folder / "window.png"))
    graph = window.graph
    for button, name in ((graph.image_button, "tag.png"), (graph.image_button, "tag.svg"),
                         (graph.image_button, "tag.pdf"), (graph.csv_button, "tag.csv")):
        monkeypatch.setattr(QFileDialog, "getSaveFileName",
                            lambda *args, path=folder / name: (str(path), ""))
        button.click()
        assert (folder / name).stat().st_size > 1000
    assert Trace.load_csv(folder / "tag.csv").name == "Tag A (verify)"
    assert window.errors == []


def test_tone_stop_and_disconnect(window):
    connect(window)
    window.manual.tone_button.click()
    wait(window, lambda: window.session.task == "tone")
    assert not window.manual.sweep_button.isEnabled()
    window.bar.stop_button.click()
    wait(window, lambda: window.session.task == "none")
    window.bar.connect_button.click()
    assert window.session is None and not window.bar.stop_button.isEnabled()


def test_settings_and_delete(window):
    connect(window)
    rows = {window.settings.table.item(row, 0).toolTip(): row
            for row in range(window.settings.table.rowCount())}
    window.settings.table.item(rows["step_hz"], 1).setText("100000000")
    window.settings.table.item(rows["register_sweeps"], 1).setText("2")
    window.settings.table.item(rows["register_samples"], 1).setText("64")
    # 41 points x 2 sweeps x 3.5 ms, before the values are applied
    assert "Register: about 0.3 s" in window.settings.time.text()
    assert window.manual.time.text() == "about 1.4 s"
    window.settings.table.item(rows["register_sweeps"], 1).setText("x")
    assert window.settings.time.text() == ""
    window.settings.table.item(rows["register_sweeps"], 1).setText("2")
    window.settings.apply_button.click()
    window.tags.name.setText("Tag B")
    window.tags.register_button.click()
    finish(window)
    assert window.graph.visible()[0][0].total == 41 and window.session.sweeps == 2
    assert window.session.client._transport._settings["register_samples"] == "64"
    wait(window, lambda: window.tags.profiles.count() == 1)
    window.tags.profiles.setCurrentRow(0)
    window.tags.delete_button.click()
    wait(window, lambda: window.tags.profiles.count() == 0)


def test_export_all(window, monkeypatch, tmp_path):
    connect(window)
    for count, name in enumerate(("Same name", "Same name", "a/b"), 1):
        window.tags.name.setText(name)
        window.tags.register_button.click()
        finish(window)
        wait(window, lambda count=count: window.tags.profiles.count() == count)
    shown = window.graph.traces.count()
    del window.session.client._transport._profiles[1]  # deleted on the screen meanwhile
    monkeypatch.setattr(QFileDialog, "getExistingDirectory", lambda *args: str(tmp_path))
    window.tags.export_button.click()
    assert not window.tags.register_button.isEnabled()
    wait(window, lambda: window.errors)

    folder = next(tmp_path.iterdir())
    assert sorted(path.name for path in folder.iterdir()) == [
        "00000 Same name.csv", "00000 Same name.png", "00002 a_b.csv", "00002 a_b.png"]
    trace = Trace.load_csv(folder / "00002 a_b.csv")
    assert (trace.name, trace.usable, trace.simulated) == ("a/b", 401, True)
    assert "1: Same name" in window.errors[0] and window.graph.traces.count() == shown
    assert window.graph.result.text().startswith("2 of 3 tags")
    assert window.tags.register_button.isEnabled()


def test_stop_ends_the_export(window, monkeypatch, tmp_path):
    connect(window)
    window.tags.name.setText("Tag")
    window.tags.register_button.click()
    finish(window)
    wait(window, lambda: window.tags.profiles.count() == 1)
    monkeypatch.setattr(QFileDialog, "getExistingDirectory", lambda *args: str(tmp_path))
    window.tags.export_button.click()
    window.bar.stop_button.click()
    assert window.graph.result.text().startswith("Export stopped")
    wait(window, lambda: window.session.client._waiting is None)
    assert window.tags.register_button.isEnabled() and window.errors == []


def test_level_control_and_language(window):
    connect(window)
    table = window.settings.table

    def rows():
        return {table.item(row, 0).toolTip(): row for row in range(table.rowCount())}

    def shown(key):
        return not table.isRowHidden(rows()[key])

    assert shown("tx_target_dbm") and not shown("tx_att_db")
    table.cellWidget(rows()["tx_agc"], 1).setCurrentText("Off")
    assert shown("tx_att_db") and not shown("tx_target_dbm") and shown("rx_target_dbm")
    table.item(rows()["tx_att_db"], 1).setText("20.5")
    table.cellWidget(rows()["language"], 1).setCurrentIndex(1)
    window.settings.apply_button.click()
    wait(window, lambda: table.item(rows()["tx_agc"], 1).data(Qt.ItemDataRole.UserRole) == "0")
    reader = window.session.client._transport
    assert (reader._settings["tx_att_db"], reader._settings["language"]) == ("20.5", "1")
    assert shown("tx_att_db") and not shown("tx_target_dbm")
    window.manual.sweep_button.click()
    finish(window)
    window.graph.quantity.setCurrentIndex(window.graph.quantity.findData("tx_dbm"))
    levels = window.graph.visible()[0][0].series("tx_dbm")[1]
    assert levels[0] - levels[-1] > 5 and window.errors == []


def test_identify_shows_the_tag_found(window):
    connect(window)
    reader = window.session.client._transport
    for tag in (1, 2):
        reader.tag = tag
        window.tags.name.setText(f"Tag {tag}")
        window.tags.register_button.click()
        finish(window)
        wait(window, lambda tag=tag: window.tags.profiles.count() == tag)
    window.tags.identify_button.click()
    finish(window)
    assert window.graph.result.text().startswith("PASS: Tag 2  (NCC")
    wait(window, lambda: window.graph.visible()[-1][0].name == "Tag 2 (profile)")
    reader.tag = 9
    window.tags.identify_button.click()
    finish(window)
    assert window.graph.result.text().startswith("FAIL: the closest is Tag ")
    assert window.errors == []


def test_wrong_values_are_refused_before_the_reader(window):
    connect(window)
    window.tags.register_button.click()  # no name
    window.manual.step.setValue(1)
    window.manual.sweep_button.click()  # 4001 points
    assert len(window.errors) == 2 and window.session.task == "none"


def test_ninth_trace_hides_the_oldest(window):
    items = [window.graph.add(Trace(f"T{i}", total=2, start_hz=4 * 10**9, step_hz=10**7))
             for i in range(9)]
    assert items[0].checkState() == Qt.CheckState.Unchecked
    colors = [color for _, color in window.graph.visible()]
    assert sorted(colors) == sorted(COLORS)


def test_log_sends_commands_and_is_saved(window, monkeypatch, tmp_path):
    assert not window.log.send_button.isEnabled()
    connect(window)
    for command in ("SET register_samples 32", "NONSENSE",
                    "SWEEP TX 4000000000 5000000000 10000000 0"):
        window.log.command.setText(command)
        window.log.send_button.click()
    finish(window)
    rows = window.settings.rows()
    assert window.settings.table.item(rows["register_samples"], 1).text() == "32"
    assert len(window.graph.visible()[0][0].points) == 101
    window.log.command.setText("ação")
    window.log.send_button.click()
    assert len(window.errors) == 1  # and a refusal of the reader is only in the log

    path = tmp_path / "log.txt"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *args: (str(path), ""))
    window.log.save_button.click()
    text = path.read_text(encoding="utf-8")
    assert "> NONSENSE" in text and "< ERR unknown" in text and "*POINT" not in text


def test_port_of_the_reader_is_chosen(window, monkeypatch):
    ports = [Port("COM3", "Bluetooth", False), Port("COM7", "USB Serial Device", True)]
    monkeypatch.setattr(connection_bar, "list_ports", lambda: ports)
    box = window.bar.port
    box.setCurrentIndex(box.findData("demo"))
    box.refresh()
    assert box.currentData() == "COM7" and "SIRFA reader" in box.currentText()
    box.setCurrentIndex(box.findData("COM3"))
    box.refresh()
    assert box.currentData() == "COM3"  # the choice of the user stays
    del ports[:]
    box.refresh()
    assert box.currentData() == "demo"


def test_lost_connection_is_reported(window, monkeypatch):
    connect(window)

    def lost():
        raise TransportError("The reader was disconnected.")

    monkeypatch.setattr(window.session.client._transport, "read", lost)
    wait(window, lambda: window.session is None)
    assert window.errors == ["The reader was disconnected."]
    assert window.bar.connect_button.text() == "Connect"
    connect(window)  # and it can connect again
