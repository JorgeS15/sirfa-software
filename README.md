# sirfa-software

PC software for the SIRFA reader (System of Interrogation via RF for Authentication). It talks to the STM32 of the reader over a serial port, sends commands, reads tags and exports their responses.

The reader side is in [sirfa-firmware](https://github.com/JorgeS15/sirfa-firmware), which also defines the serial protocol.

## Run on Windows

You need Python 3.11 or later.

```
py -m venv .venv
.venv\Scripts\activate
pip install -e .
python -m sirfa_software
```

Each run of the tests on GitHub also builds `SIRFA.exe`, which does not need Python. It is under Actions, in the artifact `SIRFA-windows`.

## Use

1. Choose the serial port of the reader and press **Connect**. Without a board, choose **Demo reader**.
2. Press **RF on** and wait for "RF ready".
3. Register, identify, verify or read a tag, or use the manual control. **Identify tag** finds the tag among all the profiles of the reader. **Verify** compares it with the profile chosen in the list.
4. Press **Export image** (PNG, SVG or PDF) or **Export CSV**.

**Export all tags** copies the memory of the reader to a new folder of the PC: one CSV file and one PNG image for each tag, with the slot number in the name. **Open CSV** shows them again, without the reader. The files are not encrypted.

**STOP** ends any measurement. The program also sends it when you disconnect or close the window during a measurement.

## What the graph shows

X is the frequency and Y is the magnitude. The tag response is the received level minus the level at the TX antenna, in dB. It includes the gain of the receiver and the antennas and is not calibrated, so only the shape and the differences between traces have a meaning.

Points without a usable reading are gaps in the line. The CSV file keeps all the points received, with the flags of the firmware.

The demo reader invents its responses. Its images say "SIMULATED DATA" and its CSV files have `simulated=1`.

## Develop

```
pip install -e .[dev]
python -m pytest
```

To use the simulated reader of sirfa-firmware instead of a board:

```
python -m sirfa_software --simulator path\to\sirfa-sim.exe serve
```

`tests/test_simulator.py` holds the same conversation with `sirfa-sim`. It runs only if the environment variable `SIRFA_SIM` has the path of that program.

| File in `src/sirfa_software` | Content |
|---|---|
| `protocol.py` | Lines of the serial protocol |
| `transport.py` | Serial port and simulator program |
| `client.py`, `session.py` | Conversation with the reader, without blocking |
| `trace.py` | One response and its CSV file |
| `export.py` | Export of all the tags |
| `plot.py` | Graph, for the window and the exported images |
| `window.py` | Main window |
| `demo.py` | Demo reader |
