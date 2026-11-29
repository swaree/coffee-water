import "@fontsource/bricolage-grotesque/500.css";
import "@fontsource/bricolage-grotesque/700.css";
import "@fontsource/atkinson-hyperlegible/400.css";
import "@fontsource/atkinson-hyperlegible/700.css";
import "./style.css";

import { Chart } from "./chart";
import { detectLanguage, formatDate, LANGUAGES, safeGet, safeSet, setLanguage, t, type Language } from "./i18n";
import {
  bestStatus,
  nearest,
  optimalNetworks,
  toPpm,
  fromPpm,
  visibleNetworks,
  type ColourMode,
  type HardnessUnit,
} from "./logic";
import { WaterMap, type MarkerSpec } from "./map";
import { esc, renderMunicipality, renderNetwork, renderSearch, renderSelectorList } from "./panel";
import { Store, type Panel, type State } from "./state";
import type { Network, Snapshot } from "./types";

const BASE = import.meta.env.BASE_URL;
const COLOUR_QUANTITIES = [
  "general_hardness",
  "alkalinity",
  "calcium",
  "magnesium",
  "sodium",
  "potassium",
  "bicarbonate",
  "sulphate",
  "chloride",
  "ph",
  "conductivity",
  "tds",
];
const AGE_OPTIONS = [null, 1, 2, 3, 5, 10];

async function boot() {
  const app = document.getElementById("app")!;
  const lang = detectLanguage();
  setLanguage(lang);
  let snapshot: Snapshot;
  try {
    const response = await fetch(`${BASE}data/snapshot.json`, { cache: "no-cache" });
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    snapshot = await response.json();
  } catch (error) {
    app.innerHTML = `<p class="boot boot-error">${esc(t("loadError", { error: String((error as Error).message ?? error) }))}</p>`;
    return;
  }
  const savedUnit = safeGet("cw-unit");
  const store = new Store({
    language: lang,
    unit: savedUnit === "dh" || savedUnit === "f" ? savedUnit : "ppm",
    selector: initialSelector(snapshot),
    selectorCount: 25,
    filters: { maxAgeYears: null, requireSecondary: false },
    activeTargets: snapshot.targets.map((tg) => tg.id),
    requireAllTargets: false,
    optimal: false,
    colour: { kind: "quantity", quantity: "general_hardness" },
    panel: { kind: "selector" },
    hovered: null,
  });
  new App(app, snapshot, store);
}

function initialSelector(snapshot: Snapshot) {
  // Start on the first Water Target's ideal, or the middle of its area.
  for (const target of snapshot.targets) {
    const gh = target.limits.find((l) => l.quantity === "general_hardness");
    const kh = target.limits.find((l) => l.quantity === "alkalinity");
    if (gh && kh) return { gh: gh.ideal ?? (gh.min + gh.max) / 2, kh: kh.ideal ?? (kh.min + kh.max) / 2 };
  }
  return { gh: 100, kh: 60 };
}

class App {
  private byId: Map<string, Network>;
  private chart!: Chart;
  private map!: WaterMap;
  private els!: Record<string, HTMLElement>;
  private frame = 0;

  constructor(private root: HTMLElement, private snapshot: Snapshot, private store: Store) {
    this.byId = new Map(snapshot.networks.map((n) => [n.id, n]));
    this.layout();
    this.chart = new Chart(this.els.chart, {
      onSelectorMove: (gh, kh) => this.store.set({ selector: { gh, kh }, panel: { kind: "selector" } }),
      onPointClick: (id) => this.openNetwork(id),
      onPointHover: (id) => this.store.set({ hovered: id }),
    });
    this.map = new WaterMap(
      this.els.map,
      snapshot,
      {
        onMunicipalityClick: (code) => this.store.set({ panel: { kind: "municipality", code } }),
        onNetworkClick: (id) => this.openNetwork(id),
        onNetworkHover: (id) => this.store.set({ hovered: id }),
      },
      BASE,
    );
    store.subscribe((state, previous) => this.update(state, previous));
    this.update(store.state, null);
  }

