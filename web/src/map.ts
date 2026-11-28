// The map: framed on Europe, countries without data greyed out, Spanish municipalities
// coloured by the network serving most of their census population, and network markers
// placed at the Localities each network serves.

import { LngLatBounds, Map as MapLibre, Marker, NavigationControl, setWorkerUrl } from "maplibre-gl";
import workerUrl from "maplibre-gl/dist/maplibre-gl-worker.mjs?worker&url";
import "maplibre-gl/dist/maplibre-gl.css";
import * as topojson from "topojson-client";
import type { FeatureCollection, Geometry } from "geojson";
import { t } from "./i18n";
import { formatDate } from "./i18n";
import { CHART_QUANTITIES, colourValueText, municipalityValue, type ColourMode, type HardnessUnit } from "./logic";
import type { Network, Snapshot } from "./types";

export interface MapHandlers {
  onMunicipalityClick: (code: string) => void;
  onNetworkClick: (id: string) => void;
  onNetworkHover: (id: string | null) => void;
}

export interface MarkerSpec {
  network: Network;
  style: "listed" | "compliant" | "partially_compliant";
  label?: string;
}

export interface MapView {
  colour: ColourMode;
  unit: HardnessUnit;
  markers: MarkerSpec[];
  hovered: string | null;
}

setWorkerUrl(workerUrl);

const RAMP = ["#d6f1f3", "#8fd0dc", "#4a9fbf", "#30639c", "#2b2e6e"];
const DISTANCE_RAMP = ["#c98a3c", "#e3c48f", "#d9dfe2", "#95a7b4", "#4f6273"];

/** Keep only polygon parts in and around Europe: drops far-east Russia, which crosses the
 *  antimeridian, and other parts that would only distort a Europe-framed map. */
function clipToEurope(fc: FeatureCollection<Geometry>): FeatureCollection<Geometry> {
  const inside = (ring: number[][]) => {
    const lon = ring.reduce((a, c) => a + c[0], 0) / ring.length;
    const lat = ring.reduce((a, c) => a + c[1], 0) / ring.length;
    return lon > -35 && lon < 65 && lat > 20 && lat < 75;
  };
  const features = [];
  for (const f of fc.features) {
    const g = f.geometry;
    if (g?.type === "Polygon") {
      if (inside(g.coordinates[0])) features.push(f);
    } else if (g?.type === "MultiPolygon") {
      const parts = g.coordinates.filter((p) => inside(p[0]));
      if (parts.length) features.push({ ...f, geometry: { type: "MultiPolygon" as const, coordinates: parts } });
    }
  }
  return { type: "FeatureCollection", features };
}

function cssVar(name: string) {
  return getComputedStyle(document.documentElement).getPropertyValue(name).trim();
}

export class WaterMap {
  private map: MapLibre;
  private ready: Promise<void>;
  private markers: Marker[] = [];
  private snapshot: Snapshot;
  private byId: Map<string, Network>;
  private legend: HTMLElement;
  private tooltip: HTMLElement;

  constructor(private root: HTMLElement, snapshot: Snapshot, private handlers: MapHandlers, base: string) {
    this.snapshot = snapshot;
    this.byId = new Map(snapshot.networks.map((n) => [n.id, n]));
    const canvas = document.createElement("div");
    canvas.className = "map-canvas";
    root.appendChild(canvas);
    this.legend = document.createElement("div");
    this.legend.className = "map-legend";
    root.appendChild(this.legend);
    this.tooltip = document.createElement("div");
    this.tooltip.className = "map-tooltip";
    this.tooltip.hidden = true;
    root.appendChild(this.tooltip);

    this.map = new MapLibre({
      container: canvas,
      style: {
        version: 8,
        sources: {},
        layers: [{ id: "sea", type: "background", paint: { "background-color": cssVar("--sea") || "#dfe9ec" } }],
      },
      bounds: [
        [-12, 34.5],
        [26, 58],
      ],
      fitBoundsOptions: { padding: 10 },
      attributionControl: false,
      dragRotate: false,
      pitchWithRotate: false,
    });
    this.map.touchZoomRotate.disableRotation();
    this.map.addControl(new NavigationControl({ showCompass: false }), "top-right");
    this.ready = new Promise((resolve) => this.map.on("load", () => resolve()));
    this.ready.then(() => this.loadGeography(base));
  }

