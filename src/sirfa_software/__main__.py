"""Starts the program."""

import argparse
import sys
import traceback

from PySide6.QtWidgets import QApplication, QMessageBox

from sirfa_software import __version__
from sirfa_software.ui.main_window import MainWindow


def show_failures() -> None:
    """The .exe has no console, so an error of the program would go unseen."""
    seen = set()

    def hook(kind, error, trace) -> None:
        text = "".join(traceback.format_exception(kind, error, trace))
        if sys.stderr is not None:
            sys.stderr.write(text)
        if text not in seen:  # a timer could repeat it for ever
            seen.add(text)
            QMessageBox.critical(None, "SIRFA reader", f"Error in the program:\n\n{text}")

    sys.excepthook = hook


def main() -> int:
    parser = argparse.ArgumentParser(prog="sirfa-software", description=__doc__)
    parser.add_argument("--version", action="version", version=__version__)
    parser.add_argument("--simulator", nargs="+", metavar="WORD", default=[],
                        help="program that speaks the protocol, for example: sirfa-sim.exe serve")
    options = parser.parse_args()
    app = QApplication(sys.argv[:1])
    show_failures()
    window = MainWindow(options.simulator)
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
