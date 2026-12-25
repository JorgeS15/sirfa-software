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
3. Register, identify, verify or read a tag, or use the manual control.
4. Export the image or the CSV file.

The [user guide](docs/user-guide.md) explains every page, what the graph shows, the files, and what to check when a board does not connect.

## Develop

```
pip install -e .[dev]
python -m pytest
```

The [description of the code](docs/architecture.md) says what each folder does, how a command travels to the reader and back, and where to add a command, a setting or a page.

## State

The program was tested with the demo reader, with the simulated reader of sirfa-firmware 0.7.1 and through a pseudo serial port. It has not been tested with a real board yet.