  private async loadGeography(base: string) {
    const [world, spain] = await Promise.all([
      fetch(`${base}geo/countries-50m.json`).then((r) => r.json()),
      fetch(`${base}geo/es-municipalities.json`).then((r) => r.json()),
    ]);
    const countries = clipToEurope(topojson.feature(world, world.objects.countries) as unknown as FeatureCollection<Geometry>);
    const withData = new Set(this.snapshot.sources.map((s) => s.country));
    for (const f of countries.features) {
      f.properties = { ...(f.properties ?? {}), hasData: withData.has(String(f.properties?.iso_a2 ?? "")) };
    }
    const municipalities = topojson.feature(spain, spain.objects.municipalities) as unknown as FeatureCollection<Geometry>;
    for (const f of municipalities.features) {
      f.properties = { ...(f.properties ?? {}), code: String(f.id), key: `es:${f.id}` };
    }
    this.map.addSource("countries", { type: "geojson", data: countries });
    this.map.addSource("municipalities", { type: "geojson", data: municipalities, promoteId: "key" });
    this.map.addLayer({
      id: "countries",
      type: "fill",
      source: "countries",
      paint: {
        "fill-color": ["case", ["get", "hasData"], cssVar("--land") || "#f7fafa", cssVar("--land-nodata") || "#c9d2d6"],
      },
    });
    this.map.addLayer({
      id: "municipalities",
      type: "fill",
      source: "municipalities",
      paint: {
        "fill-color": ["coalesce", ["feature-state", "colour"], "rgba(0,0,0,0)"],
      },
    });
    this.map.addLayer({
      id: "country-borders",
      type: "line",
      source: "countries",
      paint: { "line-color": cssVar("--rule") || "#9fb0b8", "line-width": 0.7 },
    });
    this.map.on("click", "municipalities", (e) => {
      const code = e.features?.[0]?.properties?.code as string | undefined;
      if (code && this.snapshot.municipalities.some((m) => m.code === code)) this.handlers.onMunicipalityClick(code);
    });
    this.map.on("mousemove", "municipalities", (e) => {
      const code = e.features?.[0]?.properties?.code as string | undefined;
      const municipality = code ? this.snapshot.municipalities.find((m) => m.code === code) : undefined;
      this.map.getCanvas().style.cursor = municipality ? "pointer" : "";
      if (!municipality || !this.pending) return void (this.tooltip.hidden = true);
      const v = municipalityValue(this.snapshot, municipality, this.pending.colour, this.byId);
      this.tooltip.innerHTML = "";
      const name = document.createElement("strong");
      name.textContent = municipality.name;
      const detail = document.createElement("span");
      detail.textContent = v
        ? t("map.tooltip", {
            value: colourValueText(this.snapshot, this.pending.colour, v.value, this.pending.unit),
            network: v.network.name,
            date: formatDate(v.sampledAt),
          })
        : t("map.noData");
      this.tooltip.append(name, detail);
      this.tooltip.style.transform = `translate(${e.point.x + 14}px, ${e.point.y + 14}px)`;
      this.tooltip.hidden = false;
    });
    this.map.on("mouseleave", "municipalities", () => (this.tooltip.hidden = true));
    this.root.dataset.ready = "true";
    if (this.pending) this.render(this.pending);
  }

  private pending: MapView | null = null;

  render(view: MapView) {
    this.pending = view;
    if (!this.map.getSource("municipalities")) return;
    this.renderColours(view);
    this.renderMarkers(view);
  }

