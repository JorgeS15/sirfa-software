"""The same conversation with the simulated reader of sirfa-firmware. It runs
only if SIRFA_SIM has the path of the sirfa-sim program."""

import os
import time

import pytest

from sirfa_software.reader.session import Session
from sirfa_software.reader.transport import ProcessTransport

pytestmark = pytest.mark.skipif("SIRFA_SIM" not in os.environ, reason="SIRFA_SIM is not set")


def test_firmware_simulator():
    changes = []
    session = Session(ProcessTransport([os.environ["SIRFA_SIM"], "serve"]), changes.append)

    def wait(condition):
        end = time.monotonic() + 20
        while not condition():
            assert time.monotonic() < end, "timeout"
            session.client.poll()
            time.sleep(0.002)

    try:
        wait(lambda: "profiles" in changes)
        assert session.simulated and session.rf == "off"
        session.command("RF ON")
        wait(lambda: session.rf == "ready")

        session.measure("REGISTER Tag 1", "Tag 1")
        wait(lambda: session.profiles)
        assert session.done.result == "done"
        measured, info = session.trace, session.profiles[0]
        assert (measured.missing, info.name, info.points) == (0, "Tag 1", measured.total)

        stored = []
        session.fetch_profile(info, stored.append)
        session.measure(f"VERIFY {info.slot}", "Verify")
        wait(lambda: session.done is not None and session.done.task == "verify")
        assert session.done.result == "pass" and "ncc" in session.done.fields
        assert stored[0].series("response_db") == measured.series("response_db")

        session.measure("SWEEP RF16 8000000000 9000000000 100000000 0", "RF16")
        wait(lambda: session.done is not None and session.done.task == "sweep")
        assert len(session.trace.points) == 11 and not session.trace.has("response_db")

        settings = {}
        session.command("GET", lambda answer: settings.update(answer.fields))
        wait(lambda: settings)
        if "tx_agc" in settings:  # firmware 0.6
            session.command("SET tx_agc 0 tx_att_db 20.5")
            session.command("SET rx_agc 0 rx_att_db 5")
            session.command("SET language 1")
            session.measure("SWEEP TX 4000000000 8000000000 100000000 0", "Fixed")
            wait(lambda: session.trace.name == "Fixed" and session.task == "none")
            fixed = [point.tx_dbm for point in session.trace.points.values()]
            assert max(fixed) - min(fixed) > 1  # the level follows the frequency
            session.command("SET tx_agc 1 rx_agc 1")

        if "identify_margin" in settings:  # firmware 0.7
            session.command("SET privacy 1")
            session.measure("IDENTIFY", "Identify")
            wait(lambda: session.done is not None and session.done.task == "identify")
            assert session.done.result == "pass"
            assert session.matched_profile() == info
            assert session.trace.has("response_db")  # privacy is only for the display
            session.measure("REGISTER Same tag", "Same tag")
            wait(lambda: len(session.profiles) == 2)
            session.measure("IDENTIFY", "Identify")
            wait(lambda: session.done is not None and session.done.task == "identify")
            assert session.done.result == "ambiguous"

        session.command("SET verify_samples 64")
        session.command("SET start_hz 5000000000 stop_hz 6000000000")
        session.measure("TONE TX 6000000000", "Tone")
        wait(lambda: session.task == "tone" and session.trace.points)
        session.stop()
        wait(lambda: session.task == "none")
        assert session.done.result == "stopped"
        assert "error" not in changes
    finally:
        session.client.close(stop=True)
