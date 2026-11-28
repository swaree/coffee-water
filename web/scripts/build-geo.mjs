// Copies reference boundaries into public/geo/ for the map:
// - countries (Natural Earth via world-atlas), tagged with ISO alpha-2 codes for Europe so
//   the map can grey out countries without data;
// - Spanish municipalities (IGN via es-atlas), keyed by INE code.
import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { createRequire } from "node:module";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const require = createRequire(import.meta.url);
const here = dirname(fileURLToPath(import.meta.url));
const out = join(here, "..", "public", "geo");
mkdirSync(out, { recursive: true });

// ISO 3166-1 numeric -> alpha-2, for the countries listed in sources/registry.yaml.
const EUROPE = {
  "008": "AL", "020": "AD", "040": "AT", "112": "BY", "056": "BE", "070": "BA", "100": "BG", "191": "HR",
  "196": "CY", "203": "CZ", "208": "DK", "233": "EE", "246": "FI", "250": "FR", "276": "DE", "300": "GR",
  "348": "HU", "352": "IS", "372": "IE", "380": "IT", "-99": "XK", "428": "LV", "438": "LI", "440": "LT",
  "442": "LU", "470": "MT", "498": "MD", "492": "MC", "499": "ME", "528": "NL", "807": "MK", "578": "NO",
  "616": "PL", "620": "PT", "642": "RO", "643": "RU", "674": "SM", "688": "RS", "703": "SK", "705": "SI",
  "724": "ES", "752": "SE", "756": "CH", "792": "TR", "804": "UA", "826": "GB", "336": "VA",
};

const world = JSON.parse(readFileSync(require.resolve("world-atlas/countries-50m.json"), "utf8"));
for (const g of world.objects.countries.geometries) {
  const iso = EUROPE[String(g.id)] ?? (g.properties?.name === "Kosovo" ? "XK" : null);
  g.properties = { ...(g.properties ?? {}), iso_a2: iso };
}
delete world.objects.land;
writeFileSync(join(out, "countries-50m.json"), JSON.stringify(world));

const spain = readFileSync(require.resolve("es-atlas/es/municipalities.json"));
writeFileSync(join(out, "es-municipalities.json"), spain);
console.log("geo files written to", out);
