"""Starts the program."""

import argparse
import sys

from PySide6.QtWidgets import QApplication

from sirfa_software import __version__
from sirfa_software.window import MainWindow


def main() -> int:
    parser = argparse.ArgumentParser(prog="sirfa-software", description=__doc__)
    parser.add_argument("--version", action="version", version=__version__)
    parser.add_argument("--simulator", nargs="+", metavar="WORD", default=[],
                        help="program that speaks the protocol, for example: sirfa-sim.exe serve")
    options = parser.parse_args()
    app = QApplication(sys.argv[:1])
    window = MainWindow(options.simulator)
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
