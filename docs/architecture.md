# Description of the code

```
ui/  ->  data/  ->  reader/
```

| Folder in `src/sirfa_software` | Content |
|---|---|
| `reader/` | Conversation with the reader |
| `data/` | Responses of the tags: traces, files and graph |
| `ui/` | The window, the only part that needs Qt |

One arrow goes the other way: `reader/session.py` builds the traces of `data/trace.py`.

## Files

| File | Content |
|---|---|
| `__main__.py` | Start of the program and its options |
| `reader/protocol.py` | Lines of the serial protocol, limits of a sweep and expected times |
| `reader/transport.py` | Serial port and simulator program: bytes in and out |
| `reader/client.py` | Order of the commands, their answers, lists and time limits |
| `reader/session.py` | State of one connection. Turns events into traces |
| `reader/demo.py` | Demo reader, used like a transport |
| `data/trace.py` | One response, its CSV file and the average of several sweeps |
| `data/export.py` | Export of all the tags |
| `data/plot.py` | Drawing, for the window and for the exported images |
| `ui/main_window.py` | Owns the session and joins the pages to it |
| `ui/connection_bar.py` | Port, RF chain and STOP |
| `ui/tags_page.py`, `manual_page.py`, `settings_page.py`, `log_page.py` | One page each |
| `ui/graph_panel.py` | Graph, result and list of traces |
| `ui/texts.py` | Words of the protocol as the user reads them |
| `ui/widgets.py` | Small helpers |

## The way of a command

1. A page checks the values and sends a signal, for example `TagsPage.register_requested`. The pages never use the session.
2. `MainWindow` calls the session: `session.measure("REGISTER Tag 1", "Tag 1")`.
3. `Client` sends the line when the previous command is finished. The protocol allows one at a time. STOP and RF OFF pass in front of the others.
4. A timer of the window calls `Client.poll()` every 20 ms. It reads what has arrived and calls back. There are no threads in the window, and nothing waits for the reader.
5. `Session` puts the points in the trace and calls `MainWindow._changed("point")`.
6. `GraphPanel` draws at most every 100 ms.

A lost connection raises `TransportError`. Every use of the session goes through `MainWindow._talk()`, which then disconnects and tells the user.

## Connection

The program sends an empty line, which the firmware ignores, and then `HELLO`. The empty line ends one that another program may have left half written. Answers without `protocol=` are ignored until the one of `HELLO` arrives.

`READER_USB_IDS` in `reader/transport.py` has the USB numbers of the reader, and the program chooses the port that has them. They are the development placeholder of sirfa-firmware 0.8.0: a final product needs its own, in both repositories. The firmware sends only while DTR is on, which is while this program has the port open.

## Where to change things

- **A new setting of the firmware** appears in the table without any change. Give it a name in `NAMES` of `ui/settings_page.py`, and in `CHOICES` if it is a yes or no.
- **A new result** appears with its own word. Give it a sentence in `RESULTS` of `ui/texts.py`.
- **A new event** needs a class in `reader/protocol.py` and a case in `Session._event`. Until then the program ignores it.
- **A new page** is a widget with signals, added in `MainWindow._arrange` and `_connect_signals`.
- **A new version** changes `pyproject.toml`, `__init__.py` and `CHANGELOG.md`. A test compares them.

The serial protocol belongs to sirfa-firmware. Change it there first.

## Tests

| File | What it tests | Needs |
|---|---|---|
| `test_core.py` | Protocol, conversation, traces and files, with the demo reader on a virtual clock | Nothing else |
| `test_window.py` | The real window with the demo reader | PySide6 |
| `test_serial.py` | The serial port, with a pseudo terminal in place of the cable | Linux or macOS, and pyserial |
| `test_simulator.py` | The same conversation with the firmware compiled for the PC | `SIRFA_SIM` with the path of `sirfa-sim` |

GitHub Actions runs the first three on every pull request, and builds `SIRFA.exe` on Windows. It does not run the last one.

To use the simulated reader of sirfa-firmware in the window:

```
python -m sirfa_software --simulator path\to\sirfa-sim.exe serve
```
