"""Compliance: how a Current Report measures up to one Water Target, Limit by Limit."""

from __future__ import annotations

from typing import Any

PASS, FAIL, UNKNOWN = "pass", "fail", "unknown"
COMPLIANT, PARTIAL, NON_COMPLIANT = "compliant", "partially_compliant", "non_compliant"


def judge(values: dict[str, float], target: dict[str, Any]) -> dict[str, Any]:
    limits = []
    for limit in target["limits"]:
        q = limit["quantity"]
        value = values.get(q)
        if value is None:
            status = UNKNOWN
        elif limit["min"] <= value <= limit["max"]:
            status = PASS
        else:
            status = FAIL
        limits.append({"quantity": q, "status": status, "value": value, "min": limit["min"], "max": limit["max"]})
    statuses = {l["status"] for l in limits}
    if FAIL in statuses:
        overall = NON_COMPLIANT
    elif UNKNOWN in statuses:
        overall = PARTIAL
    else:
        overall = COMPLIANT
    target_values = [
        {"quantity": tv["quantity"], "target": tv["value"], "value": values.get(tv["quantity"])}
        for tv in target.get("target_values", [])
    ]
    return {"status": overall, "limits": limits, "target_values": target_values}