  private openNetwork(id: string) {
    const back = this.store.state.panel.kind === "network" ? this.store.state.panel.back : this.store.state.panel;
    this.store.set({ panel: { kind: "network", id, back } });
  }

  private layout() {
    const s = this.store.state;
    const langButtons = (Object.keys(LANGUAGES) as Language[])
      .map((l) => `<button type="button" data-lang="${l}" aria-pressed="${l === s.language}">${l.toUpperCase()}</button>`)
      .join("");
    const unitButtons = (["ppm", "dh", "f"] as HardnessUnit[])
      .map((u) => `<button type="button" data-unit="${u}" aria-pressed="${u === s.unit}"></button>`)
      .join("");
    // Set VITE_PREVIEW=1 at build time for a site built from an incomplete collection.
    const preview = import.meta.env.VITE_PREVIEW === "1";
    this.root.innerHTML = `
      ${preview ? `<p class="preview-banner" role="status" data-testid="preview-banner" data-i18n="preview.banner"></p>` : ""}
      <header class="top">
        <div class="brand">
          <svg class="brand-drop" viewBox="-12 -18 24 30" aria-hidden="true"><path d="M0,-17 C6,-8 11,-3 11,4 A11,11 0 0 1 -11,4 C-11,-3 -6,-8 0,-17 Z"/></svg>
          <div><h1 data-i18n="app.title"></h1><p class="tagline" data-i18n="app.tagline"></p></div>
        </div>
        <form class="search" role="search">
          <label for="search" data-i18n="search.label"></label>
          <input id="search" type="search" autocomplete="off" data-i18n-placeholder="search.placeholder" />
        </form>
        <div class="toggles">
          <div class="toggle" role="group" data-i18n-label="units.label">${unitButtons}</div>
          <div class="toggle" role="group" data-i18n-label="language.label">${langButtons}</div>
        </div>
      </header>
      <main class="layout">
        <aside class="panel" data-testid="panel" tabindex="-1"></aside>
        <section class="chart-area" aria-labelledby="chart-heading">
          <h2 id="chart-heading" class="section-title" data-i18n="chart.title"></h2>
          <p class="section-note" data-i18n="chart.description"></p>
          <div class="chart" data-testid="chart"><p class="chart-empty" hidden data-i18n="chart.empty"></p></div>
          <div class="chart-controls">
            <label class="field"><span data-i18n="selector.gh"></span><input type="number" min="0" step="any" data-selector="gh" /></label>
            <label class="field"><span data-i18n="selector.kh"></span><input type="number" min="0" step="any" data-selector="kh" /></label>
            <label class="field"><span data-i18n="selector.count"></span><input type="number" min="1" max="500" step="1" data-selector-count value="${s.selectorCount}" /></label>
          </div>
          <fieldset class="filters">
            <legend data-i18n="targets.title"></legend>
            <div class="target-toggles">${this.snapshot.targets
              .map(
                (tg) => `<label class="check"><input type="checkbox" data-target-toggle="${esc(tg.id)}" checked /> ${esc(tg.name)} ${esc(tg.edition)}</label>`,
              )
              .join("")}</div>
            <label class="check"><input type="checkbox" data-require-all /> <span data-i18n="targets.allActive"></span></label>
          </fieldset>
          <fieldset class="filters">
            <legend data-i18n="filters.title"></legend>
            <label class="field"><span data-i18n="filters.age"></span>
              <select data-age>${AGE_OPTIONS.map((a) => `<option value="${a ?? ""}"></option>`).join("")}</select>
            </label>
            <label class="check"><input type="checkbox" data-secondary /> <span data-i18n="filters.secondary"></span></label>
          </fieldset>
        </section>
        <section class="map-area" aria-labelledby="map-heading">
          <div class="map-head">
            <h2 id="map-heading" class="section-title" data-i18n="map.title"></h2>
            <label class="field"><span data-i18n="map.colour"></span><select data-colour></select></label>
            <label class="check"><input type="checkbox" data-optimal /> <span data-i18n="map.optimal"></span></label>
          </div>
          <div class="map" data-testid="map"></div>
          <p class="map-unlocated" data-testid="map-unlocated" hidden></p>
        </section>
      </main>
      <footer class="foot" data-testid="footer"></footer>`;
    const q = <T extends HTMLElement>(sel: string) => this.root.querySelector(sel) as T;
    this.els = {
      panel: q(".panel"),
      chart: q(".chart"),
      map: q(".map"),
      footer: q(".foot"),
      unlocated: q(".map-unlocated"),
    };
    this.bind();
  }

