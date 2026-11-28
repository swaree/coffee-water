// Seam 2: the web app in a real browser, against a small hand-written snapshot
// (tests/fixtures/snapshot.json). Networks in the fixture, in ppm as CaCO3:
//   101 RED NORTE   CORUÑA (A)   GH 60  KH 41   SCAA compliant, soft-test compliant
//   102 RED SUR     CORUÑA (A)   GH 70  KH 45   SCAA partial (no TDS), soft-test compliant, sampled 2019, no K
//   201 RED VALLE   VALÈNCIA     GH 439 KH 220  non-compliant
//   202 RED HUERTA  VALÈNCIA     GH 406 KH 180  non-compliant, no located Locality, no K
//   401 RED SIERRA  MADRID       GH 25  KH 20   SCAA non-compliant, soft-test compliant
//   301 AA-RED DE ALCALA DE HENARES             no usable Report

import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { expect, test, type Page } from "@playwright/test";
import Ajv2020 from "ajv/dist/2020.js";

const here = dirname(fileURLToPath(import.meta.url));
const FIXTURE = readFileSync(join(here, "fixtures", "snapshot.json"), "utf8");
const SCHEMA = JSON.parse(readFileSync(join(here, "..", "..", "schema", "snapshot.schema.json"), "utf8"));

async function open(page: Page) {
  await page.route("**/data/snapshot.json", (route) => route.fulfill({ body: FIXTURE, contentType: "application/json" }));
  await page.addInitScript(() => {
    try {
      localStorage.clear();
    } catch {
      /* ignore */
    }
  });
  await page.goto("/");
  await expect(page.getByTestId("nearest")).toBeVisible();
}

async function mapReady(page: Page) {
  await expect(page.getByTestId("map")).toHaveAttribute("data-ready", "true", { timeout: 15_000 });
}

const listed = (page: Page) => page.getByTestId("nearest").locator("li.result");

async function listedIds(page: Page) {
  return listed(page).evaluateAll((els) => els.map((e) => (e as HTMLElement).dataset.networkId));
}

async function markerIds(page: Page) {
  const ids = await page
    .locator(".marker")
    .evaluateAll((els) => els.map((e) => `${(e as HTMLElement).dataset.networkId}:${(e as HTMLElement).dataset.style}`));
  return [...new Set(ids)].sort();
}

async function dragSelectorTo(page: Page, networkId: string) {
  const handle = await page.getByTestId("selector").boundingBox();
  const point = await page.locator(`circle.point[data-network-id="${networkId}"]`).boundingBox();
  if (!handle || !point) throw new Error("selector or point not rendered");
  // The selector's anchor is the centre of its halo circle (20px radius).
  const anchor = await page.locator(".selector-halo").boundingBox();
  await page.mouse.move(anchor!.x + anchor!.width / 2, anchor!.y + anchor!.height / 2);
  await page.mouse.down();
  await page.mouse.move(point.x + point.width / 2, point.y + point.height / 2, { steps: 12 });
  await page.mouse.up();
}

test("the snapshot fixture follows the snapshot contract", () => {
  const ajv = new Ajv2020({ allErrors: true, strict: false });
  const validate = ajv.compile(SCHEMA);
  const ok = validate(JSON.parse(FIXTURE));
  expect(validate.errors ?? []).toEqual([]);
  expect(ok).toBe(true);
});

test("dragging the selector lists the closest networks in order", async ({ page }) => {
  await open(page);
  await dragSelectorTo(page, "es-sinac:401");
  await expect.poll(() => listedIds(page)).toEqual(["es-sinac:401", "es-sinac:101", "es-sinac:102", "es-sinac:202", "es-sinac:201"]);
  // The listed networks are highlighted on the chart.
  await expect(page.locator("circle.point.is-listed")).toHaveCount(5);
});

test("the number of listed networks can be changed", async ({ page }) => {
  await open(page);
  await page.getByLabel("Networks to list").fill("2");
  await expect(listed(page)).toHaveCount(2);
  // The default selector sits on SCAA 2009's ideal (GH 68, KH 40).
  expect(await listedIds(page)).toEqual(["es-sinac:102", "es-sinac:101"]);
});

test("the listed networks are highlighted on the map", async ({ page }) => {
  await open(page);
  await mapReady(page);
  await page.getByLabel("Networks to list").fill("3");
  // RED HUERTA has no located Locality; the three closest all have one.
  await expect.poll(() => markerIds(page)).toEqual(["es-sinac:101:listed", "es-sinac:102:listed", "es-sinac:401:listed"]);
});

