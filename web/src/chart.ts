// The GH/KH chart: Alkalinity ("KH") across, General Hardness up, both in ppm as CaCO3
// internally. Water Targets are drawn as areas from their GH and Alkalinity Limits, with
// their ideal marked. One point per Distribution Network with a Current Report.

import * as d3 from "d3";
import { formatNumber, t } from "./i18n";
import { chartPoint, fromPpm, targetArea, targetIdeal, type HardnessUnit, type Point } from "./logic";
import type { Network, WaterTarget } from "./types";

const MARGIN = { top: 16, right: 18, bottom: 46, left: 58 };

export interface ChartHandlers {
  onSelectorMove: (gh: number, kh: number) => void;
  onPointClick: (networkId: string) => void;
  onPointHover: (networkId: string | null) => void;
}

export interface ChartView {
  networks: Network[];
  targets: WaterTarget[];
  activeTargets: string[];
  selector: { gh: number; kh: number };
  highlighted: Set<string>;
  hovered: string | null;
  unit: HardnessUnit;
}

export class Chart {
  private svg: d3.Selection<SVGSVGElement, unknown, null, undefined>;
  private plot: d3.Selection<SVGGElement, unknown, null, undefined>;
  private layers: Record<"grid" | "targets" | "points" | "selector" | "axes", d3.Selection<SVGGElement, unknown, null, undefined>>;
  private x = d3.scaleSqrt();
  private y = d3.scaleSqrt();
  private size = 480;
  private view: ChartView | null = null;
  private points: Point[] = [];
  private max = 400;

  constructor(private root: HTMLElement, private handlers: ChartHandlers) {
    this.svg = d3.select(root).append("svg").attr("class", "chart-svg").attr("role", "img");
    this.svg.append("title").attr("class", "chart-title");
    this.svg.append("desc").attr("class", "chart-desc");
    this.plot = this.svg.append("g").attr("transform", `translate(${MARGIN.left},${MARGIN.top})`);
    this.layers = {
      grid: this.plot.append("g").attr("class", "grid"),
      targets: this.plot.append("g").attr("class", "targets"),
      points: this.plot.append("g").attr("class", "points"),
      selector: this.plot.append("g").attr("class", "selector-layer"),
      axes: this.plot.append("g").attr("class", "axes"),
    };
    new ResizeObserver(() => this.resize()).observe(root);
  }

  private resize() {
    const width = this.root.clientWidth;
    const size = Math.max(260, Math.min(width, 640));
    if (Math.abs(size - this.size) < 2 && this.svg.attr("width")) return;
    this.size = size;
    if (this.view) this.render(this.view);
  }

  private inner() {
    return { w: this.size - MARGIN.left - MARGIN.right, h: this.size - MARGIN.top - MARGIN.bottom };
  }

  render(view: ChartView) {
    this.view = view;
    this.points = view.networks.map(chartPoint).filter((p): p is Point => p !== null);
    const dataMax = d3.max(this.points, (p) => Math.max(p.gh, p.kh)) ?? 0;
    const targetMax = d3.max(view.targets.flatMap((t) => {
      const a = targetArea(t);
      return a ? [a.gh[1], a.kh[1]] : [];
    })) ?? 0;
    this.max = Math.max(150, Math.ceil((Math.max(dataMax, targetMax, view.selector.gh, view.selector.kh) * 1.08) / 50) * 50);
    const { w, h } = this.inner();
    this.svg.attr("width", this.size).attr("height", this.size).attr("viewBox", `0 0 ${this.size} ${this.size}`);
    this.svg.select(".chart-title").text(t("chart.title"));
    this.svg.select(".chart-desc").text(t("chart.description"));
    this.x.domain([0, this.max]).range([0, w]);
    this.y.domain([0, this.max]).range([h, 0]);
    this.renderGrid(view.unit);
    this.renderTargets(view);
    this.renderPoints(view);
    this.renderSelector(view);
  }

