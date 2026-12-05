"""Seam 1 (continued): history in the canonical store, publish safety, input validation and
rules that span several Sources."""

from __future__ import annotations

import json
import shutil
from dataclasses import replace
from pathlib import Path

import pytest
from bs4 import BeautifulSoup

from conftest import GEOGRAPHY, NOW, SCOPE, SINAC_FIXTURES, TARGETS
from coffee_water.geography import Geography
from coffee_water.pipeline import SourceSummary, export_and_publish
from coffee_water.adapters.sinac import SinacAdapter, decode
from coffee_water.fetch import FixtureFetcher
from coffee_water.model import ReportRef, SourceInfo
from coffee_water.store import Store
from coffee_water.targets import TargetValidationError

OUTAGE_PAGE = "<html><body><p>Se ha producido un problema técnico. Inténtelo más tarde.</p></body></html>".encode()
UTILITY = SourceInfo("aguas-test", "ES", "Test utility", "https://example.org", "Test utility", national=False)


def _fixture_key(*fragments: str) -> str:
    keys = [k for k in FixtureFetcher(SINAC_FIXTURES).keys() if all(f in k for f in fragments)]
    assert len(keys) == 1, keys
    return keys[0]


def _fixture_body(key: str) -> bytes:
    index = json.loads((SINAC_FIXTURES / "index.json").read_text(encoding="utf-8"))
    return (SINAC_FIXTURES / index[key]).read_bytes()


def _sinac(fetcher: FixtureFetcher | None = None) -> SinacAdapter:
    return SinacAdapter(fetcher or FixtureFetcher(SINAC_FIXTURES), SCOPE, clock=lambda: NOW)


def test_reports_already_stored_are_skipped_on_later_runs(run_pipeline, tmp_path):
    store = tmp_path / "store.sqlite"
    first = run_pipeline(store_path=store)
    fetcher = FixtureFetcher(SINAC_FIXTURES)
    second = run_pipeline(store_path=store, output_dir=tmp_path / "second", adapters=[_sinac(fetcher)])
    assert first.summary["collection"][0]["reports_added"] == 98
    assert second.summary["collection"][0]["reports_added"] == 0
    assert second.summary["collection"][0]["reports_already_stored"] == 98
    assert fetcher.requests_made > 0
    assert not [k for k in fetcher.requested if "detalleBoletin.do" in k]  # no analysis fetched again


def test_every_report_ever_seen_is_kept_after_the_source_stops_listing_it(run_pipeline, tmp_path):
    store = tmp_path / "store.sqlite"
    run_pipeline(store_path=store)
    # SINAC now lists only the newest complete analysis of Alcalá's network.
    key = _fixture_key("DetalleRed", "idRed=3304")
    soup = BeautifulSoup(decode(_fixture_body(key)), "lxml")
    completes = next(
        f for f in soup.find_all("fieldset") if f.find("legend") and "completo" in f.find("legend").get_text()
    )
    for row in [r for r in completes.find_all("tr") if r.find("a")][1:]:
        row.decompose()
    later = run_pipeline(store_path=store, output_dir=tmp_path / "later", overrides={key: str(soup).encode()})
    assert later.summary["collection"][0]["reports_listed"] == 89
    assert later.network("3304")["report_count"] == 10


def test_a_source_outage_does_not_replace_the_published_snapshot(run_pipeline, tmp_path):
    site = tmp_path / "site"
    assert run_pipeline(output_dir=site).published
    before = (site / "snapshot.json").read_bytes()

    entry = _fixture_key("GET ", "informacionAbastecimientoActionEntrada.do")
    down = run_pipeline(output_dir=site, store_path=tmp_path / "fresh.sqlite", overrides={entry: OUTAGE_PAGE})
    assert not down.published
    assert "failed" in down.summary["publish_decision"]
    assert (site / "snapshot.json").read_bytes() == before


def test_a_partial_collection_does_not_replace_the_published_snapshot(run_pipeline, tmp_path):
    site = tmp_path / "site"
    run_pipeline(output_dir=site)
    before = (site / "snapshot.json").read_bytes()
    # Every Valencia network page now answers "problema técnico".
    overrides = {
        k: OUTAGE_PAGE for k in FixtureFetcher(SINAC_FIXTURES).keys() if "DetalleRed" in k and "codMunicipio=46250" in k
    }
    partial = run_pipeline(output_dir=site, store_path=tmp_path / "fresh.sqlite", overrides=overrides)
    assert not partial.published
    assert len(partial.summary["collection"][0]["errors"]) == 4
    assert (site / "snapshot.json").read_bytes() == before


def test_a_municipality_list_that_cannot_be_read_makes_the_run_partial(run_pipeline, tmp_path):
    site = tmp_path / "site"
    run_pipeline(output_dir=site)
    before = (site / "snapshot.json").read_bytes()
    # SINAC fails on the municipality list of one province (Murcia): one error, but an
    # unknown number of networks is missing.
    murcia = _fixture_key("cargarComboMunicipiosAction.do", "id=30")
    partial = run_pipeline(output_dir=site, store_path=tmp_path / "fresh.sqlite", overrides={murcia: OUTAGE_PAGE})
    assert partial.summary["collection"][0]["incomplete"] is True
    assert not partial.published
    assert (site / "snapshot.json").read_bytes() == before


