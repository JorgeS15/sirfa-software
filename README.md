# SIRFA: PC software

[Versão portuguesa](README_pt.md)

**SIRFA** (*System of Interrogation via RF for Authentication*) is a portable reader that authenticates products by their spectral response. It sends one tone at a time between **4 and 8 GHz** through one antenna and measures the power received at a second antenna.

This repository holds the Windows program of the reader. It connects over a serial port, sends commands, reads tags and exports their responses as an image or a CSV file.

## About the project

SIRFA is an academic project, developed in the Project course unit of the Bachelor's degree in Electrical and Computer Engineering (Licenciatura em Engenharia Eletrotécnica e de Computadores) at the Escola Superior de Tecnologia e Gestão (ESTG) of the Universidade de Leiria e Oeste (ULO), in the 2026/2027 academic year.

It is divided into four repositories:

| Repository | Contents | Online |
|---|---|---|
| [sirfa-hardware](https://github.com/JorgeS15/sirfa-hardware) | Schematics and printed circuit boards, in KiCad | [3D view of the boards](https://jorges15.github.io/sirfa-hardware/) |
| [sirfa-firmware](https://github.com/JorgeS15/sirfa-firmware) | Program of the microcontroller and simulated reader | [Simulator of the reader](https://jorges15.github.io/sirfa-firmware/) |
| **sirfa-software** | Windows program that controls the reader and exports the measurements |  |
| [sirfa-rf-budget](https://github.com/JorgeS15/sirfa-rf-budget) | Analysis tool used to dimension the TX and RX chains | [RF budget](https://jorges15.github.io/sirfa-rf-budget/) |

## Structure

| Folder | Contents |
|---|---|
| `src/` | The program |
| `tests/` | Automatic tests |
| `docs/` | [User guide](docs/user-guide.md) and [description of the code](docs/architecture.md) |

The serial protocol is defined in [sirfa-firmware](https://github.com/JorgeS15/sirfa-firmware/blob/main/docs/protocol.md).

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

## Tests

```
pip install -e .[dev]
python -m pytest
```

The [description of the code](docs/architecture.md) says what each folder does, how a command travels to the reader and back, and where to add a command, a setting or a page.

## Current status

The program was tested with the demo reader, with the simulated reader of sirfa-firmware 0.10.2 and through a pseudo serial port. It has not been tested with a real board yet.

## Author

Jorge Santos, ESTG, Universidade de Leiria e Oeste.

Supervisor: Professor Doutor Luís Miguel Moreira Mendes.