test("optimal mode shows compliant and partially compliant networks, styled apart", async ({ page }) => {
  await open(page);
  await mapReady(page);
  await page.getByLabel("Optimal mode: show networks that meet an active target").check();
  await expect
    .poll(() => markerIds(page))
    .toEqual(["es-sinac:101:compliant", "es-sinac:102:compliant", "es-sinac:401:compliant"]);

  // With only SCAA 2009 active, RED SUR is partially compliant and RED SIERRA drops out.
  await page.getByRole("checkbox", { name: "Soft water test target 2026" }).uncheck();
  await expect.poll(() => markerIds(page)).toEqual(["es-sinac:101:compliant", "es-sinac:102:partially_compliant"]);
  const partial = page.locator('.marker[data-network-id="es-sinac:102"]');
  const full = page.locator('.marker[data-network-id="es-sinac:101"]');
  const colours = async () => [
    await partial.evaluate((e) => getComputedStyle(e).backgroundColor),
    await full.evaluate((e) => getComputedStyle(e).backgroundColor),
  ];
  const [p, f] = await colours();
  expect(p).not.toEqual(f);
});

test("'all active targets' keeps only networks meeting every active target", async ({ page }) => {
  await open(page);
  await mapReady(page);
  await page.getByLabel("Optimal mode: show networks that meet an active target").check();
  await expect.poll(() => markerIds(page)).toHaveLength(3);
  await page.getByLabel("Networks must meet every active target").check();
  await expect.poll(() => markerIds(page)).toEqual(["es-sinac:101:compliant", "es-sinac:102:compliant"]);
});

test("hometown search lists every network of a multi-network municipality", async ({ page }) => {
  await open(page);
  await page.getByLabel("Find your town").fill("coruña");
  await page.getByTestId("search-results").getByRole("button", { name: /CORUÑA \(A\)/ }).click();
  await expect(page.getByTestId("municipality-name")).toHaveText("CORUÑA (A)");
  const rows = page.getByTestId("municipality-networks").locator("[data-network-id]");
  await expect(rows).toHaveCount(2);
  await expect(rows.nth(0)).toContainText("RED NORTE");
  await expect(rows.nth(1)).toContainText("RED SUR");
  await expect(rows.nth(1).locator('[data-target="scaa-2009"]')).toHaveAttribute("data-status", "partially_compliant");
});

test("search also finds a municipality through one of its localities", async ({ page }) => {
  await open(page);
  await page.getByLabel("Find your town").fill("Oza");
  await expect(page.getByTestId("search-results")).toContainText("CORUÑA (A)");
  await expect(page.getByTestId("search-results")).toContainText("Includes OZA");
});

test("the municipality colour follows the most populous network", async ({ page }) => {
  await open(page);
  await page.getByLabel("Find your town").fill("coruña");
  await page.getByTestId("search-results").getByRole("button").first().click();
  await expect(page.getByTestId("colour-from")).toContainText("RED NORTE");
  // RED NORTE's General Hardness (59.9), not RED SUR's (70.0) nor any average of the two.
  await expect(page.getByTestId("colour-value")).toHaveText("On the current map: 60 ppm CaCO₃, sampled on 1 June 2026.");
});

test("hardness maps use the Current Report; single-Parameter maps use the latest Report with its date", async ({ page }) => {
  await open(page);
  await page.getByLabel("Find your town").fill("alcala");
  await page.getByTestId("search-results").getByRole("button").first().click();
  // Alcalá's network has no usable Report: it is left blank on the General Hardness map.
  await expect(page.getByTestId("colour-value")).toContainText("left blank");
  await page.getByLabel("Colour municipalities by").selectOption({ label: "Sulphate" });
  await expect(page.getByTestId("colour-value")).toHaveText("On the current map: 22 mg/L, sampled on 27 May 2026.");
});

test("a network's details show every Water Target, active or not", async ({ page }) => {
  await open(page);
  await page.getByRole("checkbox", { name: "Soft water test target 2026" }).uncheck();
  await page.locator('li.result[data-network-id="es-sinac:101"] button').click();
  await expect(page.locator('.compliance[data-target="soft-test"]')).toHaveAttribute("data-status", "compliant");
  await expect(page.locator('.compliance[data-target="scaa-2009"]')).toHaveAttribute("data-status", "compliant");
});

