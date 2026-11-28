// The side panel: selector results, hometown search, a Municipality's networks, and one
// network's details (Current Report, Compliance Limit by Limit, Provenance).

import { formatAge, formatDate, formatNumber, t } from "./i18n";
import {
  colourValueText,
  fromPpm,
  HARDNESS_QUANTITIES,
  municipalityValue,
  reportAgeYears,
  search,
  type ColourMode,
  type HardnessUnit,
  type Nearest,
} from "./logic";
import type { Network, Snapshot, WaterTarget } from "./types";

export function esc(text: string): string {
  return text.replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]!);
}

const MEASUREMENT_ORDER = [
  "calcium",
  "magnesium",
  "sodium",
  "potassium",
  "bicarbonate",
  "total_alkalinity",
  "sulphate",
  "chloride",
  "ph",
  "conductivity",
  "tds",
  "published_total_hardness",
];
const DERIVED_ORDER = ["general_hardness", "alkalinity", "calcium_hardness", "magnesium_hardness", "carbonate_hardness", "permanent_hardness"];

export function hardness(ppm: number, unit: HardnessUnit): string {
  return `${formatNumber(fromPpm(ppm, unit), unit === "ppm" ? 0 : 1)} ${t(`units.${unit}`)}`;
}

function value(quantity: string, v: number, unit: string, hunit: HardnessUnit): string {
  if (HARDNESS_QUANTITIES.has(quantity) || quantity === "total_alkalinity" || quantity === "published_total_hardness")
    return hardness(v, hunit);
  if (quantity === "ph") return formatNumber(v, 1);
  return `${formatNumber(v, 1)} ${unit}`;
}

function quantityName(q: string) {
  return t(`quantity.${q}`);
}

export interface PanelContext {
  snapshot: Snapshot;
  unit: HardnessUnit;
  colour: ColourMode;
  byId: Map<string, Network>;
}

function localityList(network: Network): string {
  return network.localities.map((l) => esc(l.name)).join(", ");
}

// Details always show every Water Target; the toggles only drive the chart and the map.
function statusBadges(network: Network, ctx: PanelContext): string {
  return ctx.snapshot.targets
    .map((tg) => {
      const c = network.compliance[tg.id];
      if (!c) return "";
      return `<span class="badge badge-${c.status}" data-target="${esc(tg.id)}" data-status="${c.status}">${esc(
        tg.name,
      )} ${esc(tg.edition)}: ${t(`status.${c.status}`)}</span>`;
    })
    .join("");
}

export function renderSelectorList(results: Nearest[], ctx: PanelContext, selector: { gh: number; kh: number }): string {
  const items = results
    .map(
      (r, i) => `
      <li class="result" data-network-id="${esc(r.network.id)}" data-rank="${i + 1}">
        <button type="button" class="result-open" data-open-network="${esc(r.network.id)}">
          <span class="result-name">${esc(r.network.name)}</span>
          <span class="result-place">${esc(r.network.municipality.name)}</span>
          <span class="result-values">
            <span data-quantity="general_hardness">GH ${hardness(r.point.gh, ctx.unit)}</span>
            <span data-quantity="alkalinity">KH ${hardness(r.point.kh, ctx.unit)}</span>
            <span class="result-distance">${t("selector.distance", { distance: hardness(r.distance, ctx.unit) })}</span>
          </span>
        </button>
      </li>`,
    )
    .join("");
  return `
    <h2 class="panel-title">${t("selector.title")}</h2>
    <p class="panel-lede" data-testid="selector-position">${t("selector.at", {
      gh: hardness(selector.gh, ctx.unit),
      kh: hardness(selector.kh, ctx.unit),
    })}</p>
    ${results.length ? `<ol class="results" data-testid="nearest">${items}</ol>` : `<p class="empty">${t("chart.empty")}</p>`}`;
}

export function renderSearch(query: string, ctx: PanelContext): string {
  const hits = search(ctx.snapshot, query);
  if (!hits.length) return `<p class="empty" data-testid="search-empty">${esc(t("search.none", { query }))}</p>`;
  return `<ul class="hits" data-testid="search-results">${hits
    .map(
      (h) => `<li><button type="button" class="hit" data-open-municipality="${esc(h.municipality.code)}">
        <span class="hit-name">${esc(h.municipality.name)}</span>
        <span class="hit-meta">${
          h.municipality.networks.length === 1 ? t("search.network") : t("search.networks", { n: h.municipality.networks.length })
        }${h.matchedLocality ? `. ${esc(t("search.viaLocality", { locality: h.matchedLocality }))}` : ""}</span>
      </button></li>`,
    )
    .join("")}</ul>`;
}

