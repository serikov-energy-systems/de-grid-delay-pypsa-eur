# Delayed HVDC corridors in 2030: what changes in the 50Hertz control area?

A self-directed study with PyPSA-Eur v2026.11.1, PyPSA and HiGHS (November 2026) by
Mikhail Serikov.

> Stylised study on open data with one weather year. It is not a forecast, not a grid
> development plan and not a position of 50Hertz or any other organisation.

## Question

The German north-south HVDC corridors are planned to be in operation by 2030. If they
come later, what happens to wind and solar curtailment, line loading, nodal prices and
operating cost, in the 50Hertz control area and in the rest of Germany?

## Scenarios

| | Grid in 2030 | Calculation |
|---|---|---|
| A | all listed projects up to 2030 in operation | capacity expansion and dispatch |
| B | corridor DC5 (SuedOstLink) delayed | dispatch of the fleet of A |
| C | corridors DC1 to DC5 delayed | dispatch of the fleet of A |

The fleet is optimised once, for the grid as planned. In B and C it stays as it is and
only operation is optimised again, so the differences show a grid that comes late for a
system built to rely on it. Unserved demand is allowed at 10,000 EUR/MWh (assumption).

## Results

Model year 2030 with the weather and demand of 2013. All three scenarios are solved to
optimality, no demand is left unserved and the nodal power balance holds to within
0.001 MW.

| Per year | A | B | C |
|---|---:|---:|---:|
| Curtailed wind and solar, 50Hertz zone (TWh) | 21.7 | 25.9 | 27.1 |
| Curtailed wind and solar, rest of Germany (TWh) | 7.6 | 6.9 | 12.0 |
| Net exports of the zone (TWh) | 32.7 | 28.3 | 28.1 |
| Mean nodal price, zone (EUR/MWh) | 44.8 | 44.3 | 46.6 |
| Mean nodal price, rest of Germany (EUR/MWh) | 50.7 | 51.2 | 53.4 |
| System operating cost (million EUR) | 16,552 | 16,748 | 17,679 |

- **SuedOstLink alone (B).** The zone exports 4.4 TWh less and curtails 4.2 TWh more.
  Curtailment in the rest of Germany falls by 0.6 TWh. Operating cost of the whole
  system rises by 196 million EUR.
- **All five corridors (C).** The zone curtails 5.3 TWh more than in A, while the delay
  of SuedOstLink alone already adds 4.2 TWh. The rest of Germany curtails 4.5 TWh more
  and operating cost rises by 1,127 million EUR.
- **Prices.** In B the mean nodal price of the zone is lower than in A, with less export
  and more curtailment in the zone; in C it is higher. In the rest of Germany it rises in
  both.
- **Lines.** In A, SuedOstLink carries on average 92% of its capacity and is full in 84%
  of the time steps ([`branch_loading.csv`](results/grid-delay-2013/branch_loading.csv)).
- **Level of curtailment.** Already in A, 17% of the available wind and solar energy of
  the zone is curtailed. The fleet of 2030 meets the demand of 2013 without new flexible
  demand, and the optimisation adds no capacity in Germany, neither generation nor
  storage. It adds 6 GW of onshore wind and 79 GW of solar in the neighbouring countries.

### How far the results depend on two choices

**Ties between wind and solar plants.** PyPSA-Eur adds small random numbers to marginal
costs. Where several plants can be curtailed at the same system cost, these numbers
decide which one. [`scripts/check_cost_ties.py`](scripts/check_cost_ties.py) repeats the
three dispatch runs with one common cost for all wind and solar plants
([`equal_costs.csv`](results/grid-delay-2013/equal_costs.csv)). Curtailment in the zone
changes by about 0.2 TWh at most, prices and operating cost hardly move. Curtailment in
the rest of Germany is 1.6 to 2.3 TWh higher, so its level is much less certain than that
of the zone. Its change against A becomes -0.7 TWh in B and 5.1 TWh in C instead of -0.6
and 4.5 TWh.