test("the unit toggle changes displayed values but not the selector results", async ({ page }) => {
  await open(page);
  await dragSelectorTo(page, "es-sinac:401");
  await expect.poll(() => listedIds(page)).toHaveLength(5);
  const before = await listedIds(page);
  const sierra = page.locator('li.result[data-network-id="es-sinac:401"] [data-quantity="general_hardness"]');
  await expect(sierra).toHaveText("GH 25 ppm CaCO₃");
  await page.getByRole("button", { name: "°dH" }).click();
  await expect(sierra).toHaveText("GH 1.4 °dH");
  expect(await listedIds(page)).toEqual(before);
  await page.getByRole("button", { name: "°f" }).click();
  await expect(sierra).toHaveText("GH 2.5 °f");
  expect(await listedIds(page)).toEqual(before);
});

test("the language toggle switches interface text but not place names", async ({ page }) => {
  await open(page);
  await expect(page.getByRole("heading", { name: "Closest water to the selector" })).toBeVisible();
  const names = await listed(page).locator(".result-name, .result-place").allTextContents();
  await page.getByRole("button", { name: "ES", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Agua más parecida al selector" })).toBeVisible();
  await expect(page.getByLabel("Busca tu municipio")).toBeVisible();
  expect(await listed(page).locator(".result-name, .result-place").allTextContents()).toEqual(names);
  expect(names).toContain("CORUÑA (A)");
});

test("the age filter hides networks whose Current Report is too old", async ({ page }) => {
  await open(page);
  await expect(listed(page)).toHaveCount(5);
  await page.getByLabel("Reports no older than").selectOption({ label: "5 years" });
  await expect(listed(page)).toHaveCount(4);
  expect(await listedIds(page)).not.toContain("es-sinac:102");
  await expect(page.locator('circle.point[data-network-id="es-sinac:102"]')).toHaveCount(0);
});

test("the Secondary Parameter filter hides networks without potassium, sulphate and chloride", async ({ page }) => {
  await open(page);
  await page.getByLabel("Only complete profiles (potassium, sulphate and chloride published)").check();
  await expect(listed(page)).toHaveCount(3);
  expect((await listedIds(page)).sort()).toEqual(["es-sinac:101", "es-sinac:201", "es-sinac:401"]);
});

test("a network's details show its Report, Compliance Limit by Limit and Provenance", async ({ page }) => {
  await open(page);
  await page.locator('li.result[data-network-id="es-sinac:102"] button').click();
  await expect(page.getByTestId("network-name")).toHaveText("RED SUR");
  await expect(page.getByTestId("report-age")).toContainText("10 March 2019");
  const scaa = page.locator('.compliance[data-target="scaa-2009"]');
  await expect(scaa).toHaveAttribute("data-status", "partially_compliant");
  await expect(scaa.locator('tr[data-quantity="tds"]')).toHaveAttribute("data-status", "unknown");
  await expect(scaa.locator('tr[data-quantity="tds"]')).toContainText("Unknown: not in this Report");
  await expect(scaa.locator('tr[data-quantity="ph"]')).toHaveAttribute("data-status", "pass");
  // SCAA's sodium is a Target Value: shown for reference, not judged.
  await expect(scaa.locator('tr.target-value[data-quantity="sodium"]')).toContainText("reference only");
  // General Hardness is derived, and says from what.
  await expect(page.locator('.report table.derived tr[data-quantity="general_hardness"]')).toContainText("Derived from calcium 18 mg/L, magnesium 6.1 mg/L");
});

test("provenance links point to the original analysis", async ({ page }) => {
  await open(page);
  await page.locator('li.result[data-network-id="es-sinac:101"] button').click();
  await expect(page.getByTestId("provenance-link")).toHaveAttribute(
    "href",
    "https://sinac.sanidad.gob.es/CiudadanoWeb/ciudadano/detalleBoletin.do?idBoletin=9001&idRed=1&codMunicipio=1&codProvincia=1",
  );
  await expect(page.getByTestId("provenance")).toContainText("LABORATORIO DE PRUEBA");
  await expect(page.getByTestId("footer")).toContainText("Fuente: SINAC – Ministerio de Sanidad");
  await expect(page.getByTestId("footer")).toContainText("OpenStreetMap");
  await expect(page.getByTestId("footer")).toContainText("not affiliated");
});

test("a network without a usable Report says so", async ({ page }) => {
  await open(page);
  await page.getByLabel("Find your town").fill("alcala");
  await page.getByTestId("search-results").getByRole("button").first().click();
  await page.locator('[data-network-id="es-sinac:301"] button').click();
  await expect(page.getByTestId("no-report")).toContainText("No usable Report");
});

test("clicking a point on the chart opens that network", async ({ page }) => {
  await open(page);
  await page.locator('circle.point[data-network-id="es-sinac:201"]').click({ force: true });
  await expect(page.getByTestId("network-name")).toHaveText("RED VALLE");
});
