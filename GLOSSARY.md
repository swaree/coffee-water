# Coffee Water

Collects official drinking-water quality data, country by country, and interprets it for coffee brewing: where tap water already sits inside published coffee-water targets, and which places match a chosen hardness profile.

## Data and its origin

**Source**:
An official publisher of drinking-water quality data for some territory (a national database, a ministry, a utility). Every value in the system comes from a Source.
_Avoid_: Country database, provider, feed

**Adapter**:
The interpreter for one Source: turns whatever the Source publishes (API, HTML, PDF, spreadsheet) into Reports and Measurements.
_Avoid_: Wrapper, scraper, interpreter, connector

**Report**:
One laboratory analysis published by a Source: one Sampling Point, one sampling date. Measurements and Derived Values only combine within the same Report.
_Avoid_: Bulletin, boletín, analysis, sample, record

**Duplicate Report**:
The same laboratory analysis published by more than one Source (same Sampling Point, sampling date and laboratory). Only the national Source's copy is kept. Reports from different Sources are otherwise never merged.
_Avoid_: Copy, overlap

**Not Quantified**:
A Parameter the Report lists without a usable value (in SINAC, a "0" for a major ion). Treated as missing, never as zero.
_Avoid_: Zero, below limit, null

**Measurement**:
A value of one Parameter as published by a Source in a Report, together with its Provenance.
_Avoid_: Datapoint, reading, sample

**Provenance**:
Where a Measurement came from: its Source, the document or URL, the date it was retrieved, and the sampling period it covers. A Measurement without Provenance does not exist in the system.
_Avoid_: Metadata, citation

**Parameter**:
One of the tracked water properties: calcium, magnesium, sodium, potassium, bicarbonate or total alkalinity, sulphate, chloride, pH, conductivity or TDS, and total hardness. Ions are expressed in mg/L of the ion itself.
_Avoid_: Variable, field, metric

**TDS**:
Total dissolved solids of the water in mg/L, measured by weighing what remains after a filtered sample is dried. Published TDS, dry mass and dry residue ("residuo seco") dried at 105 °C, 110 °C or 180 °C all count as this one Parameter. Never calculated from conductivity, and unrelated to the percent TDS of brewed coffee.
_Avoid_: Residuo seco, dry residue, mineralisation, total solids

**Residual Chlorine**:
Disinfectant (free and combined chlorine: chlorine gas, hypochlorite, chloramines) left in the network on purpose. Not a tracked Parameter. Unrelated to chloride (Cl⁻), which is tracked.
_Avoid_: Chlorine (unqualified), chloride, total chlorine

**Essential Parameter**:
A Parameter without which a Report cannot be used for coffee interpretation: calcium, magnesium, bicarbonate (or total alkalinity when the Source publishes that instead) and pH.
_Avoid_: Required field, mandatory parameter (SINAC uses "obligatorio" for a different, legal meaning)

**Secondary Parameter**:
A Parameter that refines coffee interpretation but is not needed to place a Report on the GH/KH chart: potassium, sulphate and chloride.
_Avoid_: Optional parameter

## Places

**Distribution Network**:
A piped network delivering drinking water to one or more Localities. The place the system judges: each Distribution Network has its own Current Report.
_Avoid_: Red, network (unqualified), supply, place

**Supply Zone**:
The Source's grouping of infrastructure (catchment, treatment, tanks, networks) under one operator. Recorded for Provenance; not a unit we display.
_Avoid_: Zona de abastecimiento, water zone

**Sampling Point**:
The physical spot where the sample behind a Report was taken; belongs to one Distribution Network.
_Avoid_: Tap, station, punto de muestreo

**Municipality**:
An administrative municipality, identified by its official code. Served by one or more Distribution Networks; never given values of its own beyond those of the network serving most of its population.
_Avoid_: Municipio, township, town, city

**Locality**:
A named population entity (town, village, hamlet) that a Distribution Network serves. What places a Distribution Network on the map.
_Avoid_: Localidad, núcleo, settlement

## Hardness

All hardness and alkalinity figures are expressed in ppm (mg/L) as CaCO₃.

**General Hardness (GH)**:
Calcium plus magnesium, as CaCO₃. Always a Derived Value from one Report. One axis of the chart.
_Avoid_: Total hardness (for our figure), dureza

**Calcium Hardness**:
The calcium part of General Hardness, as CaCO₃. The quantity some Water Targets (e.g. SCAA) are written in.
_Avoid_: Calcium (when meaning the CaCO₃-expressed figure)

**Magnesium Hardness**:
The magnesium part of General Hardness, as CaCO₃.

**Published Total Hardness**:
The hardness figure a Source prints itself (SINAC's "Dureza total"). Only used to detect a Discrepancy.
_Avoid_: General Hardness, total hardness (unqualified)

**Alkalinity**:
The water's acid-buffering capacity, essentially its bicarbonate, as CaCO₃. A Derived Value from the Report's bicarbonate, or its published total alkalinity when bicarbonate is absent. The other axis of the chart, labelled "KH" in the interface by coffee convention.
_Avoid_: Carbonate hardness, KH (in domain language), buffer, TAC

**Carbonate Hardness**:
In its strict chemical sense only: the part of General Hardness balanced by carbonate, i.e. the lesser of General Hardness and Alkalinity.
_Avoid_: KH, temporary hardness, alkalinity

**Permanent Hardness**:
General Hardness minus Carbonate Hardness.
_Avoid_: Non-carbonate hardness

**Derived Value**:
A value calculated by formula from Measurements of the same Report. If the Source also publishes the same quantity, our calculation prevails and the published figure is only used as a cross-check.
_Avoid_: Computed field, estimate

**Discrepancy**:
A difference between one of our Derived Values and the figure the Source published for the same quantity (e.g. our General Hardness vs the Source's total hardness). Recorded, never shown as an error, and never overrides our value.
_Avoid_: Error, mismatch

**Interpolation**:
Any estimate that fills in a value across places or across time. Forbidden: a value nobody measured is never shown.
_Avoid_: Imputation, smoothing

**Current Report**:
For a Distribution Network, the most recent Report from any of its Sampling Points that has every Essential Parameter. It is what the GH/KH chart, the selector and Compliance use. Older Reports are kept but not displayed there.
_Avoid_: Latest data, current value

## Coffee interpretation

**Water Target**:
One edition of a published recommendation for coffee brewing water, always attributed to its origin (e.g. SCAA 2009): a set of Limits and Target Values, some of which form an area on the chart. A later edition is a separate Water Target, never an edit of the earlier one. Several Water Targets coexist; a Distribution Network is judged against each one independently.
_Avoid_: Standard, optimal zone, recipe

**Limit**:
One condition of a Water Target on one quantity: a range (e.g. pH 6.5–7.5), optionally with an ideal value. Counts towards Compliance.
_Avoid_: Rule, threshold, criterion

**Target Value**:
A value a Water Target recommends for a quantity without giving a range (e.g. SCAA's sodium "at or around 10 mg/L"). Shown for reference; never counts towards Compliance.
_Avoid_: Soft limit, ideal (when no range exists)

**Project Interpretation**:
A number we chose where a Water Target's wording is vague (e.g. "at or around 40 ppm" read as 40 ± 10). Always stored and shown apart from the quoted original.
_Avoid_: Default, assumption

**Compliance**:
How a Distribution Network's Current Report measures up to one Water Target, judged Limit by Limit as pass, fail or Unknown (the Report lacks that quantity). A network is **Compliant** when every Limit passes, **Partially Compliant** when every known Limit passes but some are Unknown, and non-compliant otherwise.
_Avoid_: Optimal, good water
