"""Glucose unit conversions. Molar mass of D-glucose C6H12O6 = 180.156 g/mol.

1 mmol/L = 180.156 mg/L = 18.0156 mg/dL;  1 umol/L = 0.0180156 mg/dL.
"""
from __future__ import annotations

MOLAR_MASS = 180.156  # g/mol
MGDL_PER_MMOL = MOLAR_MASS / 10.0  # 18.0156

UNITS = ("mg/dL", "mmol/L", "umol/L")


def to_mgdl(value: float, unit: str) -> float:
    if unit == "mg/dL":
        return float(value)
    if unit == "mmol/L":
        return float(value) * MGDL_PER_MMOL
    if unit in ("umol/L", "µmol/L", "uM", "µM"):
        return float(value) * MGDL_PER_MMOL / 1000.0
    raise ValueError(f"Unknown glucose unit {unit!r}; expected one of {UNITS}")


def from_mgdl(value: float, unit: str) -> float:
    if unit == "mg/dL":
        return float(value)
    if unit == "mmol/L":
        return float(value) / MGDL_PER_MMOL
    if unit in ("umol/L", "µmol/L", "uM", "µM"):
        return float(value) / MGDL_PER_MMOL * 1000.0
    raise ValueError(f"Unknown glucose unit {unit!r}; expected one of {UNITS}")


def convert(value: float, src: str, dst: str) -> float:
    return from_mgdl(to_mgdl(value, src), dst)
