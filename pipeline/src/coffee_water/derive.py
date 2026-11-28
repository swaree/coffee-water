"""Derived Values, computed only from Measurements of one Report.

Our figure always prevails over a published equivalent; the published one is only used to
record a Discrepancy when the two differ by more than 10 %.
"""

from __future__ import annotations

from dataclasses import dataclass

from .model import Report

CALCIUM_TO_CACO3 = 2.497
MAGNESIUM_TO_CACO3 = 4.118
BICARBONATE_TO_CACO3 = 0.820
DISCREPANCY_THRESHOLD = 0.10


@dataclass(frozen=True)
class DerivedValue:
    quantity: str
    value: float
    formula: str
    inputs: tuple[str, ...]  # Parameters (or Derived Values) of the same Report it comes from


@dataclass(frozen=True)
class Discrepancy:
    quantity: str
    derived: float
    published: float
    published_parameter: str
    relative_difference: float


def _r(x: float) -> float:
    return round(x, 2)


def derive(report: Report) -> tuple[dict[str, DerivedValue], list[Discrepancy]]:
    v = report.values()
    out: dict[str, DerivedValue] = {}
    if "calcium" in v:
        out["calcium_hardness"] = DerivedValue(
            "calcium_hardness", _r(CALCIUM_TO_CACO3 * v["calcium"]), f"{CALCIUM_TO_CACO3} × calcium", ("calcium",)
        )
    if "magnesium" in v:
        out["magnesium_hardness"] = DerivedValue(
            "magnesium_hardness",
            _r(MAGNESIUM_TO_CACO3 * v["magnesium"]),
            f"{MAGNESIUM_TO_CACO3} × magnesium",
            ("magnesium",),
        )
    if "calcium_hardness" in out and "magnesium_hardness" in out:
        out["general_hardness"] = DerivedValue(
            "general_hardness",
            _r(out["calcium_hardness"].value + out["magnesium_hardness"].value),
            "calcium_hardness + magnesium_hardness",
            ("calcium", "magnesium"),
        )
    if "bicarbonate" in v:
        out["alkalinity"] = DerivedValue(
            "alkalinity", _r(BICARBONATE_TO_CACO3 * v["bicarbonate"]), f"{BICARBONATE_TO_CACO3} × bicarbonate", ("bicarbonate",)
        )
    elif "total_alkalinity" in v:
        out["alkalinity"] = DerivedValue(
            "alkalinity", _r(v["total_alkalinity"]), "published total alkalinity", ("total_alkalinity",)
        )
    if "general_hardness" in out and "alkalinity" in out:
        gh, alk = out["general_hardness"], out["alkalinity"]
        ch = min(gh.value, alk.value)
        inputs = tuple(dict.fromkeys(gh.inputs + alk.inputs))
        out["carbonate_hardness"] = DerivedValue(
            "carbonate_hardness", _r(ch), "min(general_hardness, alkalinity)", inputs
        )
        out["permanent_hardness"] = DerivedValue(
            "permanent_hardness", _r(gh.value - ch), "general_hardness − carbonate_hardness", inputs
        )

    discrepancies: list[Discrepancy] = []
    checks = [("general_hardness", "published_total_hardness")]
    if out.get("alkalinity") and out["alkalinity"].inputs == ("bicarbonate",):
        checks.append(("alkalinity", "total_alkalinity"))
    for quantity, published_parameter in checks:
        if quantity in out and published_parameter in v and v[published_parameter] > 0:
            ours, theirs = out[quantity].value, v[published_parameter]
            diff = abs(ours - theirs) / theirs
            if diff > DISCREPANCY_THRESHOLD:
                discrepancies.append(Discrepancy(quantity, ours, theirs, published_parameter, round(diff, 4)))
    return out, discrepancies
