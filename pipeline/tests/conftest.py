"""Seam 1: the ingestion pipeline end to end.

Inputs are saved real SINAC pages (served by the fixture-backed fetcher), the Water Target
files and a small saved slice of reference geography. The output is the snapshot. Every
other part of the pipeline runs for real.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pytest

from coffee_water.adapters.sinac import Scope, SinacAdapter
from coffee_water.fetch import FixtureFetcher
from coffee_water.geography import Geography
from coffee_water.pipeline import SNAPSHOT_FILE, run

HERE = Path(__file__).parent
REPO = HERE.parents[1]
FIXTURES = HERE / "fixtures"
SINAC_FIXTURES = FIXTURES / "sinac"
TARGETS = REPO / "targets"
GEOGRAPHY = FIXTURES / "geography"
NOW = datetime(2026, 11, 28, 12, 0, tzinfo=timezone.utc)

# What the fixtures were recorded with (see tests/fixtures/README.md).
SCOPE = Scope(
    regions=frozenset({"9", "10", "13", "14"}),
    municipalities=frozenset({"28005", "28079", "08019", "30030", "46250", "46220"}),
    networks=frozenset({"3304", "244", "57", "68", "76", "9739", "180", "179", "24107", "9718", "21339"}),
)


@dataclass
class Run:
    published: bool
    summary: dict[str, Any]
    output_dir: Path

    @property
    def snapshot(self) -> dict[str, Any]:
        return json.loads((self.output_dir / SNAPSHOT_FILE).read_text(encoding="utf-8"))

    def network(self, source_ref: str) -> dict[str, Any]:
        return next(n for n in self.snapshot["networks"] if n["source_ref"] == source_ref)

    def municipality(self, code: str) -> dict[str, Any]:
        return next(m for m in self.snapshot["municipalities"] if m["code"] == code)


def _execute(
    tmp_path: Path,
    adapters=None,
    targets_dir: Path = TARGETS,
    output_dir: Path | None = None,
    store_path: Path | None = None,
    overrides: dict[str, bytes] | None = None,
    geography: Path = GEOGRAPHY,
) -> Run:
    if adapters is None:
        adapters = [SinacAdapter(FixtureFetcher(SINAC_FIXTURES, overrides), SCOPE, clock=lambda: NOW)]
    out = output_dir or tmp_path / "site"
    result = run(
        adapters=adapters,
        store_path=store_path or tmp_path / "store.sqlite",
        targets_dir=targets_dir,
        geography=Geography.load(geography),
        output_dir=out,
        now=lambda: NOW,
    )
    return Run(result.published, result.summary, out)


@pytest.fixture(scope="module")
def default_run(tmp_path_factory) -> Run:
    """One run over every fixture, shared by tests that only read the snapshot."""
    return _execute(tmp_path_factory.mktemp("default"))


@pytest.fixture
def run_pipeline(tmp_path):
    return lambda **kwargs: _execute(tmp_path, **kwargs)

