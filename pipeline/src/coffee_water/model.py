"""Domain records shared by every Adapter and by the rest of the pipeline.

Vocabulary follows GLOSSARY.md. Nothing in here assumes a particular country or Source.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class SourceInfo:
    id: str  # e.g. "es-sinac"
    country: str  # ISO 3166-1 alpha-2
    name: str
    url: str
    attribution: str
    national: bool  # a national Source's copy wins over a Duplicate Report


@dataclass(frozen=True)
class Provenance:
    source_id: str
    url: str
    document_id: str
    retrieved_at: str  # ISO 8601 UTC
    sampled_at: str  # ISO 8601 local date or date-time, as the Source gives it
    laboratories: tuple[str, ...] = ()
    sampling_point: str | None = None
    supply_zone: str | None = None


@dataclass(frozen=True)
class Original:
    """A Measurement exactly as the Source printed it."""

    name: str
    value: str
    unit: str


@dataclass(frozen=True)
class Measurement:
    parameter: str
    value: float | None  # None: Not Quantified
    unit: str  # normalized unit (see quantities.UNITS)
    original: Original
    provenance: Provenance | None

    @property
    def quantified(self) -> bool:
        return self.value is not None


@dataclass(frozen=True)
class Report:
    id: str  # globally unique, e.g. "es-sinac:18874738"
    source_id: str
    network_id: str
    sampled_at: str
    sampling_point: str | None
    laboratories: tuple[str, ...]
    provenance: Provenance | None
    measurements: tuple[Measurement, ...]
    notes: tuple[str, ...] = ()

    def values(self) -> dict[str, float]:
        """Quantified Measurements by Parameter."""
        return {m.parameter: m.value for m in self.measurements if m.value is not None}


@dataclass(frozen=True)
class Locality:
    name: str  # exactly as the Source writes it
    census_population: int | None = None
    population_share: float | None = None  # percent, as published


@dataclass(frozen=True)
class DistributionNetwork:
    id: str  # globally unique, e.g. "es-sinac:3304"
    source_id: str
    source_ref: str  # the Source's own identifier
    name: str
    country: str
    municipality_code: str
    municipality_name: str
    localities: tuple[Locality, ...] = ()
    extra_municipalities: tuple[tuple[str, str], ...] = field(default_factory=tuple)  # (code, name)


@dataclass(frozen=True)
class ReportRef:
    """A Report a Source lists for a network, before it is fetched."""

    id: str  # the global Report id the parsed Report will carry
    source_ref: str  # the Source's own identifier for it
    sampled_at: str

