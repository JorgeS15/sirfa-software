"""The serial port, with a pseudo terminal in place of the USB cable. Windows has
none, so this runs on Linux and macOS."""

import os
import sys
import threading
import time

import pytest

from sirfa_software.reader.demo import DemoReader
from sirfa_software.reader.session import Session
from sirfa_software.reader.transport import SerialTransport, TransportError, list_ports

pytest.importorskip("serial")
pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="there are no pseudo terminals")


class Board:
    """Demo reader at the other end of the cable."""

    def __init__(self):
        self.reader = DemoReader()
        self._end, self._cable = os.openpty()
        self.port = os.ttyname(self._cable)
        os.set_blocking(self._end, False)
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run)
        self._thread.start()

    def _run(self):
        output = b""
        while not self._stop.is_set():
            try:
                self.reader.write(os.read(self._end, 4096))
            except BlockingIOError:
                pass
            output += self.reader.read()
            try:
                output = output[os.write(self._end, output):] if output else b""
            except BlockingIOError:
                pass
            time.sleep(0.001)

    def unplug(self):
        if not self._stop.is_set():
            self._stop.set()
            self._thread.join()
            os.close(self._cable)
            os.close(self._end)


@pytest.fixture
def board():
    board = Board()
    yield board
    board.unplug()


def wait(session, condition):
    end = time.monotonic() + 20
    while not condition():
        assert time.monotonic() < end, "timeout"
        session.client.poll()
        time.sleep(0.002)


def test_register_and_verify_over_the_port(board):
    changes = []
    session = Session(SerialTransport(board.port), changes.append)
    wait(session, lambda: "profiles" in changes)
    session.command("RF ON")
    wait(session, lambda: session.rf == "ready")
    session.measure("REGISTER Tag 1", "Tag 1")
    wait(session, lambda: session.profiles)
    assert session.trace.missing == 0 and session.trace.usable == 401
    session.measure("VERIFY 0", "Verify")
    wait(session, lambda: session.done is not None and session.done.task == "verify")
    assert session.done.result == "pass" and session.trace.missing == 0
    assert "error" not in changes

    # The program closes in the middle of a measurement, and opens again.
    session.measure("TONE TX 6000000000")
    wait(session, lambda: session.task == "tone")
    session.client.close(stop=True)
    again = Session(SerialTransport(board.port), lambda what: None)
    wait(again, lambda: again.profiles)
    assert again.ready and again.task == "none"
    again.client.close()


def test_unplugged_reader(board):
    session = Session(SerialTransport(board.port), lambda what: None)
    wait(session, lambda: session.ready)
    board.unplug()
    with pytest.raises(TransportError):
        wait(session, lambda: False)
    session.client.close(stop=True)  # does not fail


def test_port_of_the_reader_is_recognised(monkeypatch):
    from serial.tools import list_ports as ports
    from serial.tools.list_ports_common import ListPortInfo

    reader, other, plain = (ListPortInfo(name) for name in ("COM7", "COM3", "COM1"))
    reader.vid, reader.pid = 0xCAFE, 0x4001
    other.vid, other.pid = 0xCAFE, 0x4002
    monkeypatch.setattr(ports, "comports", lambda: [reader, other, plain])
    assert [(port.name, port.is_reader) for port in list_ports()] == [
        ("COM1", False), ("COM3", False), ("COM7", True)]


def test_missing_port():
    with pytest.raises(TransportError):
        SerialTransport("/dev/there-is-no-such-port")
    assert isinstance(list_ports(), list)
