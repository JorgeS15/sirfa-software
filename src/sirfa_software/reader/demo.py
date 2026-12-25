"""Demo reader inside the program, to try it without a board.

The responses are invented and say nothing about real tags or about the real
reader. It answers `simulated=1`, so that every plot and file made with it is
marked as simulated."""

from __future__ import annotations

import math
import random
import time
from collections.abc import Callable

from .protocol import OUTPUT_LIMITS, check_name, check_sweep, format_level

POINT_TIME_S = 0.0035  # about the lock time of the synthesizer
POWER_UP_S = 0.3
SWITCHES = ("tx_agc", "rx_agc", "language", "privacy")  # settings that are 0 or 1
READER_ID = "0" * 24
SLOTS = 1000  # more than anyone will register here
OPEN_TX_DBM = 19.5  # at 4 GHz without attenuation, from the RF budget, as OPEN_TX_SLOPE_DB
OPEN_TX_SLOPE_DB = 1.0  # for each GHz
PATH_DB = -45.0
NOISE_DB = 0.6  # of one reading


def _notches(seed: int) -> list[tuple[float, float, float]]:
    rng = random.Random(seed)
    return [(4.4 + 0.6 * i + rng.uniform(-0.15, 0.15), rng.uniform(4, 14), rng.uniform(0.02, 0.06))
            for i in range(6)]


def _response(tag: int, freq_ghz: float) -> float:
    ripple = 1.5 * math.sin(freq_ghz * 5.0)
    dips = sum(depth / (1 + ((freq_ghz - centre) / width) ** 2)
               for centre, depth, width in _notches(tag))
    return PATH_DB + ripple - dips


def _ncc(a: list[float], b: list[float]) -> tuple[float, int]:
    pairs = [(x, y) for x, y in zip(a, b) if not math.isnan(x) and not math.isnan(y)]
    if not pairs:
        return 0.0, 0
    mean_a = sum(x for x, _ in pairs) / len(pairs)
    mean_b = sum(y for _, y in pairs) / len(pairs)
    cov = sum((x - mean_a) * (y - mean_b) for x, y in pairs)
    var = (sum((x - mean_a) ** 2 for x, _ in pairs) * sum((y - mean_b) ** 2 for _, y in pairs))
    return (cov / math.sqrt(var) if var > 0 else 0.0), len(pairs)


