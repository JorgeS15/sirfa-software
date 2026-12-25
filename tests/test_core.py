import math
import tomllib
from pathlib import Path

import pytest

from sirfa_software import __version__
from sirfa_software.data.trace import Trace, TraceFileError
from sirfa_software.reader import protocol
from sirfa_software.reader.client import ANSWER_TIMEOUT_S, Client
from sirfa_software.reader.demo import DemoReader
from sirfa_software.reader.session import Session
from sirfa_software.reader.transport import TransportError


class Clock:
    now = 0.0

    def __call__(self):
        return self.now


class Wire:
    """Transport whose input is written by the test."""

    def __init__(self):
        self.incoming, self.sent, self.closed = b"", b"", False

    def read(self):
        data, self.incoming = self.incoming, b""
        return data

    def write(self, data):
        self.sent += data

    def close(self):
        self.closed = True


class Bench:
    """Session with the demo reader, on a virtual clock."""

    def __init__(self):
        self.clock = Clock()
        self.reader = DemoReader(self.clock)
        self.changes = []
        self.session = Session(self.reader, self.changes.append)
        self.run(0.1)

    def run(self, seconds):
        for _ in range(int(seconds / 0.05) + 1):
            self.clock.now += 0.05
            self.session.client.poll()

    def rf_on(self):
        self.session.command("RF ON")
        self.run(0.5)
        assert self.session.rf == "ready"


def test_lines():
    point = protocol.parse_line("*POINT 3 4030000000 13.01 -2.00 -31.50 -44.51 1\r\n")
    assert point == protocol.PointEvent(3, 4030000000, 13.01, -2.0, -31.5, -44.51, 1)
    profile = protocol.parse_line("*PROFILE 2 401 4000000000 10000000 this My tag 7")
    assert (profile.slot, profile.name) == (2, "My tag 7")
    assert math.isnan(protocol.parse_line("*DATA 0 4000000000 nan").response_db)
    assert protocol.parse_line("*NEWS from a newer firmware") is None
    assert protocol.parse_line("ERR state").error == "state"
    with pytest.raises(protocol.ProtocolError):
        protocol.parse_line("*POINT 3 40300")


def test_fields_of_firmware_0_3():
    assert protocol.parse_line("*START register 401 4000000000 10000000 TX 3").sweeps == 3
    assert protocol.parse_line("*START register 401 4000000000 10000000 TX").sweeps == 1
    assert protocol.parse_line("*POINT 0 4000000000 nan nan nan nan 2 3").sweep == 3
    assert protocol.parse_line("*DAMAGED 12") == protocol.DamagedProfile(12)


def test_register_shows_the_stored_average():
    wire, changes = Wire(), []
    session = Session(wire, changes.append)
    wire.incoming = b"OK protocol=1\n"
    session.client.poll()
    wire.incoming = b"OK rf=ready\n"
    session.client.poll()
    wire.incoming = b"OK slots=16000\n*DAMAGED 4\n*END\n"
    session.client.poll()
    assert [profile.slot for profile in session.damaged] == [4]
    wire.incoming = (b"*START register 2 4000000000 10000000 TX 2\n"
                     b"*POINT 0 4000000000 13 0 -30 -43.00 1 1\n"
                     b"*POINT 1 4010000000 13 0 -30 -43.00 1 1\n"
                     b"*POINT 0 4000000000 13 0 -32 -45.00 1 2\n")
    session.client.poll()
    assert len(session.trace.points) == 1 and "sweep" in changes
    wire.incoming = b"*DONE register done slot=9\n"
    session.client.poll()
    assert wire.sent.endswith(b"PROFILE 9\n")
    wire.incoming = b"OK slot=9\n*DATA 0 4000000000 -44.00\n*DATA 1 4010000000 -43.50\n*END\n"
    session.client.poll()
    assert session.trace.series("response_db")[1] == [-44.0, -43.5]
    assert changes[-1] == "stored"


def test_expected_time():
    timing = protocol.Timing.from_fields({"point_us": "3300", "sample_ns": "2000"})
    assert timing.seconds(401, sweeps=3, samples=16) == pytest.approx(4.0084, abs=1e-3)
    assert timing.seconds(101, dwell_us=6700) == pytest.approx(1.01)
    assert protocol.Timing.from_fields({}) is None
    assert protocol.format_time(4.0084) == "about 4.0 s"
    assert protocol.format_time(59.7) == "about 1 min 0 s"


def test_sweep_limits():
    assert protocol.check_sweep("TX", 4 * 10**9, 8 * 10**9, 2 * 10**6) == ""
    assert "4001 points" in protocol.check_sweep("TX", 4 * 10**9, 8 * 10**9, 10**6)
    assert protocol.check_sweep("TX", 3 * 10**9, 8 * 10**9, 10**7)
    assert protocol.check_sweep("RF32", 16 * 10**9, 17 * 10**9, 10**4)


