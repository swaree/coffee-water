// Pure interpretation of the snapshot for the interface. Nothing here invents a value:
// everything shown comes from one Report of one Distribution Network.

import { formatNumber, t } from "./i18n";
import type { Municipality, Network, Snapshot } from "./types";

export type HardnessUnit = "ppm" | "dh" | "f";

const PER_UNIT: Record<HardnessUnit, number> = { ppm: 1, dh: 17.848, f: 10 };

/** Convert ppm as CaCO3 for display. Selector distances never use this. */
export function fromPpm(ppm: number, unit: HardnessUnit): number {
  return ppm / PER_UNIT[unit];
}

export function toPpm(value: number, unit: HardnessUnit): number {
  return value * PER_UNIT[unit];
}

export const HARDNESS_QUANTITIES = new Set([
  "general_hardness",
  "calcium_hardness",
  "magnesium_hardness",
  "alkalinity",
  "carbonate_hardness",
  "permanent_hardness",
]);

export interface Point {
  network: Network;
  gh: number; // ppm as CaCO3
  kh: number; // Alkalinity, ppm as CaCO3
}

export function chartPoint(network: Network): Point | null {
  const r = network.current_report;
  if (!r) return null;
  const gh = r.derived.general_hardness?.value;
  const kh = r.derived.alkalinity?.value;
  if (gh === undefined || kh === undefined) return null;
  return { network, gh, kh };
}

export interface Filters {
  maxAgeYears: number | null; // null: no age filter
  requireSecondary: boolean;
}

export function reportAgeYears(sampledAt: string, reference: string): number {
  const ms = Date.parse(reference) - Date.parse(sampledAt.length === 10 ? `${sampledAt}T00:00:00Z` : `${sampledAt}Z`);
  return ms / (365.25 * 24 * 3600 * 1000);
}

/** Networks that pass the filters and have a Current Report (the chart's population). */
export function visibleNetworks(snapshot: Snapshot, filters: Filters): Network[] {
  return snapshot.networks.filter((n) => {
    if (!n.current_report) return false;
    if (filters.requireSecondary && !n.has_secondary) return false;
    if (filters.maxAgeYears !== null && reportAgeYears(n.current_report.sampled_at, snapshot.generated_at) > filters.maxAgeYears)
      return false;
    return true;
  });
}

export interface Nearest {
  network: Network;
  distance: number; // ppm as CaCO3, straight line in the GH/KH plane
  point: Point;
}

export function nearest(networks: Network[], gh: number, kh: number, count: number): Nearest[] {
  const out: Nearest[] = [];
  for (const network of networks) {
    const point = chartPoint(network);
    if (!point) continue;
    out.push({ network, point, distance: Math.hypot(point.gh - gh, point.kh - kh) });
  }
  out.sort((a, b) => a.distance - b.distance || a.network.id.localeCompare(b.network.id));
  return out.slice(0, Math.max(0, count));
}

/** Optimal mode: Compliant or Partially Compliant with any (or every) active Water Target. */
export function optimalNetworks(networks: Network[], activeTargets: string[], requireAll: boolean): Network[] {
  if (activeTargets.length === 0) return [];
  return networks.filter((n) => {
    const ok = activeTargets.map((t) => {
      const status = n.compliance[t]?.status;
      return status === "compliant" || status === "partially_compliant";
    });
    return requireAll ? ok.every(Boolean) : ok.some(Boolean);
  });
}

/** The best status among active targets, for marker styling. */
export function bestStatus(network: Network, activeTargets: string[]): "compliant" | "partially_compliant" | null {
  const statuses = activeTargets.map((t) => network.compliance[t]?.status);
  if (statuses.includes("compliant")) return "compliant";
  if (statuses.includes("partially_compliant")) return "partially_compliant";
  return null;
}

export function fold(text: string): string {
  return text
    .normalize("NFKD")
    .replace(/[̀-ͯ]/g, "")
    .toLowerCase()
    .replace(/\(([^)]+)\)/g, " $1 ")
    .replace(/[^a-z0-9ñ]+/g, " ")
    .trim();
}

export interface SearchHit {
  municipality: Municipality;
  matchedLocality: string | null;
}

