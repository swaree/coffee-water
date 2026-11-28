# Pipeline test fixtures

Seam 1 runs the whole pipeline against these saved inputs. Nothing here is hand-edited.

## `sinac/`

Real SINAC pages, recorded on 2026-11-28 through the SINAC Adapter itself, so each
request matches exactly what the Adapter asks for. `index.json` maps each request to its
saved response. To re-record (it overwrites nothing that is already recorded):

```sh
coffee-water record --fixtures tests/fixtures/sinac \
  --region 9 --region 10 --region 13 --region 14 \
  --municipality 08019 --municipality 28005 --municipality 28079 \
  --municipality 30030 --municipality 46220 --municipality 46250 \
  --network 57 --network 68 --network 76 --network 3304 --network 244 --network 9739 \
  --network 179 --network 180 --network 24107 --network 9718 --network 21339
```

| Network | Why it is here |
|---|---|
| Barcelona 57, 68, 76 | Calcium, magnesium and Published Total Hardness but no bicarbonate (no Current Report); one Municipality, three networks |
| Alcalá de Henares 3304 | No calcium or magnesium in any complete analysis; "0" for sulphate (Not Quantified); Localities matched to INE entities |
| Madrid 244 | No ions beyond the mandatory set |
| Murcia 9739 (La Ladera) | Only analyses from 2010–2017; "Sin datos en SINAC" in its summary panel |
| Valencia 179, 180, 24107 | Calcium, magnesium, published total alkalinity and pH: a Current Report; real Discrepancies ("Dureza total" 43 mg/L) |
| Valencia 9718 | Alkalinity and calcium/magnesium only in different analyses: never combined |
| Sagunto 21339 | Newest analysis lacks Essential Parameters; falls back to the 2021 one |

## `geography/es/`

A slice of the reference geography for the six municipalities above: INE population
entities (`units.csv`, from the INE Nomenclátor) and OpenStreetMap elements carrying
`ref:ine` (`places.csv`, © OpenStreetMap contributors, ODbL). Fetched with the same code as
`coffee-water geography`, restricted to those municipalities.

## `targets-wide/`

A test-only Water Target. None of the recorded networks with a Current Report sits inside
SCAA 2009 (they are all hard waters), so this target spans the Valencia values to exercise
Partially Compliant with real data.