class DemoReader:
    """Has the same functions as a transport."""

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self.tag = 1  # tag in front of the antennas
        self._clock = clock
        self._rng = random.Random(1)
        self._input = b""
        self._output: list[str] = []
        self._rf = "off"
        self._ready_at = 0.0
        self._profiles: dict[int, tuple[str, int, int, list[float]]] = {}
        self._settings = {
            "start_hz": "4000000000", "stop_hz": "8000000000", "step_hz": "10000000",
            "verify_threshold": "0.95", "register_samples": "16",
            "register_sweeps": "3", "verify_samples": "16", "verify_sweeps": "1",
            "tx_target_dbm": "13.00", "rx_target_dbm": "-54.50", "tx_agc": "1",
            "tx_att_db": "10.0", "rx_agc": "1", "rx_att_db": "10.0", "language": "0",
            "identify_margin": "0.02", "privacy": "0", "min_usable_pct": "90",
            "rf_idle_minutes": "5", "brightness_pct": "80",
        }
        self._task = "none"
        self._result = "none"
        self._plan = ("TX", 0, 0, 0)  # output, start, step, total
        self._label = ""
        self._slot = 0
        self._values: list[float] = []
        self._sweeps: list[list[float]] = []  # finished sweeps of this task
        self._sweep_count = 1
        self._next_point = 0.0
        self._point_time = POINT_TIME_S

    # Transport

    def write(self, data: bytes) -> None:
        self._input += data
        *lines, self._input = self._input.split(b"\n")
        for line in lines:
            self._command(line.decode("ascii"))

    def read(self) -> bytes:
        self._advance()
        text = "".join(line + "\n" for line in self._output)
        self._output.clear()
        return text.encode("ascii")

    def close(self) -> None:
        self._output.clear()

    # Reader

    def _say(self, line: str) -> None:
        self._output.append(line)

    def _set_rf(self, state: str) -> None:
        self._rf = state
        self._say(f"*RF {state} none none")

    def _advance(self) -> None:
        now = self._clock()
        if self._rf == "powering" and now >= self._ready_at:
            self._set_rf("ready")
        while self._task != "none" and len(self._values) < self._plan[3] \
                and now >= self._next_point:
            self._next_point += self._point_time
            self._measure()

    def _measure(self) -> None:
        output, start, step, total = self._plan
        index = len(self._values)
        freq = start + index * step
        if output == "TX":
            key = "register_samples" if self._task == "register" else "verify_samples"
            noise = NOISE_DB / math.sqrt(int(self._settings[key]))
            tx = self._tx_level(freq / 1e9) + self._rng.gauss(0, 0.05)
            response = _response(self.tag, freq / 1e9) + self._rng.gauss(0, noise)
            levels = (tx, tx - 15.0, tx + response, response)
        else:
            response = math.nan
            levels = (math.nan,) * 4
        self._values.append(response)
        self._say(f"*POINT {index} {freq} {' '.join(map(format_level, levels))} 1 "
                  f"{len(self._sweeps) + 1}")
        if len(self._values) == total and self._task != "tone":
            self._sweeps.append(self._values)
            if len(self._sweeps) < self._sweep_count:
                self._values = []
            else:
                self._finish()

    def _tx_level(self, freq_ghz: float) -> float:
        if self._settings["tx_agc"] == "1":
            return float(self._settings["tx_target_dbm"])
        return OPEN_TX_DBM - float(self._settings["tx_att_db"]) \
            - OPEN_TX_SLOPE_DB * (freq_ghz - 4.0)

    def _finish(self) -> None:
        _, start, step, _ = self._plan
        average = [round(sum(values) / len(values), 2) for values in zip(*self._sweeps)]
        if self._task == "register":
            slot = next(i for i in range(SLOTS) if i not in self._profiles)
            self._profiles[slot] = (self._label, start, step, average)
            self._end("done", f" slot={slot}")
        elif self._task == "verify":
            score, compared = _ncc(self._profiles[self._slot][3], average)
            if compared * 100 < int(self._settings["min_usable_pct"]) * len(self._values):
                self._end("no_data")
            else:
                good = score >= float(self._settings["verify_threshold"])
                self._end("pass" if good else "fail", f" ncc={score:.4f} compared={compared}")
        elif self._task == "identify":
            self._identify(average)
        else:
            self._end("done")

    def _identify(self, average: list[float]) -> None:
        _, start, step, total = self._plan
        scores = sorted(((_ncc(values, average)[0], slot)
                         for slot, (_, first, spacing, values) in self._profiles.items()
                         if (first, spacing, len(values)) == (start, step, total)), reverse=True)
        if not scores:
            self._end("no_profiles")
            return
        best, slot = scores[0]
        second, second_slot = scores[1] if len(scores) > 1 else (0.0, -1)
        if best < float(self._settings["verify_threshold"]):
            result = "fail"
        elif second_slot >= 0 and best - second < float(self._settings["identify_margin"]):
            result = "ambiguous"
        else:
            result = "pass"
        self._end(result, f" slot={slot} ncc={best:.4f} second_slot={second_slot} "
                          f"second_ncc={second:.4f} compared={len(scores)} "
                          f"skipped={len(self._profiles) - len(scores)}")

    def _end(self, result: str, extra: str = "") -> None:
        task, self._task, self._result = self._task, "none", result
        self._say(f"*DONE {task} {result}{extra}")
        self._set_rf("ready")

    def _start(self, task: str, output: str, start: int, step: int, total: int,
               dwell_us: int = 0) -> None:
        if self._rf != "ready":
            self._say("ERR state")
            return
        self._task, self._result = task, "none"
        self._plan, self._values = (output, start, step, total), []
        self._sweeps = []
        key = {"register": "register_sweeps", "verify": "verify_sweeps",
               "identify": "verify_sweeps"}.get(task)
        self._sweep_count = int(self._settings[key]) if key else 1
        self._next_point = self._clock()
        self._point_time = POINT_TIME_S + (dwell_us / 1e6 if output != "TX" else 0.0)
        self._say("OK")
        self._set_rf("emitting")
        self._say(f"*START {task} {total} {start} {step} {output} {self._sweep_count}")

    def _command(self, line: str) -> None:
        self._advance()
        if not line:
            return
        name, _, rest = line.partition(" ")
        handler = getattr(self, f"_do_{name.lower()}", None)
        if handler is None:
            self._say("ERR unknown")
            return
        try:
            handler(rest)
        except ValueError:
            self._say("ERR arg")
        except KeyError:
            self._say("ERR data")  # there is no such profile

    def _do_hello(self, _: str) -> None:
        self._say(f"OK protocol=1 firmware=demo reader={READER_ID} simulated=1 "
                  f"point_us={POINT_TIME_S * 1e6:.0f} sample_ns=0")
        self._set_rf(self._rf)

    def _do_status(self, _: str) -> None:
        self._say(f"OK rf={self._rf} fault=none rail=none task={self._task} result={self._result} "
                  f"points={len(self._values)} total={self._plan[3]}")

    def _do_rf(self, rest: str) -> None:
        if rest == "ON" and self._rf == "off":
            self._say("OK")
            self._ready_at = self._clock() + POWER_UP_S
            self._set_rf("powering")
        elif rest == "OFF":
            self._say("OK")
            if self._task != "none":
                self._end("stopped")
            self._set_rf("off")
        elif rest == "CONFIRM":
            self._say("OK")
        elif rest == "ON":
            self._say("ERR state")
        else:
            self._say("ERR arg")

    def _do_stop(self, _: str) -> None:
        self._say("OK")
        if self._task != "none":
            self._end("stopped")

    def _do_sweep(self, rest: str) -> None:
        output, *numbers = rest.split()
        start, stop, step, dwell = map(int, numbers)
        if check_sweep(output, start, stop, step):
            raise ValueError
        self._start("sweep", output, start, step, (stop - start) // step + 1, dwell)

    def _do_tone(self, rest: str) -> None:
        output, freq = rest.split()
        low, high, grid = OUTPUT_LIMITS[output]
        if not low <= int(freq) <= high or int(freq) % grid:
            raise ValueError
        self._start("tone", output, int(freq), grid, 1)

    def _do_register(self, rest: str) -> None:
        if check_name(rest):
            raise ValueError
        self._label = rest
        self._start("register", "TX", *self._range())

    def _range(self) -> tuple[int, int, int]:
        start, stop, step = (int(self._settings[key])
                             for key in ("start_hz", "stop_hz", "step_hz"))
        return start, step, (stop - start) // step + 1

    def _do_verify(self, rest: str) -> None:
        _, start, step, values = self._profiles[int(rest)]
        self._slot = int(rest)
        self._start("verify", "TX", start, step, len(values))

    def _do_identify(self, _: str) -> None:
        self._start("identify", "TX", *self._range())

    def _do_profiles(self, _: str) -> None:
        self._say("OK")
        for slot, (name, start, step, values) in sorted(self._profiles.items()):
            self._say(f"*PROFILE {slot} {len(values)} {start} {step} this {name}")
        self._say("*END")

    def _do_profile(self, rest: str) -> None:
        _, start, step, values = self._profiles[int(rest)]
        self._say("OK")
        for index, value in enumerate(values):
            self._say(f"*DATA {index} {start + index * step} {format_level(value)}")
        self._say("*END")

    def _do_delete(self, rest: str) -> None:
        if self._task != "none":
            self._say("ERR state")
            return
        del self._profiles[int(rest)]
        self._say("OK")

    def _do_get(self, _: str) -> None:
        self._say("OK " + " ".join(f"{key}={value}" for key, value in self._settings.items()))

    def _do_set(self, rest: str) -> None:
        words = rest.split()
        if self._task != "none":
            self._say("ERR state")
            return
        new = {**self._settings, **dict(zip(words[::2], words[1::2], strict=True))}
        start, stop, step = (int(new[key]) for key in ("start_hz", "stop_hz", "step_hz"))
        if new.keys() != self._settings.keys() or check_sweep("TX", start, stop, step) \
                or not 0 <= float(new["verify_threshold"]) <= 1 \
                or not 0 <= float(new["identify_margin"]) <= 1 \
                or any(new[key] not in ("0", "1") for key in SWITCHES) \
                or not -20 <= float(new["tx_target_dbm"]) <= 13 \
                or not -55 <= float(new["rx_target_dbm"]) <= -5 \
                or not 6.5 <= float(new["tx_att_db"]) <= 31.5 \
                or not 0 <= float(new["rx_att_db"]) <= 63 \
                or not 50 <= int(new["min_usable_pct"]) <= 100 \
                or not 0 <= int(new["rf_idle_minutes"]) <= 60 \
                or not 5 <= int(new["brightness_pct"]) <= 100 \
                or not 1 <= int(new["register_sweeps"]) <= 10 \
                or not 1 <= int(new["verify_sweeps"]) <= 10 \
                or not 1 <= int(new["register_samples"]) <= 1024 \
                or not 1 <= int(new["verify_samples"]) <= 1024:
            raise ValueError
        self._settings = new
        self._say("OK")
