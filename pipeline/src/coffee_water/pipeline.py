"""The ingestion pipeline: collect from Sources into the canonical store, export a snapshot,
and publish it only when it is safe to replace the previous one."""

from __future__ import annotations

import json
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterable

from .adapters.base import Adapter
from .fetch import FetchError
from .geography import Geography
from .model import DistributionNetwork, Report
from .quantities import PARAMETERS
from .snapshot import build_snapshot, summary_counts, validate_snapshot
from .store import Store, merged
from .targets import load_targets

SNAPSHOT_FILE = "snapshot.json"


def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class RejectedReport(ValueError):
    pass


def validate_report(report: Report, network_id: str) -> None:
    """Every value comes from a Source: a Report or Measurement without Provenance is rejected."""
    p = report.provenance
    if p is None or not (p.source_id and p.url and p.document_id and p.retrieved_at and p.sampled_at):
        raise RejectedReport("missing provenance")
    if report.network_id != network_id:
        raise RejectedReport(f"belongs to {report.network_id}, listed under {network_id}")
    if not report.sampled_at:
        raise RejectedReport("no sampling date")
    for m in report.measurements:
        if m.provenance is None:
            raise RejectedReport(f"measurement without provenance: {m.parameter}")
        if m.parameter not in PARAMETERS:
            raise RejectedReport(f"unknown parameter {m.parameter}")


@dataclass
class SourceSummary:
    source: str
    networks_seen: int = 0
    reports_listed: int = 0
    reports_added: int = 0
    reports_already_stored: int = 0
    reports_rejected: list[dict[str, str]] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    stopped_at_deadline: bool = False
    incomplete: bool = False  # a whole listing could not be read: networks are missing
    failed: bool = False

    @property
    def error_ratio(self) -> float:
        return len(self.errors) / max(1, self.networks_seen + len(self.errors))


def collect(
    adapter: Adapter,
    store: Store,
    now: Callable[[], datetime],
    deadline: float | None = None,
    progress: Callable[[DistributionNetwork, SourceSummary], None] | None = None,
) -> SourceSummary:
    """Walk one Source and add every Report not stored yet. Never raises for Source trouble:
    failures are recorded in the summary. `progress` is called after each network."""
    summary = SourceSummary(adapter.source.id)
    store.put_source(adapter.source)
    try:
        for network in adapter.networks():
            store.put_network(network, _iso(now()))
            summary.networks_seen += 1
            refs = adapter.report_refs(network)
            summary.reports_listed += len(refs)
            for ref in refs:
                if store.has_report(ref.id):
                    summary.reports_already_stored += 1
                    continue
                try:
                    report = adapter.report(network, ref)
                    validate_report(report, network.id)
                except FetchError as error:
                    summary.errors.append(f"report {ref.id}: {error}")
                    continue
                except RejectedReport as error:
                    summary.reports_rejected.append({"report": ref.id, "network": network.id, "reason": str(error)})
                    continue
                if store.add_report(report, _iso(now())):
                    summary.reports_added += 1
            store.commit()
            if progress is not None:
                progress(network, summary)
            if deadline is not None and time.monotonic() > deadline:
                summary.stopped_at_deadline = True
                break
    except FetchError as error:
        summary.errors.append(f"source: {error}")
        summary.failed = True
    summary.errors[:0] = list(adapter.errors)
    summary.incomplete = adapter.incomplete
    store.commit()
    return summary


@dataclass
class PublishDecision:
    publish: bool
    reason: str


def publish_decision(
    snapshot: dict[str, Any],
    previous: dict[str, Any] | None,
    collection: list[SourceSummary],
    max_error_ratio: float,
    max_shrink: float,
) -> PublishDecision:
    for s in collection:
        if s.failed:
            return PublishDecision(False, f"collection from {s.source} failed")
        if s.incomplete:
            return PublishDecision(False, f"collection from {s.source} was partial (a listing could not be read)")
        if s.stopped_at_deadline:
            return PublishDecision(False, f"collection from {s.source} was partial (stopped at its deadline)")
        if s.error_ratio > max_error_ratio:
            return PublishDecision(False, f"collection from {s.source} was partial ({len(s.errors)} errors)")
    counts = summary_counts(snapshot)
    if counts["networks"] == 0:
        return PublishDecision(False, "the snapshot has no Distribution Networks")
    if previous is not None:
        before = summary_counts(previous)
        for key in ("networks", "networks_with_current_report"):
            if before[key] and counts[key] < before[key] * (1 - max_shrink):
                return PublishDecision(False, f"{key} fell from {before[key]} to {counts[key]}")
    return PublishDecision(True, "ok")


@dataclass
class RunResult:
    published: bool
    summary: dict[str, Any]
    snapshot: dict[str, Any] | None


def export_and_publish(
    stores: Iterable[Store],
    targets_dir: Path,
    geography: Geography,
    output_dir: Path,
    now: Callable[[], datetime],
    collection: list[SourceSummary] | None = None,
    max_error_ratio: float = 0.05,
    max_shrink: float = 0.10,
    summary_path: Path | None = None,
    preview: bool = False,
) -> RunResult:
    """Build the snapshot and write it only if it is safe to replace the published one.
    With `preview`, write it regardless (for a site labelled as a preview); the summary still
    records what the publish checks decided."""
    started = _iso(now())
    targets = load_targets(targets_dir)  # an invalid Water Target stops the run here
    sources, networks, reports = merged(stores)
    snapshot, notes = build_snapshot(sources, networks, reports, targets, geography, generated_at=started)
    validate_snapshot(snapshot)

    output_dir = Path(output_dir)
    previous_path = output_dir / SNAPSHOT_FILE
    previous = json.loads(previous_path.read_text(encoding="utf-8")) if previous_path.exists() else None
    decision = publish_decision(snapshot, previous, collection or [], max_error_ratio, max_shrink)
    written = decision.publish or preview
    if written:
        output_dir.mkdir(parents=True, exist_ok=True)
        tmp = output_dir / (SNAPSHOT_FILE + ".tmp")
        tmp.write_text(json.dumps(snapshot, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        tmp.replace(previous_path)

    summary = {
        "generated_at": started,
        "published": written,
        "preview": preview,
        "publish_decision": decision.reason,
        "counts": summary_counts(snapshot),
        "collection": [asdict(s) for s in collection or []],
        "unmatched_localities": notes.unmatched_localities,
        "discrepancies": notes.discrepancies,
        "duplicate_reports": notes.duplicates,
    }
    if summary_path is not None:
        Path(summary_path).parent.mkdir(parents=True, exist_ok=True)
        Path(summary_path).write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    return RunResult(written, summary, snapshot)


def run(
    adapters: list[Adapter],
    store_path: Path,
    targets_dir: Path,
    geography: Geography,
    output_dir: Path,
    now: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
    summary_path: Path | None = None,
    deadline_seconds: float | None = None,
) -> RunResult:
    """Collect from every Adapter into one store, then export and (maybe) publish."""
    load_targets(targets_dir)  # fail fast, before any request is sent
    deadline = time.monotonic() + deadline_seconds if deadline_seconds else None
    with Store(store_path) as store:
        collection = [collect(adapter, store, now, deadline) for adapter in adapters]
        return export_and_publish([store], targets_dir, geography, output_dir, now, collection, summary_path=summary_path)
