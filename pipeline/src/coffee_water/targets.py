"""Water Targets: one validated data file per edition of a published recommendation."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

from .quantities import TARGET_QUANTITIES


class TargetValidationError(ValueError):
    pass


def _number(x: Any) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool)


def validate_target(data: Any, origin: str) -> list[str]:
    """Return every problem found in one Water Target file (empty when it is valid)."""
    problems: list[str] = []
    if not isinstance(data, dict):
        return [f"{origin}: not a mapping"]
    for key in ("id", "name", "edition"):
        if data.get(key) in (None, ""):
            problems.append(f"{origin}: missing {key}")
    citations = data.get("citations")
    if not isinstance(citations, list) or not citations:
        problems.append(f"{origin}: at least one citation is required")
    else:
        for i, citation in enumerate(citations):
            if not isinstance(citation, dict) or not str(citation.get("text") or "").strip():
                problems.append(f"{origin}: citation {i + 1} has no text")
    limits = data.get("limits") or []
    if not isinstance(limits, list):
        problems.append(f"{origin}: limits must be a list")
        limits = []
    seen: set[str] = set()
    for i, limit in enumerate(limits):
        where = f"{origin}: limit {i + 1}"
        if not isinstance(limit, dict):
            problems.append(f"{where}: not a mapping")
            continue
        quantity = limit.get("quantity")
        if quantity not in TARGET_QUANTITIES:
            problems.append(f"{where}: unknown quantity {quantity!r}")
        elif quantity in seen:
            problems.append(f"{where}: {quantity} has more than one Limit")
        seen.add(str(quantity))
        lo, hi = limit.get("min"), limit.get("max")
        if not _number(lo) or not _number(hi):
            problems.append(f"{where}: a Limit needs a numeric min and max (a range)")
        elif lo > hi:
            problems.append(f"{where}: min is above max")
        ideal = limit.get("ideal")
        if ideal is not None:
            if not _number(ideal):
                problems.append(f"{where}: ideal must be a number")
            elif _number(lo) and _number(hi) and not lo <= ideal <= hi:
                problems.append(f"{where}: ideal is outside the range")
        if not str(limit.get("as_stated") or "").strip():
            problems.append(f"{where}: as_stated (the original wording) is required")
        interpretation = limit.get("interpretation")
        if interpretation is not None and (
            not isinstance(interpretation, dict) or not str(interpretation.get("reason") or "").strip()
        ):
            problems.append(f"{where}: a Project Interpretation needs a reason")
    for i, tv in enumerate(data.get("target_values") or []):
        where = f"{origin}: target value {i + 1}"
        if not isinstance(tv, dict) or tv.get("quantity") not in TARGET_QUANTITIES:
            problems.append(f"{where}: unknown quantity {tv.get('quantity') if isinstance(tv, dict) else tv!r}")
            continue
        if not _number(tv.get("value")):
            problems.append(f"{where}: value must be a number")
    for i, ex in enumerate(data.get("excluded") or []):
        if not isinstance(ex, dict) or not str(ex.get("reason") or "").strip():
            problems.append(f"{origin}: exclusion {i + 1} needs a reason")
    return problems


def load_targets(directory: Path) -> list[dict[str, Any]]:
    """Load and validate every Water Target file; any invalid file fails the whole load."""
    targets: list[dict[str, Any]] = []
    problems: list[str] = []
    ids: set[str] = set()
    for path in sorted(Path(directory).glob("*.yaml")):
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        file_problems = validate_target(data, path.name)
        problems += file_problems
        if file_problems:
            continue
        if data["id"] in ids:
            problems.append(f"{path.name}: duplicate id {data['id']}")
        ids.add(data["id"])
        data["edition"] = str(data["edition"])
        data.setdefault("target_values", [])
        data.setdefault("excluded", [])
        targets.append(data)
    if problems:
        raise TargetValidationError("; ".join(problems))
    if not targets:
        raise TargetValidationError(f"no Water Target files in {directory}")
    return targets