function mapColour(m: Snapshot["municipalities"][number], ctx: PanelContext): string {
  const v = municipalityValue(ctx.snapshot, m, ctx.colour, ctx.byId);
  if (!v) return `<span data-testid="colour-value">${esc(t("municipality.colourNone"))}</span>`;
  return `<span data-testid="colour-value">${esc(
    t("municipality.colourValue", {
      value: colourValueText(ctx.snapshot, ctx.colour, v.value, ctx.unit),
      date: formatDate(v.sampledAt),
    }),
  )}</span>`;
}

export function renderMunicipality(code: string, ctx: PanelContext): string {
  const m = ctx.snapshot.municipalities.find((x) => x.code === code);
  if (!m) return "";
  const networks = m.networks.map((id) => ctx.byId.get(id)).filter((n): n is Network => !!n);
  const main = ctx.byId.get(m.main_network);
  const items = networks
    .map((n) => {
      const point = n.current_report
        ? `GH ${hardness(n.current_report.derived.general_hardness.value, ctx.unit)}, KH ${hardness(
            n.current_report.derived.alkalinity.value,
            ctx.unit,
          )}`
        : `<span class="no-report">${t(n.no_current_report_reason === "no_reports" ? "network.noReports" : "network.noReport")}</span>`;
      return `<li class="network-row" data-network-id="${esc(n.id)}">
        <button type="button" class="result-open" data-open-network="${esc(n.id)}">
          <span class="result-name">${esc(n.name)}</span>
          <span class="result-place">${t("network.serves")}: ${localityList(n)}</span>
          <span class="result-values">${point}</span>
          <span class="badges">${statusBadges(n, ctx)}</span>
        </button>
      </li>`;
    })
    .join("");
  return `
    <h2 class="panel-title" data-testid="municipality-name">${esc(m.name)}</h2>
    <p class="panel-lede">${
      networks.length === 1 ? t("municipality.network", { name: esc(m.name) }) : t("municipality.networks", { n: networks.length, name: esc(m.name) })
    }</p>
    ${main ? `<p class="panel-note" data-testid="colour-from">${t("municipality.colourFrom", { network: `<strong>${esc(main.name)}</strong>` })} ${mapColour(m, ctx)}</p>` : ""}
    <ul class="network-list" data-testid="municipality-networks">${items}</ul>`;
}

function targetLimitsTable(network: Network, target: WaterTarget, ctx: PanelContext): string {
  const c = network.compliance[target.id];
  if (!c) return "";
  const rows = target.limits
    .map((limit) => {
      const judged = c.limits.find((l) => l.quantity === limit.quantity)!;
      const range = `${value(limit.quantity, limit.min, ctx.snapshot.quantities[limit.quantity]?.unit ?? "", ctx.unit)} – ${value(
        limit.quantity,
        limit.max,
        ctx.snapshot.quantities[limit.quantity]?.unit ?? "",
        ctx.unit,
      )}`;
      const measured =
        judged.value === null ? "–" : value(limit.quantity, judged.value, ctx.snapshot.quantities[limit.quantity]?.unit ?? "", ctx.unit);
      return `<tr data-quantity="${esc(limit.quantity)}" data-status="${judged.status}">
        <th scope="row">${quantityName(limit.quantity)}</th>
        <td>${measured}</td>
        <td>${range}<span class="as-stated">“${esc(limit.as_stated)}”</span>${
          limit.interpretation ? `<span class="interpretation">${esc(t("network.interpretation", { reason: limit.interpretation.reason }))}</span>` : ""
        }</td>
        <td><span class="limit limit-${judged.status}">${t(`limit.${judged.status}`)}</span></td>
      </tr>`;
    })
    .join("");
  const tvs = c.target_values
    .map(
      (tv) => `<tr class="target-value" data-quantity="${esc(tv.quantity)}">
        <th scope="row">${quantityName(tv.quantity)}</th>
        <td>${tv.value === null ? "–" : value(tv.quantity, tv.value, ctx.snapshot.quantities[tv.quantity]?.unit ?? "", ctx.unit)}</td>
        <td colspan="2">${esc(t("network.targetValue", { value: value(tv.quantity, tv.target, ctx.snapshot.quantities[tv.quantity]?.unit ?? "", ctx.unit) }))}</td>
      </tr>`,
    )
    .join("");
  return `<section class="compliance" data-target="${esc(target.id)}" data-status="${c.status}">
    <h4>${esc(target.name)} ${esc(target.edition)}: <span class="status status-${c.status}">${t(`status.${c.status}`)}</span></h4>
    <table class="limits"><tbody>${rows}${tvs}</tbody></table>
  </section>`;
}

