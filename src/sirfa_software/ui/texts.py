"""Words of the protocol, as the user reads them. A word of a newer firmware that
is not here shows as it is."""

from __future__ import annotations

from ..reader.protocol import DoneEvent, ProfileInfo

RESULTS = {
    "done": "Finished",
    "pass": "PASS",
    "fail": "FAIL",
    "no_data": "No result: too many points without a usable reading",
    "stopped": "Stopped",
    "rf_fault": "The RF chain failed during the measurement",
    "lock_lost": "The synthesizer lost its lock",
    "ambiguous": "No result: two profiles are too similar to this tag",
    "no_profiles": "No profile of the reader has the range and step of Register",
    "not_saved": "Measured, but not saved: the memory is full or failed",
}
RESULT_STYLE = {
    "pass": "background: #006c10; color: white;",
    "fail": "background: #dc3c3d; color: white;",
}
FAULTS = {
    "supply": "no power supply for the RF chain",
    "rail": "a supply rail did not start",
    "lock": "the synthesizer did not lock",
}


def rf_state(state: str, fault: str, rail: str) -> str:
    text = f"RF {state}"
    if state == "fault":
        text += f": {FAULTS.get(fault, fault)}"
        if rail != "none":
            text += f" ({rail})"
    return text


def measurement_result(done: DoneEvent, match: ProfileInfo | None, missing: int) -> str:
    """`match` is the profile found by Identify, and `missing` the number of points
    that did not reach the PC."""
    fields = done.fields
    identify = done.task == "identify"
    text = RESULTS.get(done.result, done.result)
    if identify and "slot" in fields:
        name = match.name if match is not None else f"slot {fields['slot']}"
        text += f": {name}" if done.result == "pass" else f": the closest is {name}"

    details = []
    if "ncc" in fields:
        details.append(f"NCC {fields['ncc']}")
    if fields.get("second_slot", "-1") != "-1":
        details.append(f"second {fields.get('second_ncc', '?')}")
    if "compared" in fields:
        # Identify counts profiles, and Verify counts points.
        details.append(f"{fields['compared']} {'profiles compared' if identify else 'points'}")
    if details:
        text += f"  ({', '.join(details)})"

    if fields.get("skipped", "0") != "0":
        text += f"  |  {fields['skipped']} not compared (other range, or damaged)"
    # After Register the points come from the memory of the reader.
    if missing and done.result != "stopped" and done.task != "register":
        text += f"  |  {missing} points did not reach the PC"
    return text
