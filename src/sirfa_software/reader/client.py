"""Conversation with a reader. Nothing here blocks: call poll() often, and it
calls the functions given to send() and to the constructor."""

from __future__ import annotations

import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field

from .protocol import (DamagedProfile, DataEvent, EndEvent, Event, ProfileInfo, ProtocolError,
                       Response, parse_line)
from .transport import Transport, TransportError

ANSWER_TIMEOUT_S = 3.0
LIST_TIMEOUT_S = 15.0  # between rows: the reader may go through many empty slots
MAX_LINE = 4096
URGENT = ("STOP", "RF OFF")


@dataclass
class _Pending:
    command: str
    on_answer: Callable[[Response], None] | None
    on_list: Callable[[list], None] | None
    accept: Callable[[Response], bool] | None = None
    deadline: float = 0.0
    rows: list = field(default_factory=list)


class Client:
    def __init__(self, transport: Transport, on_event: Callable[[Event], None],
                 on_line: Callable[[str, str], None] | None = None,
                 clock: Callable[[], float] = time.monotonic) -> None:
        self._transport = transport
        self._on_event = on_event
        self._on_line = on_line or (lambda direction, line: None)
        self._clock = clock
        self._buffer = b""
        self._queue: deque[_Pending] = deque()  # not sent yet
        self._waiting: _Pending | None = None   # sent, no answer yet
        self._list: _Pending | None = None      # answered, rows still arriving
        self.closed = False

    def hello(self, on_answer: Callable[[Response], None]) -> None:
        """First command of a connection. The empty line ends one that another
        program may have left half written, and the answers that belong to the past
        are ignored: only the one of HELLO has the protocol number."""
        self._transport.write(b"\n")
        self._queue.append(_Pending("HELLO", on_answer, None,
                                    accept=lambda answer: "protocol" in answer.fields))
        self._send_next()

    def send(self, command: str, on_answer: Callable[[Response], None] | None = None,
             on_list: Callable[[list], None] | None = None) -> None:
        """Sends one command when the previous ones are finished. `on_list` gets
        the *PROFILE or *DATA rows that follow the answer of PROFILES and PROFILE.

        STOP and RF OFF cancel the commands that are still waiting, and do not wait
        for the end of a list."""
        if self.closed:
            raise TransportError("There is no connection.")
        if any(char in command for char in "\r\n"):
            raise ValueError("a command is a single line")
        if command in URGENT:
            self._queue.clear()
        self._queue.append(_Pending(command, on_answer, on_list))
        self._send_next()

    def _send_next(self) -> None:
        if self.closed or not self._queue or self._waiting is not None:
            return
        if self._list is not None and self._queue[0].command not in URGENT:
            return
        pending = self._waiting = self._queue.popleft()
        self._on_line(">", pending.command)
        self._transport.write(pending.command.encode("ascii") + b"\n")
        pending.deadline = self._clock() + ANSWER_TIMEOUT_S

    def poll(self) -> None:
        """Handles what has arrived. Raises TransportError if the connection is
        lost or the reader stops answering."""
        if self.closed:
            return
        self._buffer += self._transport.read()
        *lines, self._buffer = self._buffer.split(b"\n")
        if len(self._buffer) > MAX_LINE:
            raise TransportError("This device does not speak the SIRFA protocol.")
        for raw in lines:
            if self.closed:  # a callback closed the connection
                return
            self._handle(raw.decode("ascii", "replace").rstrip("\r"))
        for pending in (self._waiting, self._list):
            if pending is not None and self._clock() > pending.deadline:
                raise TransportError(f"The reader did not answer to {pending.command!r}.")

    def close(self, stop: bool = False) -> None:
        """With `stop`, tells the reader to stop first, without waiting."""
        if self.closed:
            return
        self.closed = True
        try:
            if stop:
                self._transport.write(b"STOP\n")
        except TransportError:
            pass  # the connection is already lost
        finally:
            self._transport.close()

    def _handle(self, line: str) -> None:
        self._on_line("<", line)
        try:
            message = parse_line(line)
        except ProtocolError:
            return  # it stays visible in the log
        if message is None:
            return
        if isinstance(message, Response):
            self._answer(message)
        elif isinstance(message, (ProfileInfo, DamagedProfile, DataEvent)):
            if self._list is not None:
                self._list.rows.append(message)
                self._list.deadline = self._clock() + LIST_TIMEOUT_S
        elif isinstance(message, EndEvent):
            if self._list is not None:
                done, self._list = self._list, None
                if done.on_list is not None:
                    done.on_list(done.rows)
                self._send_next()
        else:
            self._on_event(message)

    def _answer(self, response: Response) -> None:
        if self._waiting is None:
            return  # answer to a command sent before this connection
        if self._waiting.accept is not None and not self._waiting.accept(response):
            return
        pending, self._waiting = self._waiting, None
        if response.ok and pending.on_list is not None:
            pending.deadline = self._clock() + LIST_TIMEOUT_S
            self._list = pending
        elif response.ok and pending.command == "STOP" and self._list is not None:
            self._list.on_list = None  # STOP cuts the list, which is not complete
        if pending.on_answer is not None:
            pending.on_answer(response)
        self._send_next()