**Installed solar.** With German solar as listed by the model (74 GW instead of 117 GW,
tables in [`results/grid-delay-2013-register/`](results/grid-delay-2013-register/)) the
zone curtails 15.6, 18.9 and 19.3 TWh in A, B and C. Operating cost rises against A by
177 million EUR in B and 1,096 million EUR in C. The direction of the main results is the
same. To repeat that run, set `capacity_floors: []` in
[`config/study.yaml`](config/study.yaml) and delete the model's `composed_2030.nc` of
the run.

In the runs behind these tables the ship density raster of PyPSA-Eur was copied from the
one-week check run, which covers the same area, because that step did not fit on the
disk.

## Model set-up

- Electricity only, 27 nodes: the 16 German federal states and one node for each of AT,
  BE, CH, CZ, DK, FR, LU, NL, NO, PL and SE.
- The 50Hertz zone is approximated by whole federal states: Berlin, Brandenburg, Hamburg,
  Mecklenburg-Vorpommern, Saxony, Saxony-Anhalt and Thuringia.
- Weather and electricity demand of 2013, 6-hour steps, technology costs for 2030.
- Starting fleet: the power plant list of PyPSA-Eur, for German wind and solar taken
  from the Marktstammdatenregister, with plants still in operation in 2030 and units
  registered with commissioning dates up to 2030. For Germany this gives 118.5 GW of
  onshore wind (67.2 GW of it dated up to 2025) and 13.0 GW of offshore wind. Solar is
  raised to 117 GW (see below). The optimisation of A can add onshore and offshore
  wind, solar, open and combined cycle gas turbines, batteries and hydrogen storage.
- CO2 price of 100 EUR/t instead of an emission cap (assumption).
- Transmission: base grid from OpenStreetMap plus the project lists of the model up to
  2030, no further expansion, AC lines usable up to 70% of their rating, DC links up to
  100%, no losses.
- Solver HiGHS (interior point; the expansion run with crossover).

Settings: [`config/base.yaml`](config/base.yaml) on top of the model defaults,
[`config/annual.yaml`](config/annual.yaml) and [`config/study.yaml`](config/study.yaml).

## Corrections to the input data

These were found while checking the clustered network and a first annual run. The model
code is not changed; the corrections work through its own settings, filtered project
lists and two steps on the network files.

1. **Projects after 2030.** PyPSA-Eur adds every listed project regardless of its build
   year. [`scripts/prepare_projects.py`](scripts/prepare_projects.py) writes copies of
   the lists limited to 2030.
2. **SuedOstLink counted twice.** The TYNDP 2020 list (TYNDP2020_22) and the NEP list
   (DC5) both contain it with different coordinates. The TYNDP entry is removed.
