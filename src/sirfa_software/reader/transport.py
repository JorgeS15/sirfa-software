"""Ways to reach a reader. Each one has read(), write() and close(); read()
returns at once with the bytes that have arrived."""

from __future__ import annotations

import queue
import subprocess
import threading
from dataclasses import dataclass
from typing import Protocol


# USB vendor and product numbers of the reader, as (vid, pid). Empty until
# sirfa-firmware defines them: the user then chooses the port in the list.
READER_USB_IDS: frozenset[tuple[int, int]] = frozenset()


class TransportError(OSError):
    """The connection failed or was lost."""


class Transport(Protocol):
    def read(self) -> bytes: ...
    def write(self, data: bytes) -> None: ...
    def close(self) -> None: ...


class SerialTransport:
    """The USB serial port of the board. pyserial keeps DTR on while the port is
    open, which tells the reader that the program is there."""

    def __init__(self, port: str) -> None:
        import serial

        self._error = serial.SerialException
        try:
            # The baud rate has no effect on a USB virtual serial port.
            self._serial = serial.Serial(port, 115200, timeout=0, write_timeout=1)
            self._serial.reset_input_buffer()
        except (serial.SerialException, ValueError) as error:
            raise TransportError(str(error)) from error

    def read(self) -> bytes:
        try:
            return self._serial.read(65536)
        except (self._error, OSError, TypeError) as error:
            raise TransportError(f"The reader was disconnected ({error}).") from error

    def write(self, data: bytes) -> None:
        try:
            self._serial.write(data)
        except (self._error, OSError) as error:
            raise TransportError(f"The reader was disconnected ({error}).") from error

    def close(self) -> None:
        self._serial.close()


class ProcessTransport:
    """A program that speaks the protocol on its standard input and output, such
    as `sirfa-sim serve` of sirfa-firmware."""

    def __init__(self, command: list[str]) -> None:
        try:
            self._process = subprocess.Popen(
                command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, bufsize=0,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except OSError as error:
            raise TransportError(str(error)) from error
        self._chunks: queue.Queue[bytes] = queue.Queue()
        self._ended = False
        threading.Thread(target=self._pump, daemon=True).start()

    def _pump(self) -> None:
        while chunk := self._process.stdout.read(4096):
            self._chunks.put(chunk)
        self._chunks.put(b"")  # the program ended

    def read(self) -> bytes:
        data = b""
        while not self._chunks.empty():
            chunk = self._chunks.get()
            self._ended |= not chunk
            data += chunk
        if self._ended and not data:
            raise TransportError("The simulator program ended.")
        return data

    def write(self, data: bytes) -> None:
        try:
            self._process.stdin.write(data)
        except OSError as error:
            raise TransportError("The simulator program ended.") from error

    def close(self) -> None:
        self._process.kill()
        self._process.wait()


@dataclass(frozen=True)
class Port:
    name: str
    description: str
    is_reader: bool


def list_ports() -> list[Port]:
    """Serial ports of this computer."""
    from serial.tools import list_ports as ports

    return [Port(port.device, port.description, (port.vid, port.pid) in READER_USB_IDS)
            for port in sorted(ports.comports())]
