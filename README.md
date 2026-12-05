# coffee-water

Tap water parameters database and application to coffee brewing.

Coffee Water collects official drinking-water analyses country by country (Spain first,
through SINAC) and reads them against published coffee Water Targets (SCAA 2009 first),
without ever inventing a value. Vocabulary: [GLOSSARY.md](GLOSSARY.md). Decisions:
[docs/adr/](docs/adr/).

## How it fits together

```
SINAC ──► pipeline/ (Python) ──► canonical store (SQLite) ──► snapshot.json ──► web/ (static site)
            Adapter, normalization,     every Report ever seen      schema/snapshot.schema.json
            Derived Values, Current
            Report, geocoding, Compliance
```

- **`pipeline/`** collects offline and exports a static snapshot (ADR-0002). Only
  `coffee_water/fetch.py` does network I/O: about one request per second, with an
  identifying User-Agent.
- **`schema/snapshot.schema.json`** is the only contract between the pipeline and the web
  app.
- **`web/`** is a static TypeScript app (D3 chart, MapLibre map) that reads only
  `data/snapshot.json`. It never contacts a Source.
- **`targets/`** holds one Water Target file per edition, validated on every run.
- **`sources/registry.yaml`** lists candidate Sources per country.
- **`geography/es/overrides.yaml`** fixes Localities the matcher cannot place.

## Pipeline

```sh
cd pipeline
python -m venv .venv && .venv/Scripts/pip install -e ".[dev]"   # .venv/bin on macOS/Linux
pytest                                                           # Seam 1, from saved SINAC pages

coffee-water collect --region 13 --store work/region-13.sqlite --summary work/region-13.json
coffee-water geography --out work/geography/es && cp ../geography/es/overrides.yaml work/geography/es/
coffee-water export --store work/region-13.sqlite --collection-summary work/region-13.json \
  --targets ../targets --geography work/geography --out ../web/public/data --summary work/run-summary.json
```

`export` writes the snapshot only when it is safe to replace the previous one. It refuses
after a failed or partial collection, or when the dataset shrinks sharply (exit code 2).
The run summary lists Reports rejected and why, unmatched Localities, Discrepancies and
Duplicate Reports.

## Web app

```sh
cd web
npm install
npm run geo          # boundaries for the map (Natural Earth, IGN via es-atlas)
npm run dev          # needs public/data/snapshot.json (see export above)
npx playwright install chromium && npm test       # Seam 2, against tests/fixtures/snapshot.json
```

## Automation

- `.github/workflows/ci.yml` runs both test seams on every push and pull request.
- `.github/workflows/ingest.yml` runs monthly. It collects SINAC one region at a time,
  keeps each region's store and latest summary in the `data-store` release, exports, and
  deploys to GitHub Pages only when the publish checks pass. Pages must be set to "GitHub
  Actions" in the repository settings.
- To collect only some regions, use "Run workflow" with `regions`, for example `1-6` or
  `1,2,9` (`gh workflow run ingest.yml -f regions=1-6`). Publishing always judges all 19
  regions by their latest summary, so runs over different regions add up to one ingestion.
  `regions=none` collects nothing and only exports and publishes what is already stored.
- Regions too big for one job (Andalucía, Castilla y León) are collected province by
  province; `.github/scripts/collection_units.py` lists them. The CLI takes the same scope:
  `coffee-water collect --region 1 --province 04 ...`.
- `.github/workflows/preview.yml` deploys the site from the stores as they stand, with a
  banner saying the data is incomplete. It sends no request to any Source.
- Reference geography (INE entities, OpenStreetMap `ref:ine`) takes about 20 minutes to
  download, so `.github/actions/geography` caches it in the `data-store` release and reuses
  it for 90 days; tick `refresh_geography` on "Run workflow" to download it again sooner.

## Data and attribution

Fuente: SINAC – Ministerio de Sanidad. Locality positions © OpenStreetMap contributors
(ODbL). Municipal boundaries © Instituto Geográfico Nacional (CC BY 4.0), via [martgnz/es-atlas](https://github.com/martgnz/es-atlas).
This project is not affiliated with any Source.
