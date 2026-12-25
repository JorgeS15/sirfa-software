"""State of one connection: turns the events of the reader into traces."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime

from ..data.trace import Trace
from .client import Client
from .protocol import (PROTOCOL_VERSION, DamagedProfile, DataEvent, DoneEvent, Event, PointEvent,
                       ProfileInfo, Response, RfEvent, StartEvent, Timing)
from .transport import Transport

ERRORS = {
    "arg": "a value is missing or out of range",
    "state": "it is not possible in the present state",
    "data": "there is no profile, or the memory failed",
    "unknown": "this firmware does not have it",
}


class Session:
    """`changed(what)` is called with "hello", "rf", "profiles", "start", "sweep",
    "point", "done", "stored" or "error"."""

    def __init__(self, transport: Transport, changed: Callable[[str], None],
                 on_line: Callable[[str, str], None] | None = None) -> None:
        self.changed = changed
        self.client = Client(transport, self._event, on_line)
        self.firmware = ""
        self.reader = ""
        self.simulated = False
        self.timing: Timing | None = None  # unknown in firmware without these fields
        self.ready = False  # the reader answered to HELLO
        self.rf = "off"
        self.fault = "none"
        self.rail = "none"
        self.task = "none"
        self.trace: Trace | None = None  # running or last measurement
        self.done: DoneEvent | None = None
        self.sweep = 1  # running sweep, of `sweeps`
        self.sweeps = 1
        self._finished: list[dict[int, PointEvent]] = []  # sweeps before this one
        self.profiles: list[ProfileInfo] = []
        self.damaged: list[DamagedProfile] = []
        self._listed = False
        self.error = ""
        self._next_name = ""
        self.client.hello(self._hello)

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
        self.timing = Timing.from_fields(answer.fields)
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

    def raw(self, text: str) -> None:
        """Command written by hand. The answer, also a refusal, is only in the log."""
        word = text.split()[0]
        if text == "STOP":
            self.stop()
        elif word == "PROFILES":
            self.refresh_profiles()
        elif word == "PROFILE":
            self.client.send(text, on_list=lambda rows: None)
        elif word == "DELETE":
            self.client.send(text, lambda answer: self.refresh_profiles())
        elif word == "STATUS":
            self.client.send(text, self._status)
        else:
            self.client.send(text)

    def measure(self, text: str, name: str = "") -> None:
        """Starts a measurement whose trace gets this name."""
        def answered(answer: Response) -> None:
            if not answer.ok:
                self._next_name = ""
                self._refused(text, answer)

        self._next_name = name
        self.client.send(text, answered)

    def refresh_profiles(self) -> None:
        def listed(rows: list) -> None:
            self._listed = True
            self.profiles = [row for row in rows if isinstance(row, ProfileInfo)]
            self.damaged = [row for row in rows if isinstance(row, DamagedProfile)]
            self.changed("profiles")

        self._listed = False
        self.client.send("PROFILES", on_list=listed)

    def matched_profile(self) -> ProfileInfo | None:
        """Profile that the reader found most similar in the last Identify."""
        slot = self.done.fields.get("slot") if self.done is not None else None
        if self.done is None or self.done.task != "identify" or slot is None:
            return None
        return next((info for info in self.profiles if str(info.slot) == slot), None)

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
            self.sweep, self.sweeps = 1, event.sweeps
            self._finished = []
            self.trace = Trace.from_start(
                event, name, reader=self.reader, firmware=self.firmware,
                taken_at=now.isoformat(timespec="seconds"), simulated=self.simulated)
            self.changed("start")
        elif isinstance(event, PointEvent):
            if self.trace is not None and self.task != "none":
                if event.sweep != self.sweep:
                    self.sweep = event.sweep
                    self._finished.append(self.trace.points)
                    self.trace.points = {}  # never a mixture of two sweeps
                    self.changed("sweep")
                self.trace.add(event)
                self.changed("point")
        elif isinstance(event, DoneEvent):
            self.task = "none"
            self.done = event
            if self.trace is not None:
                self.trace.result = event.result
                if self._finished and event.result in (
                        "done", "pass", "fail", "ambiguous", "no_data", "no_profiles"):
                    self.trace.average([*self._finished, self.trace.points], self.sweeps)
            self.changed("done")
            if event.task == "register" and "slot" in event.fields:
                self._read_stored(int(event.fields["slot"]))
            # The list may also have been refused during the measurement.
            if event.task == "register" or not self._listed:
                self.refresh_profiles()

    def _read_stored(self, slot: int) -> None:
        """What the reader stored takes the place of the average made here, which
        lacks the points that did not reach the PC."""
        trace = self.trace
        if trace is None:
            return

        def received(stored: Trace) -> None:
            trace.points = stored.points
            self.changed("stored")

        self.fetch_profile(ProfileInfo(slot, trace.total, trace.start_hz, trace.step_hz, "this",
                                       trace.name), received)
