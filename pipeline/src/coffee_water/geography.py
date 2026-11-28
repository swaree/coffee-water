"""Locating Distribution Networks by the Localities they serve (ADR-0003).

Reference geography is not water data. Per country it is three files:

- `units.csv`: the official population entities of each Municipality
  (columns: municipality, code, name, kind, parent). For Spain these are INE singular
  entities (`singular`), their núcleos (`nucleus`) and diseminados (`scattered`);
  `parent` links a núcleo or diseminado to its singular entity.
- `places.csv`: coordinates keyed by entity code (columns: code, lon, lat, osm_id, name),
  for Spain taken from OpenStreetMap elements tagged `ref:ine`.
- `overrides.yaml`: manual fixes for Localities the matcher cannot place.

A Locality name is matched only within its Municipality, after normalizing case, accents
and the article-suffix form ("ORUGA (LA)" ≡ "La Oruga").
"""

from __future__ import annotations

import csv
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path

import yaml

_MARKERS = re.compile(r"\*[^*]*\*")


def canonical_name(name: str) -> str:
    t = unicodedata.normalize("NFKD", name)
    t = "".join(c for c in t if not unicodedata.combining(c)).upper()
    t = _MARKERS.sub(" ", t)  # "*DISEMINADO* X" -> "X"
    t = re.sub(r"\s+", " ", t).strip()
    m = re.fullmatch(r"(.+?)\s*\(([^)]+)\)", t)
    if m:  # "ORUGA (LA)" -> "LA ORUGA", "ALCUDIA (L')" -> "L'ALCUDIA"
        t = f"{m.group(2)} {m.group(1)}"
    return re.sub(r"[^A-Z0-9]", "", t)


@dataclass(frozen=True)
class Unit:
    municipality: str
    code: str
    name: str
    kind: str  # singular | nucleus | scattered
    parent: str | None


@dataclass(frozen=True)
class Located:
    entity_code: str | None
    coordinates: tuple[float, float] | None  # (lon, lat)
    municipality: str | None  # the Municipality the Locality was found in


UNMATCHED = Located(None, None, None)


class Gazetteer:
    def __init__(self, units: list[Unit], places: dict[str, tuple[float, float]], overrides: list[dict]):
        self._units: dict[str, list[Unit]] = {}
        for u in units:
            self._units.setdefault(u.municipality, []).append(u)
        self._children: dict[str, list[Unit]] = {}
        for u in units:
            if u.parent:
                self._children.setdefault(u.parent, []).append(u)
        self._places = places
        self._overrides = {(str(o["municipality"]), canonical_name(o["locality"])): o for o in overrides}

    @classmethod
    def load(cls, directory: Path) -> "Gazetteer":
        directory = Path(directory)
        units: list[Unit] = []
        with open(directory / "units.csv", encoding="utf-8", newline="") as f:
            for row in csv.DictReader(f):
                units.append(Unit(row["municipality"], row["code"], row["name"], row["kind"], row["parent"] or None))
        places: dict[str, tuple[float, float]] = {}
        places_path = directory / "places.csv"
        if places_path.exists():
            with open(places_path, encoding="utf-8", newline="") as f:
                for row in csv.DictReader(f):
                    places.setdefault(row["code"], (float(row["lon"]), float(row["lat"])))
        overrides_path = directory / "overrides.yaml"
        overrides = (yaml.safe_load(overrides_path.read_text(encoding="utf-8")) or []) if overrides_path.exists() else []
        return cls(units, places, overrides)

    def _candidates(self, unit: Unit, wanted: str) -> list[Unit]:
        if unit.kind != "singular":
            parent = next((u for u in self._units.get(unit.municipality, []) if u.code == unit.parent), None)
            return [unit] + ([parent] if parent else [])
        children = self._children.get(unit.code, [])
        same_name = [c for c in children if c.kind == "nucleus" and canonical_name(c.name) == wanted]
        nuclei = sorted((c for c in children if c.kind == "nucleus" and c not in same_name), key=lambda c: c.code)
        scattered = [c for c in children if c.kind == "scattered"]
        return same_name + nuclei + scattered + [unit]

    def locate(self, municipalities: list[str], locality: str) -> Located:
        wanted = canonical_name(locality)
        for municipality in municipalities:
            override = self._overrides.get((municipality, wanted))
            if override:
                coords = override.get("coordinates")
                code = override.get("entity_code")
                if coords is None and code:
                    coords = self._places.get(str(code))
                return Located(str(code) if code else None, tuple(coords) if coords else None, municipality)
        for municipality in municipalities:
            units = self._units.get(municipality, [])
            matches = [u for u in units if u.kind == "singular" and canonical_name(u.name) == wanted]
            matches += [u for u in units if u.kind != "singular" and canonical_name(u.name) == wanted]
            if not matches:
                continue
            candidates = self._candidates(matches[0], wanted)
            for c in candidates:
                if c.code in self._places:
                    return Located(c.code, self._places[c.code], municipality)
            return Located(candidates[0].code, None, municipality)
        return UNMATCHED


class Geography:
    """Gazetteers by country (ISO alpha-2)."""

    def __init__(self, gazetteers: dict[str, Gazetteer]):
        self._g = gazetteers

    @classmethod
    def load(cls, directory: Path) -> "Geography":
        directory = Path(directory)
        return cls({p.name.upper(): Gazetteer.load(p) for p in directory.iterdir() if (p / "units.csv").exists()})

    def locate(self, country: str, municipalities: list[str], locality: str) -> Located:
        gazetteer = self._g.get(country)
        if gazetteer is None:
            return UNMATCHED
        return gazetteer.locate(municipalities, locality)
