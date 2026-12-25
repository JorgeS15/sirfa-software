"""Uses the real window, with the demo reader. In CI it also leaves a screenshot
and an exported image in the folder of SIRFA_SCREENSHOTS."""

import os
import time
from pathlib import Path

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox  # noqa: E402

from sirfa_software.plot import COLORS  # noqa: E402
from sirfa_software.trace import Trace  # noqa: E402
from sirfa_software.window import MainWindow  # noqa: E402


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
    window.port.setCurrentIndex(window.port.findData("demo"))
    window.connect_button.click()
    wait(window, lambda: window.settings.rowCount() > 0)
    window.rf_button.click()
    wait(window, lambda: window.register_button.isEnabled())


def finish(window):
    wait(window, lambda: window.session.task != "none")
    wait(window, lambda: window.session.task == "none")
    wait(window, lambda: not window._dirty)


def test_register_verify_and_export(window, monkeypatch, tmp_path):
    connect(window)
    window.tag_name.setText("Tag A")
    window.register_button.click()
    finish(window)
    wait(window, lambda: window.profiles.count() == 1)

    window.profiles.setCurrentRow(0)
    window.verify_button.click()
    finish(window)
    assert window.result.text().startswith("PASS")
    assert [trace.name for trace, _ in window.visible_traces()] == [
        "Tag A", "Tag A (profile)", "Tag A (verify)"]

    folder = Path(os.environ.get("SIRFA_SCREENSHOTS", tmp_path))
    folder.mkdir(parents=True, exist_ok=True)
    window.app.processEvents()
    assert window.grab().save(str(folder / "window.png"))
    for button, name in ((window.image_button, "tag.png"), (window.image_button, "tag.svg"),
                         (window.image_button, "tag.pdf"), (window.csv_button, "tag.csv")):
        monkeypatch.setattr(QFileDialog, "getSaveFileName",
                            lambda *args, path=folder / name: (str(path), ""))
        button.click()
        assert (folder / name).stat().st_size > 1000
    assert Trace.load_csv(folder / "tag.csv").name == "Tag A (verify)"
    assert window.errors == []


def test_tone_stop_and_disconnect(window):
    connect(window)
    window.tone_button.click()
    wait(window, lambda: window.session.task == "tone")
    assert not window.sweep_button.isEnabled()
    window.stop_button.click()
    wait(window, lambda: window.session.task == "none")
    window.connect_button.click()
    assert window.session is None and not window.stop_button.isEnabled()


def test_settings_and_delete(window):
    connect(window)
    rows = {window.settings.item(row, 0).toolTip(): row
            for row in range(window.settings.rowCount())}
    window.settings.item(rows["step_hz"], 1).setText("100000000")
    window.settings.item(rows["register_sweeps"], 1).setText("2")
    window.settings.item(rows["register_samples"], 1).setText("64")
    # 41 points x 2 sweeps x 3.5 ms, before the values are applied
    assert "Register: about 0.3 s" in window.settings_time.text()
    assert window.sweep_time.text() == "about 1.4 s"
    window.settings.item(rows["register_sweeps"], 1).setText("x")
    assert window.settings_time.text() == ""
    window.settings.item(rows["register_sweeps"], 1).setText("2")
    window.apply_button.click()
    window.tag_name.setText("Tag B")
    window.register_button.click()
    finish(window)
    assert window.visible_traces()[0][0].total == 41 and window.session.sweeps == 2
    assert window.session.client._transport._settings["register_samples"] == "64"
    wait(window, lambda: window.profiles.count() == 1)
    window.profiles.setCurrentRow(0)
    window.delete_button.click()
    wait(window, lambda: window.profiles.count() == 0)


