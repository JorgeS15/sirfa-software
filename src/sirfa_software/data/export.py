"""Copies every profile of the reader to a folder of the PC."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from ..reader.protocol import ProfileInfo
from ..reader.session import Session
from .plot import COLORS, save_image
from .trace import Trace, safe_name


class TagExport:
    """One CSV file and one PNG image for each tag. It reads one profile at a
    time and calls `progress` before each one and at the end."""

    def __init__(self, session: Session, folder: Path, progress: Callable[[], None]) -> None:
        self.folder = folder
        self.total = len(session.profiles)
        self.done = 0
        self.saved = 0
        self.errors: list[str] = []
        self.cancelled = False
        self._session = session
        self._profiles = list(session.profiles)
        self._progress = progress

    @property
    def finished(self) -> bool:
        return self.done == self.total

    def start(self) -> None:
        self._next()

    def _next(self) -> None:
        if self.cancelled:
            return
        self._progress()
        if not self.finished:
            info = self._profiles[self.done]
            self._session.fetch_profile(info, lambda trace: self._received(info, trace),
                                        lambda reason: self._ended(info, reason))

    def _received(self, info: ProfileInfo, trace: Trace) -> None:
        if self.cancelled:
            return
        if trace.missing:
            self._ended(info, f"{trace.missing} points did not arrive")
            return
        # The slot keeps apart two tags with the same name.
        path = self.folder / safe_name(f"{info.slot:05d} {info.name}")
        try:
            trace.save_csv(f"{path}.csv")
            save_image(f"{path}.png", [(trace, COLORS[0])], "response_db")
        except OSError as error:
            self._ended(info, str(error))
        else:
            self._ended(info)

    def _ended(self, info: ProfileInfo, error: str = "") -> None:
        if error:
            self.errors.append(f"{info.slot}: {info.name} ({error})")
        else:
            self.saved += 1
        self.done += 1
        self._next()
