"""The canonical store (SQLite). Append-only for Reports: every Report ever seen is kept,
even after the Source stops listing it, which is what makes the fall-back to older Reports
and a later history view possible (ADR-0002)."""

from __future__ import annotations

import json
import sqlite3
from dataclasses import asdict, replace
from pathlib import Path
from typing import Iterable, Iterator

from .model import DistributionNetwork, Locality, Measurement, Original, Provenance, Report, SourceInfo

_SCHEMA = """
CREATE TABLE IF NOT EXISTS sources (id TEXT PRIMARY KEY, body TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS networks (
    id TEXT PRIMARY KEY, source_id TEXT NOT NULL, body TEXT NOT NULL,
    first_seen TEXT NOT NULL, last_seen TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS reports (
    id TEXT PRIMARY KEY, network_id TEXT NOT NULL, source_id TEXT NOT NULL,
    sampled_at TEXT NOT NULL, body TEXT NOT NULL, first_seen TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS reports_network ON reports(network_id);
"""


def _network_from(body: dict) -> DistributionNetwork:
    body = dict(body)
    body["localities"] = tuple(Locality(**l) for l in body["localities"])
    body["extra_municipalities"] = tuple(tuple(x) for x in body.get("extra_municipalities", ()))
    return DistributionNetwork(**body)


def _provenance_from(body: dict | None) -> Provenance | None:
    if body is None:
        return None
    body = dict(body)
    body["laboratories"] = tuple(body.get("laboratories", ()))
    return Provenance(**body)


def _report_from(body: dict) -> Report:
    measurements = tuple(
        Measurement(
            parameter=m["parameter"],
            value=m["value"],
            unit=m["unit"],
            original=Original(**m["original"]),
            provenance=_provenance_from(m["provenance"]),
        )
        for m in body["measurements"]
    )
    return Report(
        id=body["id"],
        source_id=body["source_id"],
        network_id=body["network_id"],
        sampled_at=body["sampled_at"],
        sampling_point=body["sampling_point"],
        laboratories=tuple(body["laboratories"]),
        provenance=_provenance_from(body["provenance"]),
        measurements=measurements,
        notes=tuple(body.get("notes", ())),
    )


class Store:
    def __init__(self, path: Path | str):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(self.path)
        self._db.executescript(_SCHEMA)

    def close(self) -> None:
        self._db.commit()
        self._db.close()

    def __enter__(self) -> "Store":
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    # -- writes ---------------------------------------------------------------------------

    def put_source(self, source: SourceInfo) -> None:
        self._db.execute("INSERT OR REPLACE INTO sources VALUES (?, ?)", (source.id, json.dumps(asdict(source))))

    def put_network(self, network: DistributionNetwork, seen_at: str) -> None:
        existing = self._db.execute("SELECT body FROM networks WHERE id = ?", (network.id,)).fetchone()
        if existing:
            old = _network_from(json.loads(existing[0]))
            extra = dict(old.extra_municipalities)
            if old.municipality_code != network.municipality_code:
                extra[old.municipality_code] = old.municipality_name
            extra.update(dict(network.extra_municipalities))
            extra.pop(network.municipality_code, None)
            # Keep Localities seen under other Municipality listings; the newest figures win.
            localities = {l.name: l for l in old.localities}
            localities.update({l.name: l for l in network.localities})
            network = replace(network, localities=tuple(localities.values()), extra_municipalities=tuple(sorted(extra.items())))
            self._db.execute(
                "UPDATE networks SET body = ?, last_seen = ? WHERE id = ?",
                (json.dumps(asdict(network), ensure_ascii=False), seen_at, network.id),
            )
        else:
            self._db.execute(
                "INSERT INTO networks VALUES (?, ?, ?, ?, ?)",
                (network.id, network.source_id, json.dumps(asdict(network), ensure_ascii=False), seen_at, seen_at),
            )

    def has_report(self, report_id: str) -> bool:
        return self._db.execute("SELECT 1 FROM reports WHERE id = ?", (report_id,)).fetchone() is not None

    def add_report(self, report: Report, seen_at: str) -> bool:
        """Insert a Report unless it is already stored. Reports are never updated or deleted."""
        cursor = self._db.execute(
            "INSERT OR IGNORE INTO reports VALUES (?, ?, ?, ?, ?, ?)",
            (report.id, report.network_id, report.source_id, report.sampled_at, json.dumps(asdict(report), ensure_ascii=False), seen_at),
        )
        return cursor.rowcount == 1

    def commit(self) -> None:
        self._db.commit()

    # -- reads ----------------------------------------------------------------------------

    def sources(self) -> list[SourceInfo]:
        return [SourceInfo(**json.loads(b)) for (b,) in self._db.execute("SELECT body FROM sources ORDER BY id")]

    def networks(self) -> Iterator[DistributionNetwork]:
        for (body,) in self._db.execute("SELECT body FROM networks ORDER BY id"):
            yield _network_from(json.loads(body))

    def reports(self, network_id: str | None = None) -> Iterator[Report]:
        if network_id is None:
            rows = self._db.execute("SELECT body FROM reports ORDER BY id")
        else:
            rows = self._db.execute("SELECT body FROM reports WHERE network_id = ? ORDER BY id", (network_id,))
        for (body,) in rows:
            yield _report_from(json.loads(body))


def merged(stores: Iterable[Store]) -> tuple[list[SourceInfo], list[DistributionNetwork], dict[str, list[Report]]]:
    """Read several stores (e.g. one per region job) as one."""
    sources: dict[str, SourceInfo] = {}
    networks: dict[str, DistributionNetwork] = {}
    reports: dict[str, dict[str, Report]] = {}
    for store in stores:
        for s in store.sources():
            sources[s.id] = s
        for n in store.networks():
            networks.setdefault(n.id, n)
        for r in store.reports():
            reports.setdefault(r.network_id, {})[r.id] = r
    return (
        list(sources.values()),
        sorted(networks.values(), key=lambda n: n.id),
        {k: list(v.values()) for k, v in reports.items()},
    )
