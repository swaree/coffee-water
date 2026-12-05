"""Collection units for the ingestion workflow.

One job per SINAC region, except regions too big to collect within one job's time limit,
which are split into one job per province. Every unit writes its own summary,
`summary-region-<unit id>.json`, and publishing needs one for every unit.

  python collection_units.py plan "1-6"   -> GitHub output line: units=[{...}, ...]
  python collection_units.py expected     -> every unit id, one per line
"""

from __future__ import annotations

import json
import sys

REGION_COUNT = 19  # SINAC codComunidad values 1..19

# Regions that did not finish within one ~5 h job (INE province codes, as SINAC lists them).
SPLIT_BY_PROVINCE = {
    "1": ["04", "11", "14", "18", "21", "23", "29", "41"],  # Andalucía
    "8": ["05", "09", "24", "34", "37", "40", "42", "47", "49"],  # Castilla y León
}


def parse_regions(spec: str) -> list[str]:
    spec = spec.strip().lower()
    if spec == "none":  # publish only
        return []
    if spec in ("", "all"):
        return [str(r) for r in range(1, REGION_COUNT + 1)]
    chosen: set[int] = set()
    for part in spec.replace(" ", "").split(","):
        lo, _, hi = part.partition("-")
        chosen.update(range(int(lo), int(hi or lo) + 1))
    if not chosen or not chosen <= set(range(1, REGION_COUNT + 1)):
        raise SystemExit(f"regions must be 'all', 'none' or between 1 and {REGION_COUNT}: {spec!r}")
    return [str(r) for r in sorted(chosen)]


def units(regions: list[str]) -> list[dict[str, str]]:
    out = []
    for region in regions:
        for province in SPLIT_BY_PROVINCE.get(region, [""]):
            out.append(
                {
                    "id": f"{region}-{province}" if province else region,
                    "region": region,
                    "province": province,
                    "name": f"region {region}, province {province}" if province else f"region {region}",
                }
            )
    return out


if __name__ == "__main__":
    command = sys.argv[1]
    if command == "plan":
        print("units=" + json.dumps(units(parse_regions(sys.argv[2]))))
    elif command == "expected":
        print("\n".join(u["id"] for u in units(parse_regions("all"))))
    else:
        raise SystemExit(f"unknown command {command!r}")
