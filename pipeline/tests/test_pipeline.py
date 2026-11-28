"""Seam 1: ingestion pipeline end to end, from saved SINAC pages to the snapshot."""

from __future__ import annotations

import shutil

import pytest

from conftest import FIXTURES, GEOGRAPHY, TARGETS
from coffee_water.targets import load_targets


def test_general_hardness_is_derived_from_calcium_and_magnesium_of_one_report(default_run):
    # Barcelona network 57, analysis 19083036: Ca 108 mg/L, Mg 38 mg/L, published 427.
    run = default_run
    latest = run.network("57")["latest"]["general_hardness"]
    assert latest["report_id"] == "es-sinac:19083036"
    assert latest["value"] == pytest.approx(426, abs=0.5)
    assert not [d for d in run.summary["discrepancies"] if d["report"] == "es-sinac:19083036"]


def test_a_zero_for_a_major_ion_is_not_quantified_never_zero(default_run):
    # Alcalá's newest complete analysis (29/07/2026) prints "Sulfato 0 mg/L"; the 27/05/2026
    # one prints 22 mg/L. The zero is missing data, so the latest sulphate is the 22.
    run = default_run
    sulphate = run.network("3304")["latest"]["sulphate"]
    assert sulphate["value"] == 22
    assert sulphate["sampled_at"].startswith("2026-05-27")
    every_latest = [v["value"] for n in run.snapshot["networks"] for v in n["latest"].values()]
    assert 0 not in every_latest


def test_current_report_is_the_newest_report_with_every_essential_parameter(default_run):
    # Valencia network 180 has two complete analyses sampled on 01/10/2026; both carry
    # calcium, magnesium, total alkalinity and pH. The later-published one (19022216) wins.
    network = default_run.network("180")
    report = network["current_report"]
    assert report["id"] == "es-sinac:19022216"
    assert report["sampled_at"] == "2026-10-01"
    assert report["derived"]["general_hardness"]["value"] == pytest.approx(2.497 * 110 + 4.118 * 40, abs=0.01)
    assert report["derived"]["general_hardness"]["inputs"] == ["calcium", "magnesium"]
    # Alkalinity comes from the published total alkalinity, as bicarbonate is not published.
    assert report["derived"]["alkalinity"] == {
        "value": 220.0,
        "unit": "ppm CaCO3",
        "formula": "published total alkalinity",
        "inputs": ["total_alkalinity"],
    }
    assert report["measurements"]["calcium"]["original"] == {"name": "Calcio", "value": "110", "unit": "mg/L"}


def test_current_report_carries_provenance_back_to_the_source_document(default_run):
    report = default_run.network("180")["current_report"]
    assert report["provenance"] == {
        "source": "es-sinac",
        "url": "https://sinac.sanidad.gob.es/CiudadanoWeb/ciudadano/detalleBoletin.do"
        "?idBoletin=19022216&idRed=180&codMunicipio=46250&codProvincia=46",
        "document_id": "19022216",
        "retrieved_at": "2026-11-28T12:00:00Z",
    }
    assert report["sampling_point"] == "FTE BEBEDERO 17001. JARDÍN IGLESIA"
    assert report["laboratories"] and report["supply_zone"]


def test_network_without_a_qualifying_report_is_kept_for_search_but_not_judged(default_run):
    # No complete analysis of Alcalá's network publishes calcium or magnesium.
    network = default_run.network("3304")
    assert network["current_report"] is None
    assert network["no_current_report_reason"] == "missing_essential"
    assert network["compliance"] == {}
    assert default_run.municipality("28005")["networks"] == ["es-sinac:3304"]


def test_reports_are_never_combined_into_one_point(default_run):
    # Valencia network 9718: its 2026 analysis has alkalinity but no calcium or magnesium,
    # its 2022 analysis has calcium and magnesium but no alkalinity. Neither qualifies, and
    # the two are never mixed into a GH/KH point.
    network = default_run.network("9718")
    assert network["current_report"] is None
    assert network["latest"]["alkalinity"]["sampled_at"].startswith("2026")
    assert network["latest"]["general_hardness"]["sampled_at"].startswith("2022")


def test_a_network_with_only_old_data_keeps_it_with_its_date(default_run):
    # Murcia's La Ladera network: SINAC lists analyses from 2010 to 2017 only.
    network = default_run.network("9739")
    assert network["report_count"] == 8
    assert network["latest"]["calcium"]["sampled_at"].startswith("2017-04-07")


def test_tds_is_never_taken_from_conductivity(default_run):
    report = default_run.network("180")["current_report"]
    assert "conductivity" in report["measurements"]
    assert "tds" not in report["measurements"]
    limits = {l["quantity"]: l for l in default_run.network("180")["compliance"]["scaa-2009"]["limits"]}
    assert limits["tds"]["status"] == "unknown"


def test_compliance_is_judged_limit_by_limit_against_scaa_2009(default_run):
    compliance = default_run.network("180")["compliance"]["scaa-2009"]
    assert compliance["status"] == "non_compliant"
    assert {l["quantity"]: l["status"] for l in compliance["limits"]} == {
        "general_hardness": "fail",
        "alkalinity": "fail",
        "tds": "unknown",
        "ph": "fail",
    }
    assert compliance["target_values"] == [{"quantity": "sodium", "target": 10, "value": 52.0}]