  private renderColours(view: MapView) {
    const values = this.snapshot.municipalities
      .map((m) => ({ m, v: municipalityValue(this.snapshot, m, view.colour, this.byId) }))
      .filter((x) => x.v !== null) as { m: Snapshot["municipalities"][number]; v: NonNullable<ReturnType<typeof municipalityValue>> }[];
    const numbers = values.map((x) => x.v.value).sort((a, b) => a - b);
    const lo = numbers[0] ?? 0;
    const hi = numbers[numbers.length - 1] ?? 1;
    const ramp = view.colour.kind === "distance" ? DISTANCE_RAMP : RAMP;
    const colourOf = (v: number) => {
      const x = hi === lo ? 0.5 : (v - lo) / (hi - lo);
      const i = Math.min(ramp.length - 1, Math.round(x * (ramp.length - 1)));
      return ramp[i];
    };
    this.map.removeFeatureState({ source: "municipalities" });
    for (const { m, v } of values) {
      this.map.setFeatureState({ source: "municipalities", id: m.geometry }, { colour: colourOf(v.value) });
    }
    this.renderLegend(view, lo, hi, ramp, values.length);
  }

  private renderLegend(view: MapView, lo: number, hi: number, ramp: string[], count: number) {
    const show = (v: number) => colourValueText(this.snapshot, view.colour, v, view.unit);
    this.legend.innerHTML = "";
    const bar = document.createElement("div");
    bar.className = "legend-bar";
    bar.style.background = `linear-gradient(to right, ${ramp.join(",")})`;
    const ends = document.createElement("div");
    ends.className = "legend-ends";
    ends.innerHTML = "";
    for (const text of count ? [show(lo), show(hi)] : [t("map.noData")]) {
      const span = document.createElement("span");
      span.textContent = text;
      ends.append(span);
    }
    const note = document.createElement("p");
    note.className = "legend-note";
    const quantity = view.colour.kind === "quantity" ? view.colour.quantity : null;
    note.textContent = `${t("map.legendFrom")} ${t(
      quantity && !CHART_QUANTITIES.has(quantity) ? "map.legendLatest" : "map.legendCurrent",
    )}`;
    this.legend.append(bar, ends, note);
  }

  private renderMarkers(view: MapView) {
    for (const m of this.markers) m.remove();
    this.markers = [];
    for (const spec of view.markers) {
      for (const locality of spec.network.localities) {
        if (!locality.coordinates) continue;
        const el = document.createElement("button");
        el.type = "button";
        el.className = `marker marker-${spec.style}`;
        el.dataset.networkId = spec.network.id;
        el.dataset.style = spec.style;
        el.title = `${spec.network.name} (${locality.name})${spec.label ? `: ${spec.label}` : ""}`;
        el.setAttribute("aria-label", el.title);
        if (view.hovered === spec.network.id) el.classList.add("is-hovered");
        el.addEventListener("click", (e) => {
          e.stopPropagation();
          this.handlers.onNetworkClick(spec.network.id);
        });
        el.addEventListener("mouseenter", () => this.handlers.onNetworkHover(spec.network.id));
        el.addEventListener("mouseleave", () => this.handlers.onNetworkHover(null));
        this.markers.push(new Marker({ element: el }).setLngLat(locality.coordinates).addTo(this.map));
      }
    }
  }

  highlight(id: string | null) {
    for (const m of this.markers) {
      const el = m.getElement();
      el.classList.toggle("is-hovered", id !== null && el.dataset.networkId === id);
    }
  }

  focusOn(networks: Network[]) {
    const coords = networks.flatMap((n) => n.localities.flatMap((l) => (l.coordinates ? [l.coordinates] : [])));
    if (!coords.length) return;
    const bounds = coords.reduce((b, c) => b.extend(c), new LngLatBounds(coords[0], coords[0]));
    this.map.fitBounds(bounds, { padding: 60, maxZoom: 10, duration: matchMedia("(prefers-reduced-motion: reduce)").matches ? 0 : 600 });
  }
}

