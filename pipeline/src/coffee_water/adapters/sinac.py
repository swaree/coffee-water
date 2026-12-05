"""Adapter for SINAC (Sistema de Información Nacional de Aguas de Consumo, Spain).

Navigation, as observed: region → province → Municipality (INE code) → Distribution
Network → the last 10 complete analyses → analysis detail. Region, province and network
lists are HTML form posts; an analysis detail can be fetched with a plain GET, which is
also the Provenance link we publish.

Source rules applied here:
- values are read only from the complete analysis itself, never from the network summary
  panel ("Características del agua");
- a "0" for a tracked Parameter means Not Quantified;
- units are taken as printed by the laboratory and normalized by the shared normalizer;
- a "problema técnico" page is a fetch failure, not data.
"""

from __future__ import annotations

import codecs
import re
import unicodedata
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Callable, Iterator

from bs4 import BeautifulSoup

from ..fetch import Fetcher, FetchError, Request
from ..model import (
    DistributionNetwork,
    Locality,
    Measurement,
    Original,
    Provenance,
    Report,
    ReportRef,
    SourceInfo,
)
from ..normalize import UnknownUnit, normalize, parse_number
from ..quantities import UNITS

BASE = "https://sinac.sanidad.gob.es/CiudadanoWeb/ciudadano/"
ENTRY = BASE + "informacionAbastecimientoActionEntrada.do"

SOURCE = SourceInfo(
    id="es-sinac",
    country="ES",
    name="SINAC – Sistema de Información Nacional de Aguas de Consumo (Ministerio de Sanidad)",
    url=ENTRY,
    attribution="Fuente: SINAC – Ministerio de Sanidad",
    national=True,
)


def _latin1_fallback(error: UnicodeDecodeError) -> tuple[str, int]:
    return error.object[error.start : error.end].decode("latin-1"), error.end


codecs.register_error("sinac-latin1", _latin1_fallback)


def decode(body: bytes) -> str:
    """SINAC pages mix encodings: templates in ISO-8859-1, data in UTF-8."""
    return body.decode("utf-8", errors="sinac-latin1")