/** Hometown search over Municipality and Locality names, as the Source writes them. */
export function search(snapshot: Snapshot, query: string, limit = 12): SearchHit[] {
  const q = fold(query);
  if (q.length < 2) return [];
  const words = q.split(" ");
  const matches = (name: string) => {
    const f = fold(name);
    return words.every((w) => f.includes(w));
  };
  const byId = new Map(snapshot.networks.map((n) => [n.id, n]));
  const hits: { hit: SearchHit; rank: number }[] = [];
  for (const m of snapshot.municipalities) {
    if (matches(m.name)) {
      hits.push({ hit: { municipality: m, matchedLocality: null }, rank: fold(m.name).startsWith(q) ? 0 : 1 });
      continue;
    }
    for (const id of m.networks) {
      const loc = byId.get(id)?.localities.find((l) => matches(l.name));
      if (loc) {
        hits.push({ hit: { municipality: m, matchedLocality: loc.name }, rank: 2 });
        break;
      }
    }
  }
  hits.sort((a, b) => a.rank - b.rank || a.hit.municipality.name.localeCompare(b.hit.municipality.name));
  return hits.slice(0, limit).map((h) => h.hit);
}

/** The chart's two axes: always read from the Current Report, never from older Reports. */
export const CHART_QUANTITIES = new Set(["general_hardness", "alkalinity"]);

export type ColourMode ={ kind: "quantity"; quantity: string } | { kind: "distance"; target: string };

export interface MunicipalityColour {
  value: number;
  network: Network;
  sampledAt: string;
}

/** The value a Municipality is coloured with: always from the network serving the largest
 *  share of its census population, never an average. */
export function municipalityValue(
  snapshot: Snapshot,
  municipality: Municipality,
  mode: ColourMode,
  byId: Map<string, Network>,
): MunicipalityColour | null {
  const network = byId.get(municipality.main_network);
  if (!network) return null;
  if (mode.kind === "quantity" && CHART_QUANTITIES.has(mode.quantity)) {
    // General Hardness and Alkalinity: the Current Report, as on the chart.
    const report = network.current_report;
    const derived = report?.derived[mode.quantity];
    return report && derived ? { value: derived.value, network, sampledAt: report.sampled_at } : null;
  }
  if (mode.kind === "quantity") {
    // Single-Parameter maps: the latest Report containing that Parameter (ADR-0001: one
    // Report per value, shown with its own date).
    const latest = network.latest[mode.quantity];
    return latest ? { value: latest.value, network, sampledAt: latest.sampled_at } : null;
  }
  const target = snapshot.targets.find((t) => t.id === mode.target);
  const point = chartPoint(network);
  if (!target || !point) return null;
  const ideal = targetIdeal(target);
  if (!ideal) return null;
  return { value: Math.hypot(point.gh - ideal.gh, point.kh - ideal.kh), network, sampledAt: network.current_report!.sampled_at };
}

/** A colour-map value as text, in the chosen hardness unit where it is a hardness. */
export function colourValueText(snapshot: Snapshot, mode: ColourMode, value: number, unit: HardnessUnit): string {
  if (mode.kind === "distance" || HARDNESS_QUANTITIES.has(mode.quantity)) {
    return `${formatNumber(fromPpm(value, unit), unit === "ppm" ? 0 : 1)} ${t(`units.${unit}`)}`;
  }
  if (mode.quantity === "ph") return `pH ${formatNumber(value, 1)}`;
  return `${formatNumber(value, 0)} ${snapshot.quantities[mode.quantity]?.unit ?? ""}`;
}

export function targetArea(target: Snapshot["targets"][number]) {
  const gh = target.limits.find((l) => l.quantity === "general_hardness");
  const kh = target.limits.find((l) => l.quantity === "alkalinity");
  if (!gh || !kh) return null;
  return { gh: [gh.min, gh.max] as [number, number], kh: [kh.min, kh.max] as [number, number] };
}

export function targetIdeal(target: Snapshot["targets"][number]) {
  const gh = target.limits.find((l) => l.quantity === "general_hardness");
  const kh = target.limits.find((l) => l.quantity === "alkalinity");
  if (gh?.ideal === undefined || kh?.ideal === undefined) return null;
  return { gh: gh.ideal, kh: kh.ideal };
}
