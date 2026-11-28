"""Choosing which Reports are shown (ADR-0001: never combine Reports).

- Current Report: the most recent Report that has every Essential Parameter.
- Latest Report per quantity: for single-quantity colour maps only.
- Duplicate Reports: the same analysis published by several Sources; the national copy wins.
"""

from __future__ import annotations

import re
import unicodedata
from typing import Iterable

from .derive import derive
from .model import Report
from .quantities import ESSENTIAL


def report_quantities(report: Report) -> dict[str, float]:
    """Every quantified value of one Report: its Measurements and its Derived Values."""
    values = dict(report.values())
    derived, _ = derive(report)
    values.update({q: d.value for q, d in derived.items()})
    return values


def missing_essential(report: Report) -> list[str]:
    values = report.values()
    return ["/".join(group) for group in ESSENTIAL if not any(p in values for p in group)]


def _order(report: Report) -> tuple[str, int, str]:
    # Same sampling date: the later-published Report wins. Ids are "<source>:<ref>"; a
    # numeric ref compares as a number.
    tail = report.id.rsplit(":", 1)[-1]
    return (report.sampled_at, int(tail) if tail.isdigit() else 0, report.id)


def newest_first(reports: Iterable[Report]) -> list[Report]:
    return sorted(reports, key=_order, reverse=True)


def current_report(reports: Iterable[Report]) -> Report | None:
    for report in newest_first(reports):
        if not missing_essential(report):
            return report
    return None


def latest_by_quantity(reports: Iterable[Report], quantities: Iterable[str]) -> dict[str, tuple[Report, float]]:
    wanted = list(quantities)
    out: dict[str, tuple[Report, float]] = {}
    for report in newest_first(reports):
        values = report_quantities(report)
        for q in wanted:
            if q not in out and q in values:
                out[q] = (report, values[q])
        if len(out) == len(wanted):
            break
    return out


def _fold(text: str | None) -> str:
    t = unicodedata.normalize("NFKD", text or "")
    t = "".join(c for c in t if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", " ", t.lower()).strip()


def duplicate_key(report: Report) -> tuple[str, str, tuple[str, ...]]:
    return (
        _fold(report.sampling_point),
        report.sampled_at[:10],
        tuple(sorted(_fold(lab) for lab in report.laboratories)),
    )


def drop_duplicates(reports: Iterable[Report], national_sources: set[str]) -> tuple[list[Report], list[tuple[Report, Report]]]:
    """Keep one Report per (Sampling Point, sampling date, laboratories); prefer a national
    Source's copy. Returns the kept Reports and (dropped, kept) pairs."""
    kept: dict[tuple, Report] = {}
    dropped: list[tuple[Report, Report]] = []
    for report in reports:
        key = duplicate_key(report)
        if not key[0]:  # no Sampling Point: cannot be recognised as a duplicate
            kept[("", report.id, ())] = report
            continue
        if key not in kept:
            kept[key] = report
            continue
        incumbent = kept[key]
        if incumbent.source_id == report.source_id:
            kept[("", report.id, ())] = report  # one Source never duplicates itself
            continue
        if report.source_id in national_sources and incumbent.source_id not in national_sources:
            kept[key] = report
            dropped.append((incumbent, report))
        else:
            dropped.append((report, incumbent))
    return list(kept.values()), dropped