def test_an_invalid_water_target_stops_the_run_before_any_request(run_pipeline, tmp_path):
    targets = tmp_path / "targets"
    shutil.copytree(TARGETS, targets)
    (targets / "broken.yaml").write_text(
        "id: broken\nname: Broken\nedition: 1\ncitations: []\n"
        "limits:\n  - quantity: chlorine\n    min: 0\n    max: 0\n    as_stated: none\n",
        encoding="utf-8",
    )
    fetcher = FixtureFetcher(SINAC_FIXTURES)
    with pytest.raises(TargetValidationError) as error:
        run_pipeline(targets_dir=targets, adapters=[_sinac(fetcher)])
    assert "unknown quantity 'chlorine'" in str(error.value)
    assert "citation" in str(error.value)
    assert fetcher.requests_made == 0
    assert not (tmp_path / "site" / "snapshot.json").exists()


class _ReplayingSource:
    """A second Source for tests: republishes chosen Reports, possibly altered."""

    errors: list[str] = []
    incomplete = False

    def __init__(self, source, networks, reports):
        self.source = source
        self._networks = networks
        self._reports = reports

    def networks(self):
        return iter(self._networks)

    def report_refs(self, network):
        return [ReportRef(r.id, r.id, r.sampled_at) for r in self._reports if r.network_id == network.id]

    def report(self, network, ref):
        return next(r for r in self._reports if r.id == ref.id)


def _stored(store_path: Path, report_id: str):
    with Store(store_path) as store:
        report = next(r for r in store.reports() if r.id == report_id)
        network = next(n for n in store.networks() if n.id == report.network_id)
    return network, report


def test_a_measurement_without_provenance_is_rejected(run_pipeline, tmp_path):
    run_pipeline(store_path=tmp_path / "seed.sqlite", output_dir=tmp_path / "seed")
    network, report = _stored(tmp_path / "seed.sqlite", "es-sinac:19022216")
    stripped = replace(
        report,
        id="aguas-test:1",
        source_id="aguas-test",
        measurements=tuple(replace(m, provenance=None) if m.parameter == "calcium" else m for m in report.measurements),
    )
    run = run_pipeline(adapters=[_sinac(), _ReplayingSource(UTILITY, [network], [stripped])])
    assert run.summary["collection"][1]["reports_rejected"] == [
        {"report": "aguas-test:1", "network": "es-sinac:180", "reason": "measurement without provenance: calcium"}
    ]
    with Store(tmp_path / "store.sqlite") as store:
        assert not store.has_report("aguas-test:1")


def test_duplicate_reports_across_sources_keep_the_national_copy(run_pipeline, tmp_path):
    run_pipeline(store_path=tmp_path / "seed.sqlite", output_dir=tmp_path / "seed")
    network, report = _stored(tmp_path / "seed.sqlite", "es-sinac:19022216")
    # A utility republishes the same analysis (same Sampling Point, date and laboratory)
    # with a different calcium figure. Its id sorts before the SINAC copy.
    copy = replace(
        report,
        id="aguas-test:19022216",
        source_id="aguas-test",
        measurements=tuple(replace(m, value=999.0) if m.parameter == "calcium" else m for m in report.measurements),
    )
    run = run_pipeline(adapters=[_ReplayingSource(UTILITY, [network], [copy]), _sinac()])
    current = run.network("180")["current_report"]
    assert current["id"] == "es-sinac:19022216"
    assert current["measurements"]["calcium"]["value"] == 110
    assert run.summary["duplicate_reports"] == [{"dropped": "aguas-test:19022216", "kept": "es-sinac:19022216"}]


def test_a_partial_collection_can_be_exported_as_a_labelled_preview(run_pipeline, tmp_path):
    # Every Valencia network page fails: the run is partial and is not published...
    overrides = {
        k: OUTAGE_PAGE for k in FixtureFetcher(SINAC_FIXTURES).keys() if "DetalleRed" in k and "codMunicipio=46250" in k
    }
    store = tmp_path / "store.sqlite"
    partial = run_pipeline(store_path=store, output_dir=tmp_path / "site", overrides=overrides)
    assert not partial.published
    # ...but an explicit preview export writes it anyway and says why it is only a preview.
    collection = [SourceSummary(**partial.summary["collection"][0])]
    with Store(store) as s:
        preview = export_and_publish(
            [s], TARGETS, Geography.load(GEOGRAPHY), tmp_path / "preview", lambda: NOW, collection, preview=True
        )
    assert preview.summary["preview"] is True
    assert preview.summary["published"] is True
    assert "partial" in preview.summary["publish_decision"]
    written = json.loads((tmp_path / "preview" / "snapshot.json").read_text(encoding="utf-8"))
    assert "es-sinac:3304" in [n["id"] for n in written["networks"]]


def test_a_collection_can_be_limited_to_one_province(run_pipeline):
    # Regions too big for one job are collected province by province. Valencia (INE 46) only:
    # the recorded Barcelona, Alicante and Castellón lists are walked past, not collected.
    valencia = replace(SCOPE, provinces=frozenset({"46"}))
    run = run_pipeline(adapters=[SinacAdapter(FixtureFetcher(SINAC_FIXTURES), valencia, clock=lambda: NOW)])
    municipalities = {n["municipality"]["code"] for n in run.snapshot["networks"]}
    assert municipalities == {"46250", "46220"}
