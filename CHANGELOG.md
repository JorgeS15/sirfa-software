# Changelog

## [0.8.2] - 2026-12-25

### Changed
- The demo reader has all the settings and limits of the firmware, with the points needed for a result, the time to turn the RF chain off and the brightness of the display.
- Without level control, the TX power of the demo reader follows the RF budget: 19.5 dBm at 4 GHz without attenuation, 1 dB less for each GHz.

## [0.8.1] - 2026-12-25

### Added
- The program recognises the port of the reader by the USB numbers of firmware 0.8.0.

## [0.8.0] - 2026-12-25

### Added
- Page Log: commands written by hand and **Save log**, for the first tests of a board. The lines have the time.
- The list of ports is refreshed when it opens, and the port of the reader is chosen when its USB numbers are known.
- A failure of the program shows its details in a message.
- User guide and description of the code, in `docs/`.
- Test of the serial port, with a pseudo terminal in place of the cable.

### Changed
- The code is split into `reader/` (conversation), `data/` (traces, files and graph) and `ui/` (one file for each page).

### Fixed
- A line or an answer left over from an earlier connection no longer stops the program from connecting.

## [0.7.1] - 2026-12-25

### Changed
- The demo reader has the RX level (-54.5 dBm) and the TX attenuation limits (6.5 to 31.5 dB) of firmware 0.7.1.

## [0.7.0] - 2026-12-25

### Added
- Identify tag, of firmware 0.7: compares the tag with every profile of the reader, names the one found and draws its profile. Verifying against one profile is still possible.
- Setting of the privacy mode, which hides the graph on the reader display.

## [0.6.0] - 2026-12-25

### Added
- Settings of firmware 0.6: TX and RX level control on or off, with the level or the attenuation in force, and the language of the reader display.

## [0.5.0] - 2026-12-25

### Added
- Expected time of Register, Verify and the manual sweep, updated while the values change. It uses the times that the reader gives, and older firmware shows none.

## [0.4.0] - 2026-12-25

### Added
- Verify with several sweeps, of firmware 0.4: the trace is their average, made with the rule of the firmware.

### Changed
- The reader settings have clear names with units, including the sweeps averaged and the readings per point. The demo reader has these settings too.

## [0.3.0] - 2026-12-25

### Added
- Register with several sweeps, of firmware 0.3: the window shows the running sweep, and the final trace is the average stored in the reader.
- Damaged profiles appear in the list and can be deleted.

## [0.2.0] - 2026-12-25

### Added
- Export of all the tags in the memory of the reader to a folder of the PC, with one CSV file and one PNG image for each tag.

## [0.1.0] - 2026-12-25

### Added
- Connection to the reader over a serial port, with a log of the conversation.
- Register, verify, show and delete tags, manual sweep, single frequency, RF on and off, and STOP.
- Graph of magnitude against frequency, with several traces, updated during the measurement.
- Export of the graph as PNG, SVG or PDF, and of each trace as CSV. The CSV files can be opened again.
- Editing of the reader settings.
- Demo reader, to try the program without a board. Its graphs and files are marked as simulated.
