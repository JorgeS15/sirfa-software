"""Serial protocol of the reader: ASCII lines, defined in docs/protocol.md of
sirfa-firmware. This module only converts between lines and Python values."""

from __future__ import annotations

import math
from dataclasses import dataclass

PROTOCOL_VERSION = 1

OUTPUTS = ("TX", "RF8", "RF16", "RF32")

# Limits of each output in Hz: start, stop, frequency grid (adf4371.c of the firmware).
OUTPUT_LIMITS = {
    "TX": (4_000_000_000, 8_000_000_000, 10_000),
    "RF8": (62_500_000, 8_000_000_000, 10_000),
    "RF16": (8_000_000_000, 16_000_000_000, 20_000),
    "RF32": (16_000_000_000, 32_000_000_000, 40_000),
}
MAX_POINTS = 2001
MAX_COMMAND = 127
PROFILE_NAME_MAX = 23

# Flags of a point (sweep.h of the firmware).
FLAG_VALID = 0x01
FLAG_NO_LOCK = 0x02
FLAG_TX_LEVEL = 0x04
FLAG_RX_LEVEL = 0x08
FLAG_RANGE = 0x10


class ProtocolError(ValueError):
    """A line that does not follow the protocol."""


@dataclass(frozen=True)
class Response:
    ok: bool
    fields: dict[str, str]
    error: str = ""


@dataclass(frozen=True)
class RfEvent:
    state: str
    fault: str
    rail: str


@dataclass(frozen=True)
class StartEvent:
    task: str
    total: int
    start_hz: int
    step_hz: int
    output: str
    sweeps: int = 1  # Register measures the tag this number of times


@dataclass(frozen=True)
class PointEvent:
    index: int
    freq_hz: int
    tx_dbm: float
    reflected_dbm: float
    rx_dbm: float
    response_db: float
    flags: int
    sweep: int = 1  # from 1; the index starts again in each one


@dataclass(frozen=True)
class DoneEvent:
    task: str
    result: str
    fields: dict[str, str]


@dataclass(frozen=True)
class ProfileInfo:
    slot: int
    points: int
    start_hz: int
    step_hz: int
    origin: str  # "this" reader or "other"
    name: str


@dataclass(frozen=True)
class DamagedProfile:
    """A profile that the reader can only delete."""

    slot: int


@dataclass(frozen=True)
class DataEvent:
    index: int
    freq_hz: int
    response_db: float


@dataclass(frozen=True)
class EndEvent:
    pass


Event = (RfEvent | StartEvent | PointEvent | DoneEvent | ProfileInfo | DamagedProfile | DataEvent
         | EndEvent)


def _fields(words: list[str]) -> dict[str, str]:
    return dict(word.split("=", 1) for word in words if "=" in word)


def _event(line: str) -> Event | None:
    words = line[1:].split()
    kind = words[0] if words else ""
    if kind == "RF":
        return RfEvent(words[1].lower(), words[2].lower(), words[3])
    if kind == "START":
        output = words[5].upper() if len(words) > 5 else "TX"
        sweeps = int(words[6]) if len(words) > 6 else 1
        return StartEvent(words[1].lower(), int(words[2]), int(words[3]), int(words[4]), output,
                          sweeps)
    if kind == "POINT":
        levels = [float(word) for word in words[3:7]]
        return PointEvent(int(words[1]), int(words[2]), *levels, flags=int(words[7]),
                          sweep=int(words[8]) if len(words) > 8 else 1)
    if kind == "DONE":
        return DoneEvent(words[1].lower(), words[2].lower(), _fields(words[3:]))
    if kind == "PROFILE":
        # The name comes last and may have spaces.
        _, slot, points, start, step, origin, name = line[1:].split(" ", 6)
        return ProfileInfo(int(slot), int(points), int(start), int(step), origin.lower(), name)
    if kind == "DAMAGED":
        return DamagedProfile(int(words[1]))
    if kind == "DATA":
        return DataEvent(int(words[1]), int(words[2]), float(words[3]))
    if kind == "END":
        return EndEvent()
    return None  # event of a newer firmware


def parse_line(line: str) -> Response | Event | None:
    """Value of one line, or None if the line has no meaning for this version."""
    line = line.rstrip("\r\n")
    words = line.split()
    if not words:
        return None
    if words[0] == "OK":
        return Response(True, _fields(words[1:]))
    if words[0] == "ERR":
        return Response(False, {}, " ".join(words[1:]) or "unknown")
    if line.startswith("*"):
        try:
            return _event(line)
        except (ValueError, IndexError, TypeError) as error:
            raise ProtocolError(f"cannot read line: {line!r}") from error
    return None


def point_usable(flags: int) -> bool:
    """Same rule as sweep_point_usable() of the firmware."""
    return flags & (FLAG_VALID | FLAG_RANGE) == FLAG_VALID


def check_name(name: str) -> str:
    """Error message for a tag name, or an empty string if the reader accepts it."""
    if not 1 <= len(name) <= PROFILE_NAME_MAX:
        return f"The name needs 1 to {PROFILE_NAME_MAX} characters."
    if any(not " " <= char <= "~" for char in name):
        return "Use only unaccented letters, digits and symbols."
    if name != name.strip():
        return "The name cannot start or end with a space."
    return ""


def check_sweep(output: str, start_hz: int, stop_hz: int, step_hz: int) -> str:
    """Error message for a sweep, or an empty string if the reader accepts it."""
    low, high, grid = OUTPUT_LIMITS[output]
    if not low <= start_hz <= stop_hz <= high:
        return f"{output} goes from {low / 1e6:g} to {high / 1e6:g} MHz, with start below stop."
    if step_hz <= 0 or step_hz % grid or start_hz % grid:
        return f"Start and step must be multiples of {grid / 1e3:g} kHz on {output}."
    points = (stop_hz - start_hz) // step_hz + 1
    if points > MAX_POINTS:
        return f"This sweep has {points} points and the maximum is {MAX_POINTS}. Use a larger step."
    return ""


@dataclass(frozen=True)
class Timing:
    """Typical times of the reader, from the answer to HELLO."""

    point_us: float
    sample_ns: float

    @classmethod
    def from_fields(cls, fields: dict[str, str]) -> Timing | None:
        try:
            return cls(float(fields["point_us"]), float(fields["sample_ns"]))
        except (KeyError, ValueError):
            return None

    def seconds(self, points: int, sweeps: int = 1, samples: int = 0, dwell_us: int = 0) -> float:
        """`samples` counts on the TX output, and `dwell_us` on the other ones."""
        point_us = self.point_us + samples * self.sample_ns / 1000 + dwell_us
        return sweeps * points * point_us / 1e6


def format_time(seconds: float) -> str:
    if seconds < 10:
        return f"about {max(seconds, 0.1):.1f} s"
    minutes, rest = divmod(round(seconds), 60)
    return f"about {minutes} min {rest} s" if minutes else f"about {rest} s"


def format_level(value: float) -> str:
    return "nan" if math.isnan(value) else f"{value:.2f}"