def _fold(text: str) -> str:
    """Lowercase, accent-free, single-spaced: for matching labels, not for display."""
    t = unicodedata.normalize("NFKD", text)
    t = "".join(c for c in t if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", t).strip().lower()


def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", text.replace("\u00a0", " ")).strip()


def _place_name(text: str) -> str:
    # SINAC pads some place names and appends a number ("MADRID      3"); that suffix is
    # not part of the name.
    return _clean(re.sub(r"\s{2,}\d+\s*$", "", text.replace("\u00a0", " ")))


_PARAMETER_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = tuple(
    (parameter, re.compile(pattern))
    for parameter, pattern in (
        ("calcium", r"calcio"),
        ("magnesium", r"magnesio"),
        ("sodium", r"sodio"),
        ("potassium", r"potasio"),
        ("bicarbonate", r"(bicarbonatos?|hidrogenocarbonatos?)"),
        ("total_alkalinity", r"alcalinidad( total)?( \(caco3\))?"),
        ("sulphate", r"sulfatos?"),
        ("chloride", r"cloruros?"),
        ("ph", r"ph"),
        ("conductivity", r"conductividad( a 20 ?°c)?"),
        ("published_total_hardness", r"dureza( total)?( \(caco3\)| \(° ?franceses\))?"),
        (
            "tds",
            r"(residuo seco|masa seca|materia seca)( a (105|110|180) ?°c)?|solidos disueltos( totales)?|tds",
        ),
    )
)


def parameter_for(name: str) -> str | None:
    folded = _fold(name).replace("º", "°")
    folded = re.sub(r"^[a-z]{1,5}: ", "", folded)  # lab group prefixes such as "I: "
    for parameter, pattern in _PARAMETER_PATTERNS:
        if pattern.fullmatch(folded):
            return parameter
    return None


def _sinac_date(text: str) -> str:
    text = _clean(text)
    for fmt, out in (("%d/%m/%Y %H:%M", "%Y-%m-%dT%H:%M"), ("%d/%m/%Y", "%Y-%m-%d")):
        try:
            return datetime.strptime(text, fmt).strftime(out)
        except ValueError:
            continue
    raise ValueError(f"unrecognised SINAC date {text!r}")


def _check_outage(html: str, request: Request) -> None:
    if "problema tecnico" in _fold(html):
        raise FetchError(f"SINAC reported a technical problem for {request.key()}")


@dataclass(frozen=True)
class Scope:
    """Restricts a run to part of SINAC. None means everything."""

    regions: frozenset[str] | None = None  # SINAC codComunidad values
    provinces: frozenset[str] | None = None  # INE province codes ("04"), for regions too big for one job
    municipalities: frozenset[str] | None = None  # INE municipality codes
    networks: frozenset[str] | None = None  # SINAC idRed values


@dataclass(frozen=True)
class _Place:
    province: str  # SINAC codProvincia
    sinac_municipality: str  # SINAC codMunicipio (drops the INE code's leading zero)
    municipality_name: str

    @property
    def municipality(self) -> str:
        """The official INE municipality code (five digits)."""
        return self.sinac_municipality.zfill(5)


class SinacAdapter:
    source = SOURCE

    def __init__(
        self,
        fetcher: Fetcher,
        scope: Scope | None = None,
        clock: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
    ):
        self._fetcher = fetcher
        self._scope = scope or Scope()
        self._clock = clock
        self._places: dict[str, _Place] = {}  # network source_ref -> where it was listed
        self._ref_cache: dict[str, list[ReportRef]] = {}  # network source_ref -> listed Reports
        self.errors: list[str] = []
        # Set when a whole region, province or municipality list could not be read: the
        # run then misses an unknown number of networks and counts as partial.
        self.incomplete = False

    # -- fetching ---------------------------------------------------------------------

    def _get_html(self, request: Request) -> str:
        html = decode(self._fetcher.fetch(request))
        _check_outage(html, request)
        return html

    # -- enumeration ------------------------------------------------------------------

    def _regions(self) -> list[str]:
        soup = BeautifulSoup(self._get_html(Request.get(ENTRY)), "lxml")
        select = soup.find("select", id="codComunidad")
        if select is None:
            raise FetchError("SINAC entry page has no region list")
        regions = [o["value"] for o in select.find_all("option") if o.get("value")]
        if self._scope.regions is not None:
            regions = [r for r in regions if r in self._scope.regions]
        return regions

    def _options(self, path: str, parent: str) -> list[tuple[str, str]]:
        html = self._get_html(Request.post(BASE + path, {"id": parent}))
        soup = BeautifulSoup(html, "lxml")
        seen: dict[str, str] = {}
        for option in soup.find_all("option"):
            value = (option.get("value") or "").strip()
            if value and value not in seen:
                seen[value] = option.get_text()
        return list(seen.items())

    def networks(self) -> Iterator[DistributionNetwork]:
        for region in self._regions():
            try:
                provinces = self._options("cargarComboProvinciasAction.do", region)
            except FetchError as error:
                self.errors.append(f"region {region}: {error}")
                self.incomplete = True
                continue
            for province, _ in provinces:
                # SINAC drops the leading zero of INE province codes ("4" for Almería).
                if self._scope.provinces is not None and province.zfill(2) not in self._scope.provinces:
                    continue
                try:
                    municipalities = self._options("cargarComboMunicipiosAction.do", province)
                except FetchError as error:
                    self.errors.append(f"province {province}: {error}")
                    self.incomplete = True
                    continue
                for code, label in municipalities:
                    place = _Place(province, code, _place_name(label))
                    if self._scope.municipalities is not None and place.municipality not in self._scope.municipalities:
                        continue
                    try:
                        listed = self._network_list(region, place)
                    except FetchError as error:
                        self.errors.append(f"municipality {place.municipality}: {error}")
                        self.incomplete = True
                        continue
                    for network_ref, _name in listed:
                        if self._scope.networks is not None and network_ref not in self._scope.networks:
                            continue
                        try:
                            yield self._network(place, network_ref)
                        except FetchError as error:
                            self.errors.append(f"network {network_ref}: {error}")

    def _network_list(self, region: str, place: _Place) -> list[tuple[str, str]]:
        html = self._get_html(
            Request.post(
                BASE + "informacionRedes.do",
                {
                    "provinciaMapa": "",
                    "codComunidad": region,
                    "codProvincia": place.province,
                    "codMunicipio": place.sinac_municipality,
                },
            )
        )
        soup = BeautifulSoup(html, "lxml")
        out = []
        for link in soup.find_all("a", href=re.compile(r"eleccionRedDistribucion\(")):
            match = re.search(r"\((\d+)\)", link["href"])
            if match:
                out.append((match.group(1), _clean(link.get_text())))
        return out

    def _network_request(self, place: _Place, network_ref: str) -> Request:
        return Request.post(
            BASE + "informacionAbastecimientoActionDetalleRed.do",
            {
                "codMunicipio": place.sinac_municipality,
                "codProvincia": place.province,
                "denProvincia": "",
                "denComunidad": "",
                "denMunicipio": place.municipality_name,
                "idRed": network_ref,
                "provinciaMapa": "",
            },
        )

    def _network(self, place: _Place, network_ref: str) -> DistributionNetwork:
        html = self._get_html(self._network_request(place, network_ref))
        soup = BeautifulSoup(html, "lxml")
        name = soup.find("input", attrs={"name": "denRed"})
        if name is None:
            raise FetchError(f"network {network_ref}: unexpected page")
        self._places[network_ref] = place
        self._ref_cache[network_ref] = _listed_reports(soup)
        return DistributionNetwork(
            id=f"{SOURCE.id}:{network_ref}",
            source_id=SOURCE.id,
            source_ref=network_ref,
            name=_clean(name.get("value", "")),
            country=SOURCE.country,
            municipality_code=place.municipality,
            municipality_name=place.municipality_name,
            localities=_localities(soup),
        )

    def report_refs(self, network: DistributionNetwork) -> list[ReportRef]:
        return self._ref_cache.get(network.source_ref, [])

    # -- one Report ---------------------------------------------------------------------

    def report_url(self, network: DistributionNetwork, document_id: str) -> str:
        place = self._places[network.source_ref]
        return Request.get(
            BASE + "detalleBoletin.do",
            {
                "idBoletin": document_id,
                "idRed": network.source_ref,
                "codMunicipio": place.sinac_municipality,
                "codProvincia": place.province,
            },
        ).url

    def report(self, network: DistributionNetwork, ref: ReportRef) -> Report:
        url = self.report_url(network, ref.source_ref)
        html = self._get_html(Request.get(url))
        retrieved_at = self._clock().astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        return parse_report(html, network_id=network.id, document_id=ref.source_ref, url=url, retrieved_at=retrieved_at)


def _listed_reports(soup: BeautifulSoup) -> list[ReportRef]:
    for fieldset in soup.find_all("fieldset"):
        legend = fieldset.find("legend")
        if legend is None or not _fold(legend.get_text()).startswith("analisis de completo"):
            continue
        refs = []
        for row in fieldset.find_all("tr"):
            link = row.find("a", href=re.compile(r"verDetalle\("))
            cell = row.find("td")
            if link is None or cell is None:
                continue
            ref = re.search(r"\((\d+)\)", link["href"]).group(1)
            refs.append(ReportRef(id=f"{SOURCE.id}:{ref}", source_ref=ref, sampled_at=_sinac_date(cell.get_text())))
        return refs
    return []


def _population(text: str) -> int | None:
    digits = _clean(text).replace(".", "")
    return int(digits) if digits.isdigit() else None


def _localities(soup: BeautifulSoup) -> tuple[Locality, ...]:
    supplied: dict[str, Locality] = {}
    for fieldset in soup.find_all("fieldset"):
        legend = fieldset.find("legend")
        if legend is None or _fold(legend.get_text()) != "suministro":
            continue
        for row in fieldset.find_all("tr"):
            cells = [td.get_text() for td in row.find_all("td")]
            if len(cells) != 3:
                continue
            cells = [_place_name(cells[0])] + [_clean(c) for c in cells[1:]]
            if cells[0]:
                share = parse_number(cells[2])
                supplied[cells[0]] = Locality(cells[0], _population(cells[1]), share)
    listed: list[str] = []
    for row in soup.find_all("tr"):
        cells = row.find_all("td")
        if len(cells) == 2 and _fold(cells[0].get_text()) == "localidades abastecidas":
            listed = [_place_name(s) for s in cells[1].stripped_strings if _clean(s)]
            break
    names = listed + [n for n in supplied if n not in listed]
    return tuple(supplied.get(n, Locality(n)) for n in names)


def _header(soup: BeautifulSoup) -> dict[str, list[str]]:
    fields: dict[str, list[str]] = {}
    for row in soup.find_all("tr"):
        cells = row.find_all("td")
        if len(cells) == 2:
            fields.setdefault(_fold(cells[0].get_text()), [_clean(s) for s in cells[1].stripped_strings])
    return fields


def parse_report(html: str, *, network_id: str, document_id: str, url: str, retrieved_at: str) -> Report:
    soup = BeautifulSoup(html, "lxml")
    if f"digo: {document_id}" not in soup.get_text():
        raise FetchError(f"analysis {document_id}: unexpected page")
    header = _header(soup)
    sampled_at = _sinac_date(" ".join(header.get("fecha de toma", [""])))
    laboratories = tuple(header.get("laboratorio/s", []))
    sampling_point = " ".join(header.get("punto de muestreo", [])) or None
    supply_zone = " ".join(header.get("zona abastecimiento", [])) or None
    provenance = Provenance(
        source_id=SOURCE.id,
        url=url,
        document_id=document_id,
        retrieved_at=retrieved_at,
        sampled_at=sampled_at,
        laboratories=laboratories,
        sampling_point=sampling_point,
        supply_zone=supply_zone,
    )
    measurements: dict[str, Measurement] = {}
    notes: list[str] = []
    for row in soup.find_all("tr"):
        cells = row.find_all("td", recursive=False) or row.find_all("td")
        if len(cells) < 3:
            continue
        name, raw_value, raw_unit = (_clean(c.get_text()) for c in cells[:3])
        parameter = parameter_for(name)
        if parameter is None:
            continue
        if parameter in measurements:
            notes.append(f"{name}: duplicate of {measurements[parameter].original.name}, ignored")
            continue
        original = Original(name=name, value=raw_value, unit=raw_unit)
        number = parse_number(raw_value)
        if number is None or number == 0:  # SINAC prints 0 for a Parameter it did not quantify
            measurements[parameter] = Measurement(parameter, None, UNITS[parameter], original, provenance)
            continue
        try:
            value, unit = normalize(parameter, number, raw_unit)
        except UnknownUnit:
            notes.append(f"{name}: unknown unit {raw_unit!r}, ignored")
            continue
        measurements[parameter] = Measurement(parameter, value, unit, original, provenance)
    return Report(
        id=f"{SOURCE.id}:{document_id}",
        source_id=SOURCE.id,
        network_id=network_id,
        sampled_at=sampled_at,
        sampling_point=sampling_point,
        laboratories=laboratories,
        provenance=provenance,
        measurements=tuple(measurements.values()),
        notes=tuple(notes),
    )
