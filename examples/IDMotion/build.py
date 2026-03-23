#!/usr/bin/env python3
"""
Exemple d'utilisation de st2plcopen pour le projet IDMotion OO
(Synchrotron SOLEIL — Modicon M258 / TLCC).

Usage:
    python build.py
    python build.py --out custom_output.xml
"""

import subprocess
import sys
from pathlib import Path

ST2PLCOPEN = Path(__file__).resolve().parent.parent.parent / 'st2plcopen.py'
SRC_DIR    = Path(__file__).resolve().parent / 'src'

cmd = [
    sys.executable, str(ST2PLCOPEN),
    '--src',         str(SRC_DIR),
    '--out',         'output/IDMotion_OO.xml',
    '--project',     'IDMotion OO',
    '--author',      'BLACHE',
    '--company',     'Synchrotron SOLEIL',
    '--config-name', 'TLCC',
] + sys.argv[1:]

sys.exit(subprocess.run(cmd).returncode)