  private ticks(unit: HardnessUnit): number[] {
    // Nice ticks in the display unit, placed at their ppm position.
    const maxDisplay = fromPpm(this.max, unit);
    const candidates = d3.scaleSqrt().domain([0, maxDisplay]).ticks(7);
    // A square-root axis bunches high ticks together: keep only ticks at least 30px apart.
    const kept: number[] = [];
    for (const ppm of candidates.map((v) => v * (this.max / maxDisplay))) {
      if (!kept.length || this.x(ppm) - this.x(kept[kept.length - 1]) >= 30) kept.push(ppm);
    }
    return kept;
  }

  private renderGrid(unit: HardnessUnit) {
    const { w, h } = this.inner();
    const ticks = this.ticks(unit);
    const label = (ppm: number) => formatNumber(fromPpm(ppm, unit), unit === "ppm" ? 0 : 1);
    this.layers.grid
      .selectAll<SVGLineElement, number>("line.gx")
      .data(ticks)
      .join("line")
      .attr("class", "gx")
      .attr("x1", (d) => this.x(d))
      .attr("x2", (d) => this.x(d))
      .attr("y1", 0)
      .attr("y2", h);
    this.layers.grid
      .selectAll<SVGLineElement, number>("line.gy")
      .data(ticks)
      .join("line")
      .attr("class", "gy")
      .attr("y1", (d) => this.y(d))
      .attr("y2", (d) => this.y(d))
      .attr("x1", 0)
      .attr("x2", w);
    const axes = this.layers.axes;
    axes
      .selectAll<SVGTextElement, number>("text.tx")
      .data(ticks)
      .join("text")
      .attr("class", "tx tick")
      .attr("x", (d) => this.x(d))
      .attr("y", h + 18)
      .attr("text-anchor", "middle")
      .text(label);
    axes
      .selectAll<SVGTextElement, number>("text.ty")
      .data(ticks)
      .join("text")
      .attr("class", "ty tick")
      .attr("x", -10)
      .attr("y", (d) => this.y(d) + 4)
      .attr("text-anchor", "end")
      .text(label);
    const unitLabel = t(`units.${unit}`);
    axes
      .selectAll("text.axis-x")
      .data([0])
      .join("text")
      .attr("class", "axis-x axis-label")
      .attr("x", w)
      .attr("y", h + 40)
      .attr("text-anchor", "end")
      .text(`${t("chart.x")}, ${unitLabel}`);
    axes
      .selectAll("text.axis-y")
      .data([0])
      .join("text")
      .attr("class", "axis-y axis-label")
      .attr("transform", `translate(${-44},0) rotate(-90)`)
      .attr("text-anchor", "end")
      .text(`${t("chart.y")}, ${unitLabel}`);
  }

  private renderTargets(view: ChartView) {
    const active = view.targets.filter((tg) => view.activeTargets.includes(tg.id) && targetArea(tg));
    const groups = this.layers.targets
      .selectAll<SVGGElement, WaterTarget>("g.target")
      .data(active, (d) => d.id)
      .join((enter) => {
        const g = enter.append("g").attr("class", "target");
        g.append("rect").attr("class", "target-area");
        g.append("circle").attr("class", "target-ideal").attr("r", 6);
        g.append("text").attr("class", "target-label");
        return g;
      })
      .attr("data-target-id", (d) => d.id);
    groups.each((d, i, nodes) => {
      const area = targetArea(d)!;
      const g = d3.select(nodes[i]);
      const x0 = this.x(area.kh[0]);
      const x1 = this.x(area.kh[1]);
      const y0 = this.y(area.gh[1]);
      const y1 = this.y(area.gh[0]);
      g.select("rect").attr("x", x0).attr("y", y0).attr("width", x1 - x0).attr("height", y1 - y0);
      const ideal = targetIdeal(d);
      g.select("circle")
        .attr("display", ideal ? null : "none")
        .attr("cx", ideal ? this.x(ideal.kh) : 0)
        .attr("cy", ideal ? this.y(ideal.gh) : 0);
      // Label below the area, so it never sits under the selector's usual spot.
      g.select("text")
        .attr("x", x0)
        .attr("y", y1 + 15)
        .text(`${d.name} ${d.edition}`);
    });
  }

