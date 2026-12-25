"""One measured or stored response, and its CSV file."""

from __future__ import annotations

import csv
import math
import re
from dataclasses import dataclass, field
from pathlib import Path

from ..reader.protocol import (FLAG_VALID, DataEvent, PointEvent, ProfileInfo, StartEvent,
                               point_usable)

NAN = math.nan

# Quantity: (title in the program, label of the Y axis)
QUANTITIES = {
    "response_db": ("Tag response (RX - TX)", "Relative magnitude (dB)"),
    "rx_dbm": ("Received level", "Received level (dBm)"),
    "tx_dbm": ("Level at the TX antenna", "TX level (dBm)"),
    "reflected_dbm": ("Reflected by the TX antenna", "Reflected level (dBm)"),
}

COLUMNS = ("freq_hz", *QUANTITIES, "flags")
_INTEGERS = ("total", "start_hz", "step_hz")
_TEXTS = ("name", "task", "output", "result", "reader", "firmware", "taken_at")


def safe_name(name: str) -> str:
    """Name that Windows accepts for a file."""
    return re.sub(r'[<>:"/\\|?*]', "_", name).rstrip(". ") or "trace"


class TraceFileError(ValueError):
    """A CSV file that this program cannot open."""


@dataclass
class Trace:
    name: str
    task: str = "sweep"  # sweep, register, verify, tone or profile
    output: str = "TX"
    total: int = 0
    start_hz: int = 0
    step_hz: int = 0
    result: str = ""
    reader: str = ""
    firmware: str = ""
    taken_at: str = ""
    simulated: bool = False
    points: dict[int, PointEvent] = field(default_factory=dict)

    @classmethod
    def from_start(cls, event: StartEvent, name: str, **info) -> Trace:
        return cls(name, event.task, event.output, event.total, event.start_hz,
                   event.step_hz, **info)

    @classmethod
    def from_profile(cls, info: ProfileInfo, data: list[DataEvent], **extra) -> Trace:
        trace = cls(info.name, "profile", "TX", info.points, info.start_hz, info.step_hz,
                    **extra)
        for row in data:
            # A profile only keeps the response; a missing value was not usable.
            flags = 0 if math.isnan(row.response_db) else 1
            trace.add(PointEvent(row.index, row.freq_hz, NAN, NAN, NAN, row.response_db, flags))
        return trace

    def add(self, point: PointEvent) -> None:
        if 0 <= point.index < self.total:
            self.points[point.index] = point

    def average(self, sweeps: list[dict[int, PointEvent]], count: int) -> None:
        """Takes the mean in dB of several sweeps. As in the firmware, a point needs
        a usable reading in more than half of the `count` sweeps."""
        self.points = {}
        for index in sorted(set().union(*sweeps)):
            found = [sweep[index] for sweep in sweeps if index in sweep]
            good = [point for point in found if point_usable(point.flags)]
            if 2 * len(good) > count:
                means = {key: round(sum(getattr(point, key) for point in good) / len(good), 2)
                         for key in QUANTITIES}
                self.add(PointEvent(index, good[0].freq_hz, flags=FLAG_VALID, **means))
            else:
                self.add(PointEvent(index, found[0].freq_hz, NAN, NAN, NAN, NAN, 0))

    @property
    def missing(self) -> int:
        """Points that never reached the PC."""
        return self.total - len(self.points)

    @property
    def usable(self) -> int:
        return sum(point_usable(point.flags) for point in self.points.values())

    def series(self, quantity: str) -> tuple[list[float], list[float]]:
        """Frequencies in GHz and values. Points without a usable reading are NaN,
        so that they show as gaps."""
        freqs, values = [], []
        for index in range(self.total):
            point = self.points.get(index)
            freqs.append((self.start_hz + index * self.step_hz) / 1e9)
            good = point is not None and point_usable(point.flags)
            values.append(getattr(point, quantity) if good else NAN)
        return freqs, values

    def has(self, quantity: str) -> bool:
        return any(not math.isnan(value) for value in self.series(quantity)[1])

    def save_csv(self, path: str | Path) -> None:
        """Every point received, also the ones without a usable reading."""
        with open(path, "w", newline="", encoding="utf-8") as file:
            file.write("# SIRFA trace\n")
            for key in (*_TEXTS, *_INTEGERS):
                file.write(f"# {key}={getattr(self, key)}\n")
            file.write(f"# simulated={int(self.simulated)}\n")
            writer = csv.writer(file)
            writer.writerow(COLUMNS)
            for _, point in sorted(self.points.items()):
                writer.writerow([getattr(point, column) for column in COLUMNS])

    @classmethod
    def load_csv(cls, path: str | Path) -> Trace:
        try:
            with open(path, newline="", encoding="utf-8") as file:
                lines = file.read().splitlines()
            if not lines or lines[0] != "# SIRFA trace":
                raise TraceFileError("This is not a CSV file exported by this program.")
            comments = [line for line in lines[1:] if line.startswith("# ")]
            header = dict(line[2:].split("=", 1) for line in comments)
            trace = cls(**{key: header[key] for key in _TEXTS},
                        **{key: int(header[key]) for key in _INTEGERS},
                        simulated=header["simulated"] != "0")
            if trace.total <= 0 or trace.step_hz <= 0:
                raise ValueError("wrong number of points or step")
            for row in csv.DictReader(line for line in lines if not line.startswith("#")):
                freq = int(row["freq_hz"])
                index, rest = divmod(freq - trace.start_hz, trace.step_hz)
                if rest or not 0 <= index < trace.total:
                    raise ValueError(f"{freq} Hz is not a point of this sweep")
                levels = {key: float(row[key]) for key in QUANTITIES}
                trace.add(PointEvent(index, freq, flags=int(row["flags"]), **levels))
            return trace
        except TraceFileError:
            raise
        except (KeyError, TypeError, ValueError, csv.Error) as error:
            raise TraceFileError(f"The file is damaged: {error}") from error
