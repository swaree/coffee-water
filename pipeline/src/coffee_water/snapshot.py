"""Exporting the snapshot: the only contract between the pipeline and the web app.

The format is described by `schema/snapshot.schema.json` at the repository root.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .compliance import judge
from .derive import Discrepancy, derive
from .geography import Geography
from .model import DistributionNetwork, Report, SourceInfo
from .quantities import COLOUR_MAP_QUANTITIES, SECONDARY, UNITS
from .selection import current_report, drop_duplicates, latest_by_quantity, report_quantities

FORMAT = "coffee-water-snapshot"
VERSION = 1
SCHEMA_PATH = Path(__file__).resolve().parents[3] / "schema" / "snapshot.schema.json"


@dataclass
class ExportNotes:
    unmatched_localities: list[dict[str, str]] = field(default_factory=list)
    discrepancies: list[dict[str, Any]] = field(default_factory=list)
    duplicates: list[dict[str, str]] = field(default_factory=list)


def _discrepancy_json(d: Discrepancy) -> dict[str, Any]:
    return {
        "quantity": d.quantity,
        "derived": d.derived,
        "published": d.published,
        "published_parameter": d.published_parameter,
        "relative_difference": d.relative_difference,
    }


def _report_json(report: Report) -> dict[str, Any]:
    derived, discrepancies = derive(report)
    p = report.provenance
    return {
        "id": report.id,
        "source": report.source_id,
        "sampled_at": report.sampled_at,
        "sampling_point": report.sampling_point,
        "supply_zone": p.supply_zone if p else None,
        "laboratories": list(report.laboratories),
        "provenance": {
            "source": p.source_id,
            "url": p.url,
            "document_id": p.document_id,
            "retrieved_at": p.retrieved_at,
        },
        "measurements": {
            m.parameter: {
                "value": m.value,
                "unit": m.unit,
                "status": "quantified" if m.value is not None else "not_quantified",
                "original": {"name": m.original.name, "value": m.original.value, "unit": m.original.unit},
            }
            for m in report.measurements
        },
        "derived": {
            q: {"value": d.value, "unit": UNITS[q], "formula": d.formula, "inputs": list(d.inputs)}
            for q, d in derived.items()
        },
        "discrepancies": [_discrepancy_json(d) for d in discrepancies],
    }


def build_snapshot(
    sources: list[SourceInfo],
    networks: list[DistributionNetwork],
    reports: dict[str, list[Report]],
    targets: list[dict[str, Any]],
    geography: Geography,
    generated_at: str,
) -> tuple[dict[str, Any], ExportNotes]:
    notes = ExportNotes()
    national = {s.id for s in sources if s.national}
    out_networks: list[dict[str, Any]] = []
    municipalities: dict[tuple[str, str], dict[str, Any]] = {}
    # Census population each network serves in each Municipality, from its Localities.
    served: dict[tuple[str, str], int] = {}

    for network in networks:
        all_reports = reports.get(network.id, [])
        kept, dropped = drop_duplicates(all_reports, national)
        for d, k in dropped:
            notes.duplicates.append({"dropped": d.id, "kept": k.id})
        current = current_report(kept)
        for report in kept:  # the run summary lists Discrepancies of every Report kept
            for d in derive(report)[1]:
                notes.discrepancies.append({"network": network.id, "report": report.id, **_discrepancy_json(d)})
        muni_codes = [network.municipality_code] + [code for code, _ in network.extra_municipalities]

        localities = []
        for loc in network.localities:
            located = geography.locate(network.country, muni_codes, loc.name)
            # A Locality not found in reference geography counts towards the Municipality
            # the network is listed under.
            where = located.municipality or network.municipality_code
            served[(network.id, where)] = served.get((network.id, where), 0) + (loc.census_population or 0)
            if located.coordinates is None:
                notes.unmatched_localities.append(
                    {"network": network.id, "municipality": network.municipality_code, "locality": loc.name}
                )
            localities.append(
                {
                    "name": loc.name,
                    "entity_code": located.entity_code,
                    "coordinates": list(located.coordinates) if located.coordinates else None,
                    "census_population": loc.census_population,
                    "population_share": loc.population_share,
                }
            )
        census = sum(l.census_population or 0 for l in network.localities)

        entry: dict[str, Any] = {
            "id": network.id,
            "source": network.source_id,
            "source_ref": network.source_ref,
            "name": network.name,
            "country": network.country,
            "municipality": {"code": network.municipality_code, "name": network.municipality_name},
            "other_municipalities": [{"code": c, "name": n} for c, n in network.extra_municipalities],
            "localities": localities,
            "census_population": census,
            "report_count": len(kept),
            "current_report": None,
            "no_current_report_reason": None,
            "has_secondary": False,
            "latest": {},
            "compliance": {},
        }
        if current is None:
            entry["no_current_report_reason"] = "no_reports" if not kept else "missing_essential"
        else:
            report_json = _report_json(current)
            entry["current_report"] = report_json
            values = report_quantities(current)
            entry["has_secondary"] = all(q in values for q in SECONDARY)
            entry["compliance"] = {t["id"]: judge(values, t) for t in targets}
        for q, (report, value) in latest_by_quantity(kept, COLOUR_MAP_QUANTITIES).items():
            entry["latest"][q] = {
                "value": value,
                "report_id": report.id,
                "sampled_at": report.sampled_at,
                "url": report.provenance.url if report.provenance else None,
            }
        out_networks.append(entry)

        for code, name in [(network.municipality_code, network.municipality_name), *network.extra_municipalities]:
            m = municipalities.setdefault(
                (network.country, code),
                {"code": code, "country": network.country, "name": name, "geometry": f"{network.country.lower()}:{code}", "networks": [], "main_network": None},
            )
            m["networks"].append(network.id)

    for m in municipalities.values():
        m["networks"].sort()
        # The network serving the largest share of this Municipality's census population;
        # ties go to the first network id.
        m["main_network"] = min(m["networks"], key=lambda nid: (-served.get((nid, m["code"]), 0), nid))

    snapshot = {
        "format": FORMAT,
        "version": VERSION,
        "generated_at": generated_at,
        "sources": [
            {"id": s.id, "country": s.country, "name": s.name, "url": s.url, "attribution": s.attribution} for s in sources
        ],
        "quantities": {q: {"unit": u} for q, u in UNITS.items()},
        "targets": targets,
        "municipalities": sorted(municipalities.values(), key=lambda m: (m["country"], m["code"])),
        "networks": out_networks,
    }
    return snapshot, notes


def validate_snapshot(snapshot: dict[str, Any]) -> None:
    import jsonschema

    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    jsonschema.validate(snapshot, schema)


def summary_counts(snapshot: dict[str, Any]) -> dict[str, int]:
    nets = snapshot["networks"]
    return {
        "networks": len(nets),
        "networks_with_current_report": sum(1 for n in nets if n["current_report"]),
        "municipalities": len(snapshot["municipalities"]),
    }