  private bind() {
    const r = this.root;
    const search = r.querySelector<HTMLInputElement>("#search")!;
    search.addEventListener("input", () => {
      const query = search.value.trim();
      this.store.set({ panel: query.length >= 2 ? { kind: "search", query } : { kind: "selector" } });
    });
    r.querySelector("form.search")!.addEventListener("submit", (e) => e.preventDefault());
    r.querySelectorAll<HTMLButtonElement>("[data-unit]").forEach((b) =>
      b.addEventListener("click", () => {
        safeSet("cw-unit", b.dataset.unit!);
        this.store.set({ unit: b.dataset.unit as HardnessUnit });
      }),
    );
    r.querySelectorAll<HTMLButtonElement>("[data-lang]").forEach((b) =>
      b.addEventListener("click", () => {
        const lang = b.dataset.lang as Language;
        safeSet("cw-lang", lang);
        setLanguage(lang);
        this.store.set({ language: lang });
      }),
    );
    r.querySelectorAll<HTMLInputElement>("[data-selector]").forEach((input) =>
      input.addEventListener("change", () => {
        const v = Number(input.value);
        if (!Number.isFinite(v) || v < 0) return;
        const ppm = toPpm(v, this.store.state.unit);
        const sel = { ...this.store.state.selector, [input.dataset.selector!]: ppm };
        this.store.set({ selector: sel, panel: { kind: "selector" } });
      }),
    );
    r.querySelector<HTMLInputElement>("[data-selector-count]")!.addEventListener("input", (e) => {
      const n = Math.round(Number((e.target as HTMLInputElement).value));
      if (n >= 1) this.store.set({ selectorCount: n, panel: { kind: "selector" } });
    });
    r.querySelectorAll<HTMLInputElement>("[data-target-toggle]").forEach((input) =>
      input.addEventListener("change", () => {
        const id = input.dataset.targetToggle!;
        const current = this.store.state.activeTargets.filter((x) => x !== id);
        this.store.set({ activeTargets: input.checked ? [...current, id] : current });
      }),
    );
    r.querySelector<HTMLInputElement>("[data-require-all]")!.addEventListener("change", (e) =>
      this.store.set({ requireAllTargets: (e.target as HTMLInputElement).checked }),
    );
    r.querySelector<HTMLSelectElement>("[data-age]")!.addEventListener("change", (e) => {
      const v = (e.target as HTMLSelectElement).value;
      this.store.set({ filters: { ...this.store.state.filters, maxAgeYears: v === "" ? null : Number(v) } });
    });
    r.querySelector<HTMLInputElement>("[data-secondary]")!.addEventListener("change", (e) =>
      this.store.set({ filters: { ...this.store.state.filters, requireSecondary: (e.target as HTMLInputElement).checked } }),
    );
    r.querySelector<HTMLSelectElement>("[data-colour]")!.addEventListener("change", (e) => {
      const [kind, id] = (e.target as HTMLSelectElement).value.split(":");
      const colour: ColourMode = kind === "distance" ? { kind: "distance", target: id } : { kind: "quantity", quantity: id };
      this.store.set({ colour });
    });
    r.querySelector<HTMLInputElement>("[data-optimal]")!.addEventListener("change", (e) =>
      this.store.set({ optimal: (e.target as HTMLInputElement).checked }),
    );
    this.els.panel.addEventListener("click", (e) => {
      const target = e.target as HTMLElement;
      const network = target.closest<HTMLElement>("[data-open-network]");
      if (network) return this.openNetwork(network.dataset.openNetwork!);
      const municipality = target.closest<HTMLElement>("[data-open-municipality]");
      if (municipality) return this.store.set({ panel: { kind: "municipality", code: municipality.dataset.openMunicipality! } });
      if (target.closest("[data-back]") && this.store.state.panel.kind === "network") this.store.set({ panel: this.store.state.panel.back });
    });
    this.els.panel.addEventListener("mouseover", (e) => {
      const row = (e.target as HTMLElement).closest<HTMLElement>("[data-network-id]");
      const id = row?.dataset.networkId ?? null;
      if (id !== this.store.state.hovered) this.store.set({ hovered: id });
    });
  }

