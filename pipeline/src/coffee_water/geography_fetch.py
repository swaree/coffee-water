"""Download reference geography for Spain: INE population entities and the OpenStreetMap
elements that carry their code as `ref:ine`. Writes `units.csv` and `places.csv`.

INE Nomenclátor (https://www.ine.es/nomen2/) is queried through the JSON endpoints its
search form uses: municipalities per province, singular entities per municipality, and
núcleos/diseminados per singular entity.
"""

from __future__ import annotations

import csv
import json
import re
from pathlib import Path
from typing import Iterable

from .fetch import Fetcher, Request

INE = "https://www.ine.es/nomen2/"
OVERPASS = "https://overpass-api.de/api/interpreter"
PROVINCES = [f"{i:02d}" for i in range(1, 53)]


def _chunks(items: list, n: int) -> Iterable[list]:
    for i in range(0, len(items), n):
        yield items[i : i + n]


_OBJECT = re.compile(r"\{(.*?)\}(?=\s*(?:,\s*\{|\]\s*$))", re.S)
_FIELD = re.compile(r'"(\w+)":\s*"(.*?)"(?=\s*,\s*"\w+":|\s*$)', re.S)


def parse_ine_json(body: str) -> list[dict[str, str]]:
    """INE builds these responses by hand and does not escape quotes inside names
    (e.g. `"nombre": "COLONIA BOSC DE MONTEALEGRE "LA CONRERIA""`). They are flat lists of
    string fields, so when strict JSON fails, read them field by field."""
    try:
        return json.loads(body)
    except json.JSONDecodeError:
        return [dict(_FIELD.findall(obj)) for obj in _OBJECT.findall(body.strip())]


def _post_json(fetcher: Fetcher, path: str, key: str, values: list[str]) -> list[dict]:
    # The INE endpoints take repeated form fields (p=..&p=..).
    request = Request(url=INE + path, method="POST", data=tuple((key, v) for v in values))
    body = fetcher.fetch(request).decode("utf-8").strip()
    if body:
        return parse_ine_json(body)
    if len(values) > 1:  # the endpoint answers nothing for some large batches: split it
        half = len(values) // 2
        return _post_json(fetcher, path, key, values[:half]) + _post_json(fetcher, path, key, values[half:])
    return []


def ine_units(
    fetcher: Fetcher, provinces: list[str] = PROVINCES, municipalities: set[str] | None = None
) -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    for province in provinces:
        listed = _post_json(fetcher, "municipios.json", "p", [province])
        code_by_id = {
            m["id"]: m["codprov"] + m["codmuni"]
            for m in listed
            if municipalities is None or m["codprov"] + m["codmuni"] in municipalities
        }
        for batch in _chunks(list(code_by_id), 40):
            # Singular entities hang off the municipality, or off its collective entities
            # when it has any (e.g. Murcia's pedanías).
            singulars = _post_json(fetcher, "singulares.json", "m", batch)
            collectives = _post_json(fetcher, "colectivas.json", "m", batch)
            for cbatch in _chunks([c["id"] for c in collectives], 100):
                singulars += _post_json(fetcher, "singulares.json", "c", cbatch)
            parents: dict[str, str] = {}
            for s in singulars:
                muni = code_by_id[s["idMunicipio"]]
                code = f"{muni}{int(s['ec']):02d}{int(s['es']):02d}00"
                parents[s["id"]] = code
                rows.append({"municipality": muni, "code": code, "name": s["nombre"], "kind": "singular", "parent": ""})
            for sbatch in _chunks(list(parents), 200):
                for n in _post_json(fetcher, "nucleos.json", "s", sbatch):
                    muni = code_by_id[n["idMunicipio"]]
                    code = f"{muni}{int(n['ec']):02d}{int(n['es']):02d}{int(n['nuc']):02d}"
                    parent = f"{muni}{int(n['ec']):02d}{int(n['es']):02d}00"
                    kind = "scattered" if int(n["nuc"]) == 99 else "nucleus"
                    rows.append({"municipality": muni, "code": code, "name": n["nombre"], "kind": kind, "parent": parent})
    return rows


def osm_places(fetcher: Fetcher, code_regex: str = "^[0-9]{11}$") -> list[dict[str, str]]:
    query = f'[out:json][timeout:900];area["ISO3166-1"="ES"][admin_level=2]->.es;nwr["ref:ine"~"{code_regex}"](area.es);out center tags;'
    body = fetcher.fetch(Request.post(OVERPASS, {"data": query}))
    rows = []
    for e in json.loads(body.decode("utf-8"))["elements"]:
        lat = e.get("lat", e.get("center", {}).get("lat"))
        lon = e.get("lon", e.get("center", {}).get("lon"))
        if lat is None or lon is None:
            continue
        rows.append(
            {
                "code": e["tags"]["ref:ine"],
                "lon": f"{lon:.6f}",
                "lat": f"{lat:.6f}",
                "osm_id": f"{e['type']}/{e['id']}",
                "name": e["tags"].get("name", ""),
            }
        )
    rows.sort(key=lambda r: (r["code"], r["osm_id"]))
    return rows


def write_csv(path: Path, rows: list[dict[str, str]], fields: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def fetch_spain(fetcher: Fetcher, directory: Path, provinces: list[str] = PROVINCES, municipalities: set[str] | None = None) -> None:
    write_csv(Path(directory) / "units.csv", ine_units(fetcher, provinces, municipalities), ["municipality", "code", "name", "kind", "parent"])
    write_csv(Path(directory) / "places.csv", osm_places(fetcher), ["code", "lon", "lat", "osm_id", "name"])