def test_partially_compliant_when_tds_is_unknown_and_everything_else_passes(run_pipeline):
    # Network 180's Current Report: GH 439, alkalinity 220, pH 7.7 and no TDS.
    run = run_pipeline(targets_dir=FIXTURES / "targets-wide")
    compliance = run.network("180")["compliance"]["hard-water-test"]
    assert compliance["status"] == "partially_compliant"
    assert [l["status"] for l in compliance["limits"]] == ["pass", "pass", "unknown", "pass"]


def test_localities_are_matched_to_ine_entities_and_osm_coordinates(default_run):
    localities = {l["name"]: l for l in default_run.network("3304")["localities"]}
    soto = localities["SOTO DE LA CIUDAD Y GERAFIN"]
    assert soto["entity_code"] == "28005000799"
    assert soto["coordinates"] == pytest.approx([-3.414733, 40.46289], abs=1e-4)
    # The article-suffix form "ORUGA (LA)" matches INE and OSM's "La Oruga".
    assert localities["ORUGA (LA)"]["entity_code"] == "28005000699"
    assert localities["ALCALÁ DE HENARES"]["census_population"] == 200323


def test_unmatched_localities_are_logged_and_fixable_by_override(run_pipeline, tmp_path):
    run = run_pipeline()
    unmatched = [u["locality"] for u in run.summary["unmatched_localities"] if u["network"] == "es-sinac:3304"]
    assert unmatched == ["CENTRO DE INVESTIGACIÓN AGRARIA"]

    geography = tmp_path / "geography"
    shutil.copytree(GEOGRAPHY, geography)
    (geography / "es" / "overrides.yaml").write_text(
        "- municipality: '28005'\n"
        "  locality: CENTRO DE INVESTIGACIÓN AGRARIA\n"
        "  coordinates: [-3.30, 40.52]\n"
        "  note: test override\n",
        encoding="utf-8",
    )
    fixed = run_pipeline(geography=geography, store_path=tmp_path / "second.sqlite", output_dir=tmp_path / "second")
    centre = next(l for l in fixed.network("3304")["localities"] if l["name"] == "CENTRO DE INVESTIGACIÓN AGRARIA")
    assert centre["coordinates"] == [-3.30, 40.52]
    assert "CENTRO DE INVESTIGACIÓN AGRARIA" not in [u["locality"] for u in fixed.summary["unmatched_localities"]]


def test_a_network_with_no_located_locality_still_reaches_chart_and_search(run_pipeline, tmp_path):
    geography = tmp_path / "geography"
    shutil.copytree(GEOGRAPHY, geography)
    (geography / "es" / "places.csv").write_text("code,lon,lat,osm_id,name\n", encoding="utf-8")
    run = run_pipeline(geography=geography)
    network = run.network("180")
    assert all(l["coordinates"] is None for l in network["localities"])
    assert network["current_report"] is not None
    assert "es-sinac:180" in run.municipality("46250")["networks"]


def test_municipality_colour_comes_from_the_most_populous_network(default_run):
    # Barcelona: Zona D serves 513,538 people, Zona B 71,325 and Zona E 64,192.
    barcelona = default_run.municipality("08019")
    assert barcelona["networks"] == ["es-sinac:57", "es-sinac:68", "es-sinac:76"]
    assert barcelona["main_network"] == "es-sinac:68"
    assert barcelona["name"] == "BARCELONA"


def test_an_older_qualifying_report_is_used_when_the_newest_lacks_essential_parameters(default_run):
    # Sagunto network 21339: its newest complete analysis has no calcium, magnesium or
    # alkalinity, so the Current Report falls back to the 12/05/2021 analysis.
    network = default_run.network("21339")
    newest = max(v["sampled_at"] for v in network["latest"].values())
    assert network["current_report"]["id"] == "es-sinac:11120113"
    assert network["current_report"]["sampled_at"].startswith("2021-05-12")
    assert newest > network["current_report"]["sampled_at"]


def test_a_discrepancy_is_recorded_but_our_general_hardness_prevails(default_run):
    # Valencia analysis 15937171 publishes "Dureza total (CaCO3) 43 mg/L" next to Ca 120 and
    # Mg 35 (our GH ≈ 444). The published figure is only a cross-check.
    discrepancy = next(d for d in default_run.summary["discrepancies"] if d["report"] == "es-sinac:15937171")
    assert discrepancy["quantity"] == "general_hardness"
    assert discrepancy["published"] == 43
    assert discrepancy["derived"] == pytest.approx(2.497 * 120 + 4.118 * 35, abs=0.01)
    # A published hardness in French degrees (44 °f = 440 ppm) within 10 % is no Discrepancy.
    assert not [d for d in default_run.summary["discrepancies"] if d["report"] == "es-sinac:18925160"]


def test_every_water_target_file_in_the_repository_is_valid():
    targets = load_targets(TARGETS)
    scaa = next(t for t in targets if t["id"] == "scaa-2009")
    assert [l["quantity"] for l in scaa["limits"]] == ["general_hardness", "alkalinity", "tds", "ph"]
    assert scaa["limits"][1]["interpretation"]["fields"] == ["min", "max"]


def test_alkalinity_is_derived_from_bicarbonate_when_it_is_published(default_run):
    # Murcia La Ladera, 07/04/2017: "I: Bicarbonato 114 mg/L" -> 0.820 × 114 ppm as CaCO3.
    latest = default_run.network("9739")["latest"]
    assert latest["bicarbonate"]["value"] == 114
    assert latest["alkalinity"]["value"] == pytest.approx(0.820 * 114, abs=0.01)
    assert latest["alkalinity"]["report_id"] == latest["bicarbonate"]["report_id"]
