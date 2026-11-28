// The snapshot contract (schema/snapshot.schema.json). The web app reads nothing else.

export type ComplianceStatus = "compliant" | "partially_compliant" | "non_compliant";
export type LimitStatus = "pass" | "fail" | "unknown";

export interface Source {
  id: string;
  country: string;
  name: string;
  url: string;
  attribution: string;
}

export interface Limit {
  quantity: string;
  min: number;
  max: number;
  ideal?: number;
  as_stated: string;
  interpretation?: { fields?: string[]; reason: string };
}

export interface TargetValue {
  quantity: string;
  value: number;
  as_stated?: string;
  note?: string;
}

export interface Citation {
  role?: string;
  text: string;
  url?: string | null;
  doi?: string;
  verified?: boolean;
}

export interface WaterTarget {
  id: string;
  name: string;
  edition: string;
  citations: Citation[];
  limits: Limit[];
  target_values: TargetValue[];
  excluded: { what: string; reason: string }[];
}

export interface Measurement {
  value: number | null;
  unit: string;
  status: "quantified" | "not_quantified";
  original: { name: string; value: string; unit: string };
}

export interface DerivedValue {
  value: number;
  unit: string;
  formula: string;
  inputs: string[];
}

export interface Report {
  id: string;
  source: string;
  sampled_at: string;
  sampling_point: string | null;
  supply_zone: string | null;
  laboratories: string[];
  provenance: { source: string; url: string; document_id: string; retrieved_at: string };
  measurements: Record<string, Measurement>;
  derived: Record<string, DerivedValue>;
  discrepancies: unknown[];
}

export interface Locality {
  name: string;
  entity_code: string | null;
  coordinates: [number, number] | null;
  census_population: number | null;
  population_share: number | null;
}

export interface Compliance {
  status: ComplianceStatus;
  limits: { quantity: string; status: LimitStatus; value: number | null; min: number; max: number }[];
  target_values: { quantity: string; target: number; value: number | null }[];
}

export interface LatestValue {
  value: number;
  report_id: string;
  sampled_at: string;
  url: string | null;
}

export interface Network {
  id: string;
  source: string;
  source_ref: string;
  name: string;
  country: string;
  municipality: { code: string; name: string };
  other_municipalities: { code: string; name: string }[];
  localities: Locality[];
  census_population: number;
  report_count: number;
  current_report: Report | null;
  no_current_report_reason: null | "no_reports" | "missing_essential";
  has_secondary: boolean;
  latest: Record<string, LatestValue>;
  compliance: Record<string, Compliance>;
}

export interface Municipality {
  code: string;
  country: string;
  name: string;
  geometry: string;
  networks: string[];
  main_network: string;
}

export interface Snapshot {
  format: "coffee-water-snapshot";
  version: 1;
  generated_at: string;
  sources: Source[];
  quantities: Record<string, { unit: string }>;
  targets: WaterTarget[];
  municipalities: Municipality[];
  networks: Network[];
}