def test_export_all(window, monkeypatch, tmp_path):
    connect(window)
    for count, name in enumerate(("Same name", "Same name", "a/b"), 1):
        window.tag_name.setText(name)
        window.register_button.click()
        finish(window)
        wait(window, lambda count=count: window.profiles.count() == count)
    shown = window.traces.count()
    del window.session.client._transport._profiles[1]  # deleted on the screen meanwhile
    monkeypatch.setattr(QFileDialog, "getExistingDirectory", lambda *args: str(tmp_path))
    window.export_all_button.click()
    assert not window.register_button.isEnabled()
    wait(window, lambda: window.errors)

    folder = next(tmp_path.iterdir())
    assert sorted(path.name for path in folder.iterdir()) == [
        "00000 Same name.csv", "00000 Same name.png", "00002 a_b.csv", "00002 a_b.png"]
    trace = Trace.load_csv(folder / "00002 a_b.csv")
    assert (trace.name, trace.usable, trace.simulated) == ("a/b", 401, True)
    assert "1: Same name" in window.errors[0] and window.traces.count() == shown
    assert window.result.text().startswith("2 of 3 tags")
    assert window.register_button.isEnabled()


def test_stop_ends_the_export(window, monkeypatch, tmp_path):
    connect(window)
    window.tag_name.setText("Tag")
    window.register_button.click()
    finish(window)
    wait(window, lambda: window.profiles.count() == 1)
    monkeypatch.setattr(QFileDialog, "getExistingDirectory", lambda *args: str(tmp_path))
    window.export_all_button.click()
    window.stop_button.click()
    assert window.result.text().startswith("Export stopped")
    wait(window, lambda: window.session.client._waiting is None)
    assert window.register_button.isEnabled() and window.errors == []


def test_level_control_and_language(window):
    connect(window)
    table = window.settings

    def rows():
        return {table.item(row, 0).toolTip(): row for row in range(table.rowCount())}

    def shown(key):
        return not table.isRowHidden(rows()[key])

    assert shown("tx_target_dbm") and not shown("tx_att_db")
    table.cellWidget(rows()["tx_agc"], 1).setCurrentText("Off")
    assert shown("tx_att_db") and not shown("tx_target_dbm") and shown("rx_target_dbm")
    table.item(rows()["tx_att_db"], 1).setText("20.5")
    table.cellWidget(rows()["language"], 1).setCurrentIndex(1)
    window.apply_button.click()
    wait(window, lambda: table.item(rows()["tx_agc"], 1).data(Qt.ItemDataRole.UserRole) == "0")
    reader = window.session.client._transport
    assert (reader._settings["tx_att_db"], reader._settings["language"]) == ("20.5", "1")
    assert shown("tx_att_db") and not shown("tx_target_dbm")
    window.sweep_button.click()
    finish(window)
    window.quantity.setCurrentIndex(window.quantity.findData("tx_dbm"))
    levels = window.visible_traces()[0][0].series("tx_dbm")[1]
    assert levels[0] - levels[-1] > 5 and window.errors == []


def test_identify_shows_the_tag_found(window):
    connect(window)
    reader = window.session.client._transport
    for tag in (1, 2):
        reader.tag = tag
        window.tag_name.setText(f"Tag {tag}")
        window.register_button.click()
        finish(window)
        wait(window, lambda tag=tag: window.profiles.count() == tag)
    window.identify_button.click()
    finish(window)
    assert window.result.text().startswith("PASS: Tag 2  (NCC")
    wait(window, lambda: window.visible_traces()[-1][0].name == "Tag 2 (profile)")
    reader.tag = 9
    window.identify_button.click()
    finish(window)
    assert window.result.text().startswith("FAIL: the closest is Tag ")
    assert window.errors == []


def test_wrong_values_are_refused_before_the_reader(window):
    connect(window)
    window.register_button.click()  # no name
    window.step.setValue(1)
    window.sweep_button.click()  # 4001 points
    assert len(window.errors) == 2 and window.session.task == "none"


def test_ninth_trace_hides_the_oldest(window):
    items = [window.add_trace(Trace(f"T{i}", total=2, start_hz=4 * 10**9, step_hz=10**7))
             for i in range(9)]
    assert items[0].checkState() == Qt.CheckState.Unchecked
    colors = [color for _, color in window.visible_traces()]
    assert sorted(colors) == sorted(COLORS)
