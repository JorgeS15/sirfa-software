"""State of one connection: turns the events of the reader into traces."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime

from .client import Client
from .protocol import (PROTOCOL_VERSION, DataEvent, DoneEvent, Event, PointEvent, ProfileInfo,
                       Response, RfEvent, StartEvent)
from .trace import Trace
from .transport import Transport


ERRORS = {
    "arg": "a value is missing or out of range",
    "state": "it is not possible in the present state",
    "data": "there is no profile, or the memory failed",
    "unknown": "this firmware does not have it",
}


class Session:
    """`changed(what)` is called with "hello", "rf", "profiles", "start", "point",
    "done" or "error"."""

    def __init__(self, transport: Transport, changed: Callable[[str], None],
                 on_line: Callable[[str, str], None] | None = None) -> None:
        self.changed = changed
        self.client = Client(transport, self._event, on_line)
        self.firmware = ""
        self.reader = ""
        self.simulated = False
        self.ready = False  # the reader answered to HELLO
        self.rf = "off"
        self.fault = "none"
        self.rail = "none"
        self.task = "none"
        self.trace: Trace | None = None  # running or last measurement
        self.done: DoneEvent | None = None
        self.profiles: list[ProfileInfo] = []
        self.error = ""
        self._next_name = ""
        self.client.send("HELLO", self._hello)

    def _fail(self, text: str) -> None:
        self.error = text
        self.changed("error")

    def _refused(self, command: str, answer: Response) -> None:
        reason = ERRORS.get(answer.error, answer.error)
        self._fail(f"The reader refused the command {command!r}: {reason}.")

    def _hello(self, answer: Response) -> None:
        version = answer.fields.get("protocol")
        if version != str(PROTOCOL_VERSION):
            self._fail(f"The reader speaks protocol {version or 'unknown'} and this program "
                       f"needs {PROTOCOL_VERSION}.")
            return
        self.firmware = answer.fields.get("firmware", "")
        self.reader = answer.fields.get("reader", "")
        self.simulated = answer.fields.get("simulated", "0") != "0"
        self.ready = True
        self.changed("hello")
        self.client.send("STATUS", self._status)
        self.refresh_profiles()

    def _status(self, answer: Response) -> None:
        if answer.ok:
            self.rf = answer.fields.get("rf", self.rf).lower()
            self.fault = answer.fields.get("fault", "none").lower()
            self.rail = answer.fields.get("rail", "none")
            self.task = answer.fields.get("task", "none").lower()
            self.changed("rf")

    def command(self, text: str, on_ok: Callable[[Response], None] | None = None) -> None:
        def answered(answer: Response) -> None:
            if not answer.ok:
                self._refused(text, answer)
            elif on_ok is not None:
                on_ok(answer)

        self.client.send(text, answered)

    def stop(self) -> None:
        # STOP also cuts a list of profiles that was arriving.
        self._next_name = ""
        self.command("STOP", lambda _: self.refresh_profiles())

    def measure(self, text: str, name: str) -> None:
        """Starts a measurement whose trace gets this name."""
        def answered(answer: Response) -> None:
            if not answer.ok:
                self._next_name = ""
                self._refused(text, answer)

        self._next_name = name
        self.client.send(text, answered)

    def refresh_profiles(self) -> None:
        def listed(rows: list) -> None:
            self.profiles = [row for row in rows if isinstance(row, ProfileInfo)]
            self.changed("profiles")

        self.client.send("PROFILES", on_list=listed)

    def fetch_profile(self, info: ProfileInfo, use: Callable[[Trace], None],
                      on_refused: Callable[[str], None] | None = None) -> None:
        command = f"PROFILE {info.slot}"

        def answered(answer: Response) -> None:
            if answer.ok:
                return
            if on_refused is None:
                self._refused(command, answer)
            else:
                on_refused(ERRORS.get(answer.error, answer.error))

        def received(rows: list) -> None:
            data = [row for row in rows if isinstance(row, DataEvent)]
            reader = self.reader if info.origin == "this" else "other"
            use(Trace.from_profile(info, data, reader=reader, firmware=self.firmware,
                                   simulated=self.simulated))

        self.client.send(command, answered, received)

    def _event(self, event: Event) -> None:
        if isinstance(event, RfEvent):
            self.rf, self.fault, self.rail = event.state, event.fault, event.rail
            self.changed("rf")
        elif isinstance(event, StartEvent):
            now = datetime.now().astimezone()
            name = self._next_name or f"{event.task.capitalize()} {now:%H:%M:%S}"
            self._next_name = ""
            self.task = event.task
            self.done = None
            self.trace = Trace.from_start(
                event, name, reader=self.reader, firmware=self.firmware,
                taken_at=now.isoformat(timespec="seconds"), simulated=self.simulated)
            self.changed("start")
        elif isinstance(event, PointEvent):
            if self.trace is not None and self.task != "none":
                self.trace.add(event)
                self.changed("point")
        elif isinstance(event, DoneEvent):
            self.task = "none"
            self.done = event
            if self.trace is not None:
                self.trace.result = event.result
            self.changed("done")
            # The list may have changed, or been refused during the measurement.
            self.refresh_profiles()