  private translate() {
    const r = this.root;
    r.querySelectorAll<HTMLElement>("[data-i18n]").forEach((el) => (el.textContent = t(el.dataset.i18n!)));
    r.querySelectorAll<HTMLInputElement>("[data-i18n-placeholder]").forEach((el) => (el.placeholder = t(el.dataset.i18nPlaceholder!)));
    r.querySelectorAll<HTMLElement>("[data-i18n-label]").forEach((el) => el.setAttribute("aria-label", t(el.dataset.i18nLabel!)));
    r.querySelectorAll<HTMLButtonElement>("[data-unit]").forEach((b) => (b.textContent = t(`units.${b.dataset.unit}`)));
    r.querySelector<HTMLSelectElement>("[data-age]")!.querySelectorAll("option").forEach((o) => {
      const v = o.value;
      o.textContent = v === "" ? t("filters.ageAny") : v === "1" ? t("filters.ageYear") : t("filters.ageYears", { n: v });
    });
    const colour = r.querySelector<HTMLSelectElement>("[data-colour]")!;
    const current = this.store.state.colour;
    colour.innerHTML =
      COLOUR_QUANTITIES.map((q) => `<option value="quantity:${q}">${t(`quantity.${q}`)}</option>`).join("") +
      this.snapshot.targets
        .map((tg) => `<option value="distance:${esc(tg.id)}">${esc(t("map.distance", { target: `${tg.name} ${tg.edition}` }))}</option>`)
        .join("");
    colour.value = current.kind === "distance" ? `distance:${current.target}` : `quantity:${current.quantity}`;
    document.title = t("app.title");
    this.renderFooter();
  }

  private renderFooter() {
    const sources = this.snapshot.sources
      .map((s) => `<li><a href="${esc(s.url)}" target="_blank" rel="noopener noreferrer">${esc(s.attribution)}</a></li>`)
      .join("");
    this.els.footer.innerHTML = `
      <ul class="sources">${sources}</ul>
      <p>${esc(t("footer.unmodified"))}</p>
      <p><a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener noreferrer">${esc(t("footer.osm"))}</a> ${esc(t("footer.ign"))}</p>
      <p>${esc(t("footer.generated", { date: formatDate(this.snapshot.generated_at) }))}</p>`;
  }