def test_answers_keep_their_order_and_events_come_between():
    wire, events, seen = Wire(), [], []
    client = Client(wire, events.append)
    client.send("PROFILE 1", on_list=lambda rows: seen.append(("list", len(rows))))
    client.send("TONE TX 1", lambda answer: seen.append(("tone", answer.ok)))
    assert wire.sent == b"PROFILE 1\n"  # one command at a time
    wire.incoming = b"*RF ready none none\nOK\n*DATA 0 4000000000 -4"
    client.poll()
    wire.incoming = b"5.00\n*RF off none none\n*DATA 1 4010000000 nan\n*END\n"
    client.poll()
    assert wire.sent.endswith(b"TONE TX 1\n")
    wire.incoming = b"ERR arg\n"
    client.poll()
    assert seen == [("list", 2), ("tone", False)]
    assert [event.state for event in events] == ["ready", "off"]


def test_stop_passes_in_front():
    wire, lists, late = Wire(), [], []
    client = Client(wire, lambda event: None)
    client.send("PROFILE 0", on_list=lists.append)
    client.send("VERIFY 0", late.append)
    wire.incoming = b"OK slot=0\n*DATA 0 4000000000 -45.00\n"
    client.poll()
    client.send("STOP")
    assert wire.sent == b"PROFILE 0\nSTOP\n"
    wire.incoming = b"OK\n*DATA 1 4010000000 -45.00\n*END\n"
    client.poll()
    assert (lists, late) == ([], []) and b"VERIFY" not in wire.sent


def test_close_can_stop_the_reader():
    wire = Wire()
    client = Client(wire, lambda event: None)
    client.close(stop=True)
    assert wire.sent == b"STOP\n" and wire.closed


def test_silence_is_an_error():
    clock = Clock()
    client = Client(Wire(), lambda event: None, clock=clock)
    client.send("HELLO")
    client.poll()
    clock.now = ANSWER_TIMEOUT_S + 0.1
    with pytest.raises(TransportError):
        client.poll()


def test_old_answers_are_ignored_when_connecting():
    wire, changes = Wire(), []
    session = Session(wire, changes.append)
    assert wire.sent == b"\nHELLO\n"
    # The end of a point, and the answers to what another program had sent.
    wire.incoming = b"00 -45.00 1 1\nERR unknown\nOK\nOK protocol=1 firmware=0.7.1\n"
    session.client.poll()
    assert session.ready and session.firmware == "0.7.1" and changes == ["hello"]
    assert wire.sent == b"\nHELLO\nSTATUS\n"


def test_commands_written_by_hand():
    bench = Bench()
    session = bench.session
    bench.rf_on()
    session.raw("REGISTER By hand")
    bench.run(5)
    assert [info.name for info in session.profiles] == ["By hand"]
    for command in ("PROFILE 0", "PROFILES", "NONSENSE", "DELETE 0"):
        session.raw(command)
    bench.run(0.2)
    assert session.profiles == [] and "error" not in bench.changes
    session.raw("TONE TX 6000000000")
    bench.run(0.2)
    session.raw("STOP")
    bench.run(0.2)
    assert session.task == "none" and session.done.result == "stopped"


def test_wrong_protocol_version_is_refused():
    wire, changes = Wire(), []
    session = Session(wire, changes.append)
    wire.incoming = b"OK protocol=2 firmware=9.0\n"
    session.client.poll()
    assert changes == ["error"] and not session.ready


def test_register_verify_and_read_back():
    bench = Bench()
    session = bench.session
    assert session.simulated
    bench.rf_on()
    session.measure("REGISTER Tag A", "Tag A")
    bench.run(5)
    assert session.sweeps == session.sweep == 3
    assert session.done.result == "done" and session.trace.usable == 401
    assert [info.name for info in session.profiles] == ["Tag A"]

    stored = []
    session.fetch_profile(session.profiles[0], stored.append)
    bench.run(0.1)
    _, kept = stored[0].series("response_db")
    _, measured = session.trace.series("response_db")
    assert kept == measured

    session.measure("VERIFY 0", "Verify")
    bench.run(3)
    assert session.done.result == "pass"
    bench.reader.tag = 2
    session.measure("VERIFY 0", "Verify")
    bench.run(3)
    assert session.done.result == "fail"


def test_refused_profile_reaches_the_caller():
    bench = Bench()
    info, reasons = protocol.ProfileInfo(7, 1, 4 * 10**9, 10**7, "this", "Gone"), []
    bench.session.fetch_profile(info, lambda trace: None, reasons.append)
    bench.run(0.1)
    assert len(reasons) == 1 and "error" not in bench.changes


def test_identify_finds_the_tag_among_all():
    bench = Bench()
    bench.rf_on()
    bench.session.command("SET register_sweeps 1")
    for tag in (1, 2, 3):
        bench.reader.tag = tag
        bench.session.measure(f"REGISTER Tag {tag}", "")
        bench.run(2)
    bench.reader.tag = 2
    bench.session.measure("IDENTIFY", "")
    bench.run(2)
    done = bench.session.done
    assert (done.result, done.fields["slot"], done.fields["skipped"]) == ("pass", "1", "0")
    assert float(done.fields["second_ncc"]) < float(done.fields["ncc"])
    assert bench.session.matched_profile().name == "Tag 2"

    bench.reader.tag = 9
    bench.session.measure("IDENTIFY", "")
    bench.run(2)
    assert bench.session.done.result == "fail"

    bench.reader.tag = 2
    bench.session.measure("REGISTER Tag 2 again", "")
    bench.run(2)
    bench.session.measure("IDENTIFY", "")
    bench.run(2)
    assert bench.session.done.result == "ambiguous"
    bench.session.command("SET step_hz 20000000")
    bench.session.measure("IDENTIFY", "")
    bench.run(2)
    assert bench.session.done.result == "no_profiles"
    assert bench.session.matched_profile() is None


