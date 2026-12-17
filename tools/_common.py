#!/usr/bin/env python3
"""Shared bootstrap for the installer-submodule compatibility shims in tools/.

The shims import _SHARED from here instead of each repeating the path insert.
"""
from pathlib import Path
import sys

_SHARED = Path(__file__).resolve().parents[1] / 'installer'
sys.path.insert(0, str(_SHARED))