3. **SuedOstLink+ (DC20)** is dated 2032 on
   [netzausbau.de](https://www.netzausbau.de/Vorhaben/ansicht/de.html?nummer=5a&gruppe=bbplg)
   (read on 28 November 2026) and is therefore not part of 2030.
4. **Hansa PowerBridge** (TYNDP2020_38) is removed because
   [Svenska kraftnät ended the project](https://www.svk.se/en/about-us/news/news/svenska-kraftnat-ends-the-hansa-powerbridge-project-after-the-governments-rejection).
5. **One-directional project links.** New DC links came in with `p_min_pu = 0`; they are
   set to run in both directions.
6. **Node positions.** The Hamburg node had the coordinates of the Lower Saxony node, so
   the line between them was 0 km long; the Danish node lay outside its region.
   [`scripts/fix_coordinates.py`](scripts/fix_coordinates.py) moves such nodes into their
   region and recomputes the line lengths.
7. **German solar.** The list holds 63 GW of solar dated up to 2025 and 74 GW up to
   2030, while 117 GW were installed at the end of 2025
   ([Bundesnetzagentur, first figures of 8 January 2026](https://www.bundesnetzagentur.de/SharedDocs/Pressemitteilungen/DE/2026/20260108_EEG.html)).
   [`scripts/set_capacity_floor.py`](scripts/set_capacity_floor.py) scales German solar
   to 117 GW in proportion to the listed distribution. The same release gives 68.1 GW
   of onshore wind, close to the 67.2 GW of the list.

## Evaluation

[`src/grid_delay/metrics.py`](src/grid_delay/metrics.py), for the zone, the rest of
Germany and the system:

- curtailment of wind and solar (available minus used energy; run-of-river not included),
- demand-weighted nodal price,
- system operating cost (marginal costs including the CO2 price, without investment and
  without unserved energy),
- CO2 emissions of German generators, net exports of the zone, unserved energy,
- mean loading and share of congested hours of each AC line and DC link at the zone
  (`branch_loading.csv`; the average `zone_mean_congested_share` in `summary.csv` covers
  the branches present in a scenario, so it cannot be compared between scenarios with
  and without a corridor),
- the largest violation of the nodal power balance (a run stops above 0.01 MW).

## Reproduce

Tested on Windows 11 with Git Bash only (the memory check uses PowerShell). Needed:
[pixi](https://pixi.sh), about 25 GB of free disk space and 8 GB of free memory. The
model environment takes 4.7 GB, the data about 9 GB (with a 6.6 GB weather file) and
the ship traffic step of PyPSA-Eur needs about 10 GB for a moment; the package cache
comes on top.

```bash
git clone --branch v2026.11.1 https://github.com/PyPSA/pypsa-eur "$HOME/pypsa-eur"
cd "$HOME/pypsa-eur" && pixi install

cd /path/to/this/repository
pixi run --manifest-path "$HOME/pypsa-eur/pixi.toml" python -m venv --system-site-packages .venv
.venv/Scripts/python.exe -m pip install -r requirements-study.txt

./run_study.sh annual
```

`run_study.sh annual` downloads the data, builds the network, optimises A, dispatches
A, B and C, repeats the dispatch for the check of cost ties and writes tables and German
slides to `results/grid-delay-2013/`. On a laptop (Intel i7-8550U, one core) the
optimisation of A takes about 2.5 hours and each dispatch about 4 minutes of solver time,
without downloads and network building. A model step that stops, for example for lack of
memory, is retried from the last finished step ([`run_snakemake.sh`](run_snakemake.sh)).
`./run_study.sh debug` runs the same chain for one week of March 2013 without hydro
power, as a check of the code; its numbers mean nothing. Other locations of the model,
pixi or the Python environment can be set with `PYPSA_EUR_DIR`, `PIXI` and
`STUDY_PYTHON`, also in a file `local.env`.

The scripts write into the model folder (`data/transmission_projects/study2030_*`,
`resources/`, `results/`).

Tests (a two-node network with a known solution) and style check:

```bash
./run_python.sh -m pytest -q -p no:cacheprovider tests
./run_python.sh -m ruff check .
```

## Limits

- One weather year and the demand of 2013 without additional electrification.
- One node per federal state: congestion inside a state is invisible, and the zone
  border follows state borders.
- No grid losses, n-1 security only through the 70% limit, 6-hour steps.
- One nodal optimisation: no separate market clearing and redispatch, so nodal prices
  are not a forecast of the German price zone.
- The fleet of B and C does not adapt to the delay.
- No combined heat and power and no minimum output of power plants. Lignite and hard
  coal hardly run at 100 EUR/t, so emissions are far below today's level and are not
  a projection.
- Wind capacity follows the register's dated units, not the German targets for 2030.
- Project dates come from the model's lists and the project pages named above; they can
  change.

## Data and licences

PyPSA-Eur is developed by its contributors and released under the MIT licence; its input
data have their own terms (see the model's `doc/data_sources.md`). This repository
contains neither model code nor input data.

Code: MIT licence. Data keep the licences of their sources.
