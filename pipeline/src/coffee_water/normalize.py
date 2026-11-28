"""Unit normalization shared by every Adapter.

Ions end up in mg/L of the ion, hardness and alkalinity in ppm as CaCO3, conductivity in
µS/cm, pH unitless. The original value and unit are always kept beside the result.
"""

from __future__ import annotations

import re
import unicodedata

from .quantities import MG_L, PARAMETERS, PPM_CACO3, PH_UNITS, US_CM


class UnknownUnit(ValueError):
    pass


def parse_number(text: str) -> float | None:
    """'200.000' -> 200.0, '0,5' -> 0.5. Returns None for anything that is not a plain number
    (e.g. '<5', 'n.d.', '')."""
    t = text.strip().replace("\u00a0", "")
    if not t:
        return None
    if "," in t and "." not in t:
        t = t.replace(",", ".")
    if not re.fullmatch(r"[-+]?\d+(\.\d+)?", t):
        return None
    return float(t)


def _unit_key(unit: str) -> str:
    # Symbols first: NFKC would turn "º" into "o" and the micro sign into Greek mu.
    u = unit.replace("º", "°").replace("˚", "°")
    u = u.replace("µ", "u").replace("μ", "u")
    u = unicodedata.normalize("NFKC", u).strip().lower()
    return re.sub(r"\s+", " ", u)


_HARDNESS_FACTORS = {
    "mg/l": 1.0,
    "mg/l caco3": 1.0,
    "ppm": 1.0,
    "ppm caco3": 1.0,
    "°f": 10.0,  # French degree = 10 mg/L CaCO3
    "°dh": 17.848,  # German degree
    "mmol/l": 100.09,
    "meq/l": 50.04,
}

_MASS_FACTORS = {"mg/l": 1.0, "ppm": 1.0, "ug/l": 0.001, "g/l": 1000.0}


def normalize(parameter: str, value: float, unit: str) -> tuple[float, str]:
    """Convert `value` printed in `unit` into the normalized unit of `parameter`."""
    if parameter not in PARAMETERS:
        raise KeyError(parameter)
    target = PARAMETERS[parameter]
    key = _unit_key(unit)
    if target == PH_UNITS:
        if key in ("", "unidades ph", "ph", "u.ph", "uph"):
            return value, PH_UNITS
        raise UnknownUnit(unit)
    if target == US_CM:
        if key.startswith("us/cm"):
            return value, US_CM
        if key.startswith("ms/cm"):
            return value * 1000.0, US_CM
        raise UnknownUnit(unit)
    if target == PPM_CACO3:
        if key in _HARDNESS_FACTORS:
            return value * _HARDNESS_FACTORS[key], PPM_CACO3
        raise UnknownUnit(unit)
    if target == MG_L:
        if key in _MASS_FACTORS:
            return value * _MASS_FACTORS[key], MG_L
        raise UnknownUnit(unit)
    raise UnknownUnit(unit)