def test_stop_keeps_the_points_measured():
    bench = Bench()
    bench.rf_on()
    bench.session.measure("SWEEP TX 4000000000 8000000000 2000000 0", "Sweep")
    bench.run(1)
    bench.session.command("STOP")
    bench.run(0.1)
    trace = bench.session.trace
    assert trace.result == "stopped" and 0 < len(trace.points) < trace.total == 2001


def test_demo_without_level_control():
    bench = Bench()
    bench.rf_on()
    bench.session.command("SET tx_agc 0 tx_att_db 20")
    bench.session.measure("SWEEP TX 4000000000 8000000000 100000000 0", "S")
    bench.run(1)
    levels = bench.session.trace.series("tx_dbm")[1]
    assert levels[0] == pytest.approx(-0.5, abs=0.5) and levels[-1] == pytest.approx(-4.5, abs=0.5)


@pytest.mark.parametrize("change", ["min_usable_pct 49", "rf_idle_minutes 61", "brightness_pct 4"])
def test_demo_has_the_limits_of_the_firmware(change):
    bench = Bench()
    bench.session.command(f"SET {change}")
    bench.run(0.1)
    assert "out of range" in bench.session.error


def test_refused_command_is_reported():
    bench = Bench()
    bench.session.measure("VERIFY 5", "Verify")
    bench.run(0.1)
    assert "error" in bench.changes and "VERIFY 5" in bench.session.error


def test_outputs_without_detector_have_no_levels():
    bench = Bench()
    bench.rf_on()
    bench.session.measure("SWEEP RF16 8000000000 9000000000 100000000 0", "Sweep")
    bench.run(1)
    assert len(bench.session.trace.points) == 11
    assert not bench.session.trace.has("response_db")


def make_trace():
    trace = Trace("Tag=A", "sweep", "TX", 4, 4 * 10**9, 10**7, simulated=True)
    trace.add(protocol.PointEvent(0, 4_000_000_000, 13.0, -2.0, -30.0, -43.0, 1))
    trace.add(protocol.PointEvent(1, 4_010_000_000, 13.0, -2.0, -70.0, -83.0, 0x11))
    trace.add(protocol.PointEvent(3, 4_030_000_000, 13.0, -2.0, -31.0, -44.0, 1))
    return trace


def test_lost_and_out_of_range_points_are_gaps():
    trace = make_trace()
    freqs, values = trace.series("response_db")
    assert freqs == [4.0, 4.01, 4.02, 4.03]
    assert values[0] == -43.0 and values[3] == -44.0
    assert math.isnan(values[1]) and math.isnan(values[2])
    assert (trace.missing, trace.usable) == (1, 2)


def test_average_follows_the_firmware():
    def point(index, response, flags=1):
        return protocol.PointEvent(index, 4 * 10**9 + index * 10**7, 13.0, 0.0, -30.0,
                                   response, flags)

    trace = Trace("T", total=3, start_hz=4 * 10**9, step_hz=10**7)
    trace.average([{0: point(0, -40.0), 1: point(1, -40.0)},
                   {0: point(0, -41.0), 1: point(1, -90.0, 0x11)}], 2)
    values = trace.series("response_db")[1]
    assert values[0] == -40.5
    assert math.isnan(values[1])  # usable in only half of the sweeps
    assert trace.missing == 1


def test_verify_with_several_sweeps_shows_the_average():
    bench = Bench()
    bench.rf_on()
    bench.session.command("SET verify_sweeps 4 register_sweeps 1")
    bench.session.measure("REGISTER A", "A")
    bench.run(3)
    bench.session.measure("VERIFY 0", "V")
    bench.run(7)
    session = bench.session
    assert (session.sweep, session.done.result, session.trace.usable) == (4, "pass", 401)
    assert len(session._finished) == 3


def test_csv_round_trip(tmp_path):
    trace = make_trace()
    trace.save_csv(tmp_path / "a.csv")
    assert Trace.load_csv(tmp_path / "a.csv") == trace


@pytest.mark.parametrize("text", ["", "a,b\n1,2\n", "# SIRFA trace\n# total=x\n"])
def test_other_csv_files_are_refused(tmp_path, text):
    (tmp_path / "b.csv").write_text(text)
    with pytest.raises(TraceFileError):
        Trace.load_csv(tmp_path / "b.csv")


def test_version_is_the_same_everywhere():
    root = Path(__file__).parents[1]
    project = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))
    assert project["project"]["version"] == __version__
    assert f"## [{__version__}]" in (root / "CHANGELOG.md").read_text(encoding="utf-8")