export function renderNetwork(id: string, ctx: PanelContext): string {
  const n = ctx.byId.get(id);
  if (!n) return "";
  const source = ctx.snapshot.sources.find((s) => s.id === n.source);
  const head = `
    <button type="button" class="back" data-back>${t("network.back")}</button>
    <h2 class="panel-title" data-testid="network-name">${esc(n.name)}</h2>
    <p class="panel-lede">${esc(n.municipality.name)}</p>
    <p class="localities"><span class="label">${t("network.serves")}:</span> ${n.localities
      .map((l) => `<span class="locality">${esc(l.name)}</span>`)
      .join(", ")}</p>`;
  const r = n.current_report;
  if (!r) {
    return `${head}<p class="no-report" data-testid="no-report">${t(
      n.no_current_report_reason === "no_reports" ? "network.noReports" : "network.noReport",
    )}</p>`;
  }
  const age = reportAgeYears(r.sampled_at, ctx.snapshot.generated_at);
  const derived = DERIVED_ORDER.filter((q) => r.derived[q])
    .map((q) => {
      const d = r.derived[q];
      const inputs = d.inputs
        .map((i) => {
          const m = r.measurements[i];
          return m?.value != null ? `${quantityName(i).toLowerCase()} ${value(i, m.value, m.unit, ctx.unit)}` : quantityName(i).toLowerCase();
        })
        .join(", ");
      return `<tr data-quantity="${q}"><th scope="row">${quantityName(q)}</th><td class="num">${hardness(d.value, ctx.unit)}</td>
        <td class="derived-note">${esc(t("network.derivedFrom", { inputs }))}</td></tr>`;
    })
    .join("");
  const measured = MEASUREMENT_ORDER.filter((q) => r.measurements[q])
    .map((q) => {
      const m = r.measurements[q];
      const shown = m.value === null ? `<span class="nq">${t("network.notQuantified")}</span>` : value(q, m.value, m.unit, ctx.unit);
      return `<tr data-quantity="${q}" data-status="${m.status}"><th scope="row">${quantityName(q)}</th><td class="num">${shown}</td>
        <td class="original">${esc(t("network.published", { value: m.original.value, unit: m.original.unit }))} <span class="orig-name">(${esc(
          m.original.name,
        )})</span></td></tr>`;
    })
    .join("");
  const compliance = ctx.snapshot.targets.map((tg) => targetLimitsTable(n, tg, ctx)).join("");
  return `${head}
    <section class="report" data-report-id="${esc(r.id)}">
      <h3>${t("network.report")}</h3>
      <p class="report-age" data-testid="report-age">${esc(t("network.sampled", { date: formatDate(r.sampled_at), age: formatAge(age) }))}</p>
      <table class="values derived"><tbody>${derived}</tbody></table>
      <h3>${t("network.compliance")}</h3>
      ${compliance}
      <h3>${t("network.measurements")}</h3>
      <table class="values"><tbody>${measured}</tbody></table>
      <dl class="provenance" data-testid="provenance">
        <dt>${t("network.samplingPoint")}</dt><dd>${esc(r.sampling_point ?? "–")}</dd>
        <dt>${t("network.laboratory")}</dt><dd>${esc(r.laboratories.join(", ") || "–")}</dd>
        <dt>${esc(source?.attribution ?? r.source)}</dt><dd>${esc(t("network.retrieved", { date: formatDate(r.provenance.retrieved_at) }))}</dd>
      </dl>
      <a class="original-link" data-testid="provenance-link" href="${esc(r.provenance.url)}" target="_blank" rel="noopener noreferrer">${t(
        "network.original",
      )}</a>
    </section>`;
}
