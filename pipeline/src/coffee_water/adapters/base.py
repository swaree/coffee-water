"""The Adapter interface: one implementation per Source.

An Adapter only knows how its Source publishes data. Everything after parsing
(validation, Derived Values, Current Report selection, geocoding, Compliance, export) is
shared and must not depend on which Adapter produced the data.
"""

from __future__ import annotations

from typing import Iterator, Protocol

from ..model import DistributionNetwork, Report, ReportRef, SourceInfo


class Adapter(Protocol):
    source: SourceInfo
    errors: list[str]  # problems below the Source level, filled while enumerating
    incomplete: bool  # True when a whole listing (region, province, ...) could not be read

    def networks(self) -> Iterator[DistributionNetwork]:
        """Every Distribution Network the Source lists (within the Adapter's scope).
        May raise FetchError for a part of the Source; the pipeline records it and continues."""
        ...

    def report_refs(self, network: DistributionNetwork) -> list[ReportRef]:
        """The Reports the Source currently lists for a network (SINAC: complete analyses)."""
        ...

    def report(self, network: DistributionNetwork, ref: ReportRef) -> Report:
        """Fetch and parse one Report into Measurements with Provenance."""
        ...
