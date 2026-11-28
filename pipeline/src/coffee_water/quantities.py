"""The quantities the system knows: Parameters (published by Sources) and Derived Values.

Ions are in mg/L of the ion. Hardness and alkalinity figures are in ppm (mg/L) as CaCO3.
"""

from __future__ import annotations

MG_L = "mg/L"
PPM_CACO3 = "ppm CaCO3"
PH_UNITS = "pH"
US_CM = "µS/cm"

# Parameters: what a Source publishes, normalized.
PARAMETERS: dict[str, str] = {
    "calcium": MG_L,
    "magnesium": MG_L,
    "sodium": MG_L,
    "potassium": MG_L,
    "bicarbonate": MG_L,
    "total_alkalinity": PPM_CACO3,  # published total alkalinity, used when bicarbonate is absent
    "sulphate": MG_L,
    "chloride": MG_L,
    "ph": PH_UNITS,
    "conductivity": US_CM,
    "tds": MG_L,
    "published_total_hardness": PPM_CACO3,  # only used to detect a Discrepancy
}

# Derived Values: computed by us, only from Measurements of one Report.
DERIVED: dict[str, str] = {
    "calcium_hardness": PPM_CACO3,
    "magnesium_hardness": PPM_CACO3,
    "general_hardness": PPM_CACO3,
    "alkalinity": PPM_CACO3,
    "carbonate_hardness": PPM_CACO3,
    "permanent_hardness": PPM_CACO3,
}

UNITS: dict[str, str] = {**PARAMETERS, **DERIVED}

# Quantities a Water Target may name (published total hardness and total alkalinity are
# Source-side figures, never judged directly).
TARGET_QUANTITIES: frozenset[str] = frozenset(
    {
        "general_hardness",
        "calcium_hardness",
        "magnesium_hardness",
        "alkalinity",
        "tds",
        "calcium",
        "magnesium",
        "sodium",
        "potassium",
        "bicarbonate",
        "sulphate",
        "chloride",
        "ph",
        "conductivity",
    }
)

# Essential Parameters: a Report without all of them cannot be the Current Report.
# Bicarbonate may be replaced by a published total alkalinity.
ESSENTIAL: tuple[tuple[str, ...], ...] = (("calcium",), ("magnesium",), ("bicarbonate", "total_alkalinity"), ("ph",))

SECONDARY: tuple[str, ...] = ("potassium", "sulphate", "chloride")

# Quantities offered as single-quantity colour maps.
COLOUR_MAP_QUANTITIES: tuple[str, ...] = (
    "general_hardness",
    "alkalinity",
    "calcium",
    "magnesium",
    "sodium",
    "potassium",
    "bicarbonate",
    "sulphate",
    "chloride",
    "ph",
    "conductivity",
    "tds",
)
