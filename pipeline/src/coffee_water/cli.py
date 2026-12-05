"""Command line entry points.

  coffee-water collect   --store STORE [--region R ...] [--deadline SECONDS]
  coffee-water export    --store STORE [--store ...] --targets DIR --geography DIR --out DIR
  coffee-water geography --out DIR
  coffee-water record    --fixtures DIR [--municipality CODE ...] [--network ID ...] [--region R ...]
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

from .adapters.sinac import Scope, SinacAdapter
from .fetch import HttpFetcher, RecordingFetcher
from .geography import Geography
from .pipeline import collect, export_and_publish, SourceSummary
from .store import Store


def _scope(args: argparse.Namespace) -> Scope:
    return Scope(
        regions=frozenset(args.region) if args.region else None,
        provinces=frozenset(p.zfill(2) for p in args.province) if args.province else None,
        municipalities=frozenset(args.municipality) if args.municipality else None,
        networks=frozenset(args.network) if args.network else None,
    )


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _log_progress(network, summary) -> None:
    """One line every 25 networks, so a stalled or interrupted job shows where it was."""
    if summary.networks_seen % 25 == 0:
        print(
            f"{_now():%H:%M:%S} {summary.networks_seen} networks (last: municipality {network.municipality_code}), "
            f"{summary.reports_added} Reports added, {summary.reports_already_stored} already stored, "
            f"{len(summary.errors)} Report fetch errors",
            file=sys.stderr,
            flush=True,
        )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="coffee-water")
    sub = parser.add_subparsers(dest="command", required=True)

    c = sub.add_parser("collect", help="walk SINAC and add new Reports to a store")
    c.add_argument("--store", required=True, type=Path)
    c.add_argument("--summary", type=Path, help="write the collection summary (JSON) here")
    c.add_argument("--deadline", type=float, help="stop after this many seconds (resumes next run)")

    e = sub.add_parser("export", help="build the snapshot from stores and publish it if safe")
    e.add_argument("--store", required=True, action="append", type=Path)
    e.add_argument("--targets", required=True, type=Path)
    e.add_argument("--geography", required=True, type=Path)
    e.add_argument("--out", required=True, type=Path)
    e.add_argument("--summary", type=Path)
    e.add_argument("--collection-summary", action="append", type=Path, default=[], help="summaries from collect jobs")
    e.add_argument(
        "--preview",
        action="store_true",
        help="write the snapshot even if the publish checks refuse it (for a site labelled as a preview)",
    )

    g = sub.add_parser("geography", help="download INE entities and OSM ref:ine places for Spain")
    g.add_argument("--out", required=True, type=Path)
    g.add_argument("--province", action="append")

    r = sub.add_parser("record", help="record SINAC fixtures for tests")
    r.add_argument("--fixtures", required=True, type=Path)

    for scoped in (c, r):
        scoped.add_argument("--region", action="append", help="SINAC region (codComunidad)")
        scoped.add_argument("--province", action="append", help="INE province code, e.g. 04 (within --region)")
        scoped.add_argument("--municipality", action="append", help="INE municipality code")
        scoped.add_argument("--network", action="append", help="SINAC network id (idRed)")

    args = parser.parse_args(argv)

    if args.command == "collect":
        adapter = SinacAdapter(HttpFetcher(), _scope(args))
        deadline = time.monotonic() + args.deadline if args.deadline else None
        with Store(args.store) as store:
            summary = collect(adapter, store, _now, deadline, progress=_log_progress)
        text = json.dumps(summary.__dict__, ensure_ascii=False, indent=2)
        if args.summary:
            args.summary.parent.mkdir(parents=True, exist_ok=True)
            args.summary.write_text(text, encoding="utf-8")
        print(text)
        return 1 if summary.failed else 0

    if args.command == "export":
        collection = [SourceSummary(**json.loads(p.read_text(encoding="utf-8"))) for p in args.collection_summary]
        stores = [Store(p) for p in args.store]
        try:
            result = export_and_publish(
                stores,
                args.targets,
                Geography.load(args.geography),
                args.out,
                _now,
                collection,
                summary_path=args.summary,
                preview=args.preview,
            )
        finally:
            for s in stores:
                s.close()
        print(json.dumps({k: result.summary[k] for k in ("published", "preview", "publish_decision", "counts")}, indent=2))
        return 0 if result.published else 2

    if args.command == "geography":
        from .geography_fetch import PROVINCES, fetch_spain

        fetch_spain(HttpFetcher(min_interval=1.0, timeout=900), args.out, args.province or PROVINCES)
        return 0

    if args.command == "record":
        fetcher = RecordingFetcher(HttpFetcher(timeout=180), args.fixtures)
        adapter = SinacAdapter(fetcher, _scope(args))
        for network in adapter.networks():
            refs = adapter.report_refs(network)
            print(network.id, network.name, len(refs), flush=True)
            for ref in refs:
                try:
                    adapter.report(network, ref)
                except Exception as error:  # keep recording the rest
                    print("  failed", ref.id, error, flush=True)
        for error in adapter.errors:
            print("error:", error, flush=True)
        return 0
    return 1


if __name__ == "__main__":
    sys.exit(main())
