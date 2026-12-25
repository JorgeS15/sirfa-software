# User guide

## Connect

1. Plug in the USB cable of the reader and choose its serial port. The list is refreshed each time it opens. The port of the reader says "SIRFA reader", and the program chooses it if it was plugged in before the program started or the list was opened.
2. Press **Connect**. The bar at the top shows the state of the RF chain and the firmware version.
3. Press **RF on** and wait for "RF ready". The measurements stay disabled until then. "RF ready" does not transmit: the reader only transmits during a measurement or a single frequency.

**Demo reader** is part of this program and needs no board. Its responses are invented. Its images say "SIMULATED DATA" and its CSV files have `simulated=1`.

**STOP** ends any measurement. The program also sends it when you disconnect or close the window.

If the RF chain fails, the bar shows the reason and **Clear fault**. Correct the cause before you press it.

## Tags

| Button | What it does |
|---|---|
| Register tag | Measures the tag and stores its profile in the reader, with the name written above |
| Identify tag | Measures the tag and compares it with every profile of the reader |
| Read tag without saving | One sweep with the range of the page Manual control |
| Verify against this profile | Measures the tag and compares it with the profile chosen in the list |
| Show | Draws the profile chosen |
| Delete | Deletes the profile from the reader |
| Export all tags | Copies the memory of the reader to a new folder: one CSV file and one PNG image for each tag, with the slot number in the name |

Results:

| Result | Meaning |
|---|---|
| PASS | The NCC reached the value in the settings |
| FAIL | It did not. Identify also gives the closest profile |
| Two profiles are too similar | The two best profiles are closer to each other than the margin in the settings |
| Too many points without a usable reading | The level was out of range, or the synthesizer did not lock, at more points than the settings allow |
| No profile has the range and step of Register | Identify only compares profiles made with the present range |

The NCC is the correlation between the two responses, from -1 to 1.

## Manual control

**Linear sweep** goes from the start to the stop frequency with the step chosen, up to 2001 points. **Single frequency** stays on until STOP.

The output TX goes to the antenna, and the reader measures the levels. The outputs RF8, RF16 and RF32 have no detector: the signal comes out, but there is no graph. For them you choose the time at each point.

## Reader settings

The table has every setting of the reader. Change the values and press **Apply changes**: the reader keeps them. The expected times below use the values in the table, also before you apply them.

With a level control (AGC) on, the table shows its target level. With it off, it shows the fixed attenuation.

**Privacy** hides the graph on the display of the reader. This program still shows it.

## Log

Every line exchanged with the reader, with the time. `>` goes to the reader and `<` comes from it. The points are hidden unless you check **Show the points**.

You can write a command and press **Send**. The commands are in [`docs/protocol.md` of sirfa-firmware](https://github.com/JorgeS15/sirfa-firmware/blob/main/docs/protocol.md). A refusal appears only in the log.

**Save log** writes a text file. Save it when something fails, because it has what is needed to find out why.

## Graph and files

X is the frequency and Y is the magnitude. The tag response is the received level minus the level at the TX antenna, in dB. It includes the gain of the receiver and the antennas and is not calibrated, so only the shape and the differences between traces have a meaning. The list above the graph also has the levels at the TX antenna and at the receiver.

Points without a usable reading are gaps in the line. Up to 8 traces are visible. The check box of a trace hides it, and a double-click renames it.

- **Export image**: the visible traces, in PNG, SVG or PDF.
- **Export CSV**: the trace chosen, with all the points received and the flags of the firmware.
- **Open CSV**: shows exported files again, without the reader.

The files are not encrypted.

## When a board does not connect

| Message | What to check |
|---|---|
| The port is not in the list | The cable, and the ports in the Device Manager of Windows |
| Could not connect: ... access is denied | Another program has the port open |
| The reader did not answer to 'HELLO' | The port belongs to another device, or the firmware is not running |
| This device does not speak the SIRFA protocol | The port belongs to another device |
| The reader speaks protocol ... | The firmware and this program have versions that do not match |
| The reader was disconnected | The cable, or the board started again. Press **Connect** once more |

The page Log keeps what was received, also after the connection fails.
