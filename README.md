# st2plcopen

Convert IEC 61131-3 Structured Text (`.st`) source files to PLCopen XML,
compatible with **EcoStruxure Machine Expert** (Schneider Electric / CODESYS-based tools).

## Features

- Parses `FUNCTION_BLOCK`, `PROGRAM`, `INTERFACE`, `TYPE` (enum/struct), `VAR_GLOBAL`
- Supports OOP constructs: `EXTENDS`, `IMPLEMENTS`, `METHOD`
- Generates deterministic Object IDs (stable across runs — no spurious diffs)
- Preserves folder structure from source tree → IDE folder tree
- Compatible with EME V2.x import (PLCopen TC6.0200 + 3S/CODESYS extensions)

## Requirements

- Python 3.10+
- No external dependencies (stdlib only)

## Installation

```bash
pip install st2plcopen
```

Or run directly:

```bash
python st2plcopen.py --src ./src --out project.xml
```

## Usage

```
st2plcopen --src <source_dir> --out <output.xml> [options]

Options:
  --src           Source directory containing .st files (searched recursively)
  --out           Output .xml file path
  --project       Project name (default: parent directory name of --src)
  --author        Author name embedded in XML metadata
  --company       Company / organization name embedded in XML metadata
  --config-name   PLC configuration name in EME (default: Application)
                  Use the target name from your EME project, e.g. TLCC for M258
  --version       Show version and exit
```

### Examples

```bash
# Minimal
st2plcopen --src ./src --out build/MyProject.xml

# With metadata
st2plcopen --src ./src --out build/MyProject.xml \
  --project "MyProject" --author "J. Dupont" --company "Acme Corp"

# For Modicon M258 target (configuration name = TLCC)
st2plcopen --src ./src --out build/MyProject.xml --config-name TLCC
```

## Source file conventions

The tool recognizes files based on their content (not filename):

| Detected as | Trigger keyword |
|---|---|
| `FUNCTION_BLOCK` | `FUNCTION_BLOCK` keyword |
| `PROGRAM` | `PROGRAM` keyword |
| `INTERFACE` | `INTERFACE` keyword |
| Type definitions | `TYPE … END_TYPE` (enum or struct) |
| Global variables | `VAR_GLOBAL` keyword |

Files are organized into folders in the IDE tree based on their path within
the source directory. For example, `src/HAL/FB_Axis.st` becomes a `HAL` folder
in the IDE.

## EME Import notes

1. Generate the XML: `st2plcopen --src ./src --out build/project.xml --config-name TLCC`
2. In EME: **File → Import PLCopen XML**
3. Select all objects → Import
4. The configuration name (`--config-name`) must match the target name in your
   EME project (visible in the device tree). For Modicon M258 this is typically `TLCC`.

## Tested with

- EcoStruxure Machine Expert V2.x (Logic Builder)
- Target: Modicon M258 / TM258LF42DT4L

## License

MIT