  private update(state: State, previous: State | null) {
    if (!previous || previous.language !== state.language) {
      this.translate();
      this.root.querySelectorAll<HTMLButtonElement>("[data-lang]").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.lang === state.language)));
    }
    this.root.querySelectorAll<HTMLButtonElement>("[data-unit]").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.unit === state.unit)));
    for (const input of this.root.querySelectorAll<HTMLInputElement>("[data-selector]")) {
      if (document.activeElement === input) continue;
      const ppm = state.selector[input.dataset.selector as "gh" | "kh"];
      input.value = String(Math.round(fromPpm(ppm, state.unit) * (state.unit === "ppm" ? 1 : 10)) / (state.unit === "ppm" ? 1 : 10));
    }
    cancelAnimationFrame(this.frame);
    const dragging = previous && previous.selector !== state.selector && previous.language === state.language && previous.unit === state.unit;
    this.frame = requestAnimationFrame(() => this.draw(state, Boolean(dragging), previous));
  }

  private draw(state: State, cheap: boolean, previous: State | null) {
    const visible = visibleNetworks(this.snapshot, state.filters);
    const results = nearest(visible, state.selector.gh, state.selector.kh, state.selectorCount);
    const listed = new Set(results.map((r) => r.network.id));
    const view = {
      networks: visible,
      targets: this.snapshot.targets,
      activeTargets: state.activeTargets,
      selector: state.selector,
      highlighted: state.panel.kind === "selector" ? listed : new Set<string>(state.panel.kind === "network" ? [state.panel.id] : []),
      hovered: state.hovered,
      unit: state.unit,
    };
    if (cheap) this.chart.update(view);
    else this.chart.render(view);

    let markers: MarkerSpec[];
    let shown: Network[];
    if (state.optimal) {
      shown = optimalNetworks(visible, state.activeTargets, state.requireAllTargets);
      markers = shown.map((n) => ({ network: n, style: bestStatus(n, state.activeTargets) ?? "partially_compliant", label: this.metLabel(n, state) }));
    } else if (state.panel.kind === "network") {
      shown = [this.byId.get(state.panel.id)!].filter(Boolean);
      markers = shown.map((n) => ({ network: n, style: "listed" }));
    } else if (state.panel.kind === "municipality") {
      const m = this.snapshot.municipalities.find((x) => x.code === (state.panel as { code: string }).code);
      shown = (m?.networks ?? []).map((id) => this.byId.get(id)!).filter(Boolean);
      markers = shown.map((n) => ({ network: n, style: "listed" }));
    } else {
      shown = results.map((r) => r.network);
      markers = shown.map((n) => ({ network: n, style: "listed" }));
    }
    const hoverOnly =
      previous &&
      previous.hovered !== state.hovered &&
      previous.selector === state.selector &&
      previous.panel === state.panel &&
      previous.optimal === state.optimal &&
      previous.colour === state.colour;
    if (hoverOnly) this.map.highlight(state.hovered);
    else this.map.render({ colour: state.colour, unit: state.unit, markers, hovered: state.hovered });
    const unlocated = shown.filter((n) => !n.localities.some((l) => l.coordinates)).length;
    this.els.unlocated.hidden = unlocated === 0;
    this.els.unlocated.textContent = unlocated ? t("map.unlocated", { n: unlocated }) : "";

    if (!hoverOnly || !previous) this.renderPanel(state, results);
    if (previous && previous.panel !== state.panel && state.panel.kind === "municipality") this.map.focusOn(shown);
  }

  private metLabel(n: Network, state: State) {
    return this.snapshot.targets
      .filter((tg) => state.activeTargets.includes(tg.id))
      .filter((tg) => ["compliant", "partially_compliant"].includes(n.compliance[tg.id]?.status ?? ""))
      .map((tg) => `${tg.name} ${tg.edition} (${t(`status.${n.compliance[tg.id].status}`)})`)
      .join(", ");
  }

  private renderPanel(state: State, results: ReturnType<typeof nearest>) {
    const ctx = { snapshot: this.snapshot, unit: state.unit, colour: state.colour, byId: this.byId };
    const panel: Panel = state.panel;
    let html = "";
    if (panel.kind === "selector") html = renderSelectorList(results, ctx, state.selector);
    else if (panel.kind === "search") html = renderSearch(panel.query, ctx);
    else if (panel.kind === "municipality") html = renderMunicipality(panel.code, ctx);
    else html = renderNetwork(panel.id, ctx);
    this.els.panel.innerHTML = html;
    this.els.panel.dataset.view = panel.kind;
  }
}

boot();