  private renderPoints(view: ChartView) {
    const self = this;
    this.layers.points
      .selectAll<SVGCircleElement, Point>("circle.point")
      .data(this.points, (d) => d.network.id)
      .join((enter) =>
        enter
          .append("circle")
          .attr("class", "point")
          .attr("r", 4.5)
          .attr("tabindex", -1)
          .on("click", (_e, d) => self.handlers.onPointClick(d.network.id))
          .on("mouseenter", (_e, d) => self.handlers.onPointHover(d.network.id))
          .on("mouseleave", () => self.handlers.onPointHover(null))
          .call((c) => c.append("title")),
      )
      .attr("data-network-id", (d) => d.network.id)
      .attr("cx", (d) => this.x(Math.min(d.kh, this.max)))
      .attr("cy", (d) => this.y(Math.min(d.gh, this.max)))
      .classed("is-listed", (d) => view.highlighted.has(d.network.id))
      .classed("is-hovered", (d) => view.hovered === d.network.id)
      .select("title")
      .text((d) => `${d.network.name} (${d.network.municipality.name})`);
    this.layers.points.selectAll<SVGCircleElement, Point>("circle.is-listed").raise();
    this.root.querySelector(".chart-empty")?.toggleAttribute("hidden", this.points.length > 0);
  }

  private renderSelector(view: ChartView) {
    const self = this;
    const g = this.layers.selector
      .selectAll<SVGGElement, number>("g.selector")
      .data([0])
      .join((enter) => {
        const s = enter
          .append("g")
          .attr("class", "selector")
          .attr("data-testid", "selector")
          .attr("tabindex", 0)
          .attr("role", "application");
        s.append("circle").attr("class", "selector-halo").attr("r", 20);
        // A water drop, tip upwards, with its centre on the selected point.
        s.append("path").attr("class", "selector-drop").attr("d", "M0,-17 C6,-8 11,-3 11,4 A11,11 0 0 1 -11,4 C-11,-3 -6,-8 0,-17 Z");
        s.append("circle").attr("class", "selector-dot").attr("r", 2.5);
        s.call(
          d3
            .drag<SVGGElement, number>()
            .on("start", () => s.classed("is-dragging", true))
            .on("drag", (event) => {
              const { w, h } = self.inner();
              const px = Math.max(0, Math.min(w, event.x));
              const py = Math.max(0, Math.min(h, event.y));
              self.handlers.onSelectorMove(self.y.invert(py), self.x.invert(px));
            })
            .on("end", () => s.classed("is-dragging", false)),
        );
        s.on("keydown", (event: KeyboardEvent) => {
          const v = self.view!;
          const step = event.shiftKey ? 25 : 5;
          let { gh, kh } = v.selector;
          if (event.key === "ArrowUp") gh += step;
          else if (event.key === "ArrowDown") gh -= step;
          else if (event.key === "ArrowRight") kh += step;
          else if (event.key === "ArrowLeft") kh -= step;
          else return;
          event.preventDefault();
          self.handlers.onSelectorMove(Math.max(0, gh), Math.max(0, kh));
        });
        return s;
      });
    g.attr("transform", `translate(${this.x(Math.min(view.selector.kh, this.max))},${this.y(Math.min(view.selector.gh, this.max))})`)
      .attr(
        "aria-label",
        `${t("chart.selector")}. ${t("selector.at", {
          gh: formatNumber(fromPpm(view.selector.gh, view.unit), view.unit === "ppm" ? 0 : 1),
          kh: formatNumber(fromPpm(view.selector.kh, view.unit), view.unit === "ppm" ? 0 : 1),
        })}`,
      );
  }

  /** Cheap update while dragging: only highlights and the selector move. */
  update(view: ChartView) {
    this.view = view;
    if (view.selector.gh > this.max || view.selector.kh > this.max) return this.render(view);
    this.renderPoints(view);
    this.renderSelector(view);
  }
}
