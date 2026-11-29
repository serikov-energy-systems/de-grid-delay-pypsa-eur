"""Tests on a small network with a known solution.

Wind in the north (zone), demand in the south, one HVDC link ``DC5`` and one
more expensive gas plant in the south. Two snapshots of six hours.
"""

import sys
from pathlib import Path

import geopandas as gpd
import pandas as pd
import pypsa
import pytest
from pptx import Presentation
from shapely.geometry import box

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_cost_ties import set_common_cost
from fix_coordinates import misplaced_buses, move_buses
from prepare_projects import filter_by_year
from set_capacity_floor import raise_to_floor

from grid_delay import metrics, run, scenarios, slides

NORTH, SOUTH = "DE8AC", "DE2AC"
LINKS = {"DC5": ["DC5"], "DC7": ["missing"]}
OPTIONS = {"solver": "simplex"}


def small_network() -> pypsa.Network:
    n = pypsa.Network()
    n.set_snapshots(pd.date_range("2013-01-01", periods=2, freq="6h"))
    n.snapshot_weightings.loc[:, :] = 6.0
    n.add("Carrier", ["AC", "DC", "onwind"])
    n.add("Carrier", "CCGT", co2_emissions=0.2)
    n.add("Bus", [NORTH, SOUTH], carrier="AC", country="DE")
    n.add(
        "Generator",
        "wind",
        bus=NORTH,
        carrier="onwind",
        p_nom=100.0,
        p_max_pu=[1.0, 0.5],
        marginal_cost=0.0,
    )
    n.add(
        "Generator",
        "gas",
        bus=SOUTH,
        carrier="CCGT",
        p_nom=200.0,
        efficiency=0.5,
        marginal_cost=100.0,
    )
    n.add("Load", "demand", bus=SOUTH, p_set=80.0)
    n.add("Load", "local", bus=NORTH, p_set=20.0)
    n.add(
        "Link",
        "DC5",
        bus0=NORTH,
        bus1=SOUTH,
        carrier="DC",
        p_nom=60.0,
        p_min_pu=-1.0,
    )
    return n


def solved(delayed):
    n, removed = scenarios.build_scenario(small_network(), delayed, LINKS, 10000.0)
    scenarios.dispatch(n, "highs", OPTIONS)
    return n, removed


@pytest.mark.parametrize("corridor", ["DC7", "DC9"])
def test_unknown_corridor_raises(corridor):
    with pytest.raises(ValueError):
        scenarios.apply_delay(small_network(), [corridor], LINKS)


def test_scenario_leaves_the_input_network_unchanged():
    original = small_network()
    scenarios.build_scenario(original, ["DC5"], LINKS, 10000.0)
    assert original.links.p_nom["DC5"] == 60.0
    assert len(original.generators) == 2


def test_energy_figures_with_the_link():
    n, _ = solved([])
    zone = metrics.zone_buses(n, ["DE8"])
    assert list(zone) == [NORTH]
    energy = metrics.vre_energy(n, zone)
    # available 6 h * (100 + 50) MW; used 20 MW local plus export of at most 60 MW
    assert energy["vre_available_twh"] == pytest.approx(900 / 1e6)
    assert energy["vre_used_twh"] == pytest.approx(6 * (80 + 50) / 1e6)
    assert metrics.net_exports(n, zone) == pytest.approx(6 * (60 + 30) / 1e6)
    assert metrics.balance_error(n) < 1e-6


def test_delay_raises_cost_curtailment_and_emissions():
    on_time, _ = solved([])
    late, removed = solved(["DC5"])
    zone = metrics.zone_buses(on_time, ["DE8"])
    assert removed == {"DC5": ["DC5"]}
    # gas runs 20 and 50 MW with the link and 80 MW in both steps without it
    assert metrics.operating_cost(on_time) == pytest.approx(6 * 70 * 100 / 1e6)
    assert metrics.operating_cost(late) == pytest.approx(6 * 160 * 100 / 1e6)
    curtailed = metrics.vre_energy(late, zone)["vre_curtailed_twh"]
    assert curtailed == pytest.approx(6 * (80 + 30) / 1e6)
    assert metrics.emissions(late, late.buses.index) == pytest.approx(
        6 * 160 * 0.2 / 0.5 / 1e6
    )
    assert metrics.load_shed(late, late.buses.index) == pytest.approx(0.0)


def test_prices_and_loading():
    n, _ = solved([])
    south = pd.Index([SOUTH])
    north = pd.Index([NORTH])
    assert metrics.nodal_price(n, south) == pytest.approx(100.0)
    # first step: the link is full and wind is curtailed (price 0);
    # second step: the link has room, so the north sees the gas price
    assert metrics.nodal_price(n, north) == pytest.approx(50.0)
    loading = metrics.branch_loading(n, north)
    assert loading.loc["DC5", "mean_loading"] == pytest.approx(0.75)
    assert loading.loc["DC5", "congested_share"] == pytest.approx(0.5)


def test_load_shedding_when_supply_is_missing():
    n = small_network()
    n.generators.loc["gas", "p_nom"] = 0.0
    scenario, _ = scenarios.build_scenario(n, ["DC5"], LINKS, 10000.0)
    scenarios.dispatch(scenario, "highs", OPTIONS)
    shed = metrics.load_shed(scenario, scenario.buses.index)
    assert shed == pytest.approx(2 * 6 * 80 / 1e3)
    assert metrics.operating_cost(scenario) == pytest.approx(0.0)


def test_capacity_floor_scales_in_proportion_and_only_upwards():
    n = small_network()
    n.add("Carrier", "solar")
    n.add(
        "Generator",
        ["pv north", "pv south"],
        bus=[NORTH, SOUTH],
        carrier="solar",
        p_nom=[10.0, 30.0],
        p_nom_min=[10.0, 30.0],
        p_nom_extendable=True,
    )
    assert raise_to_floor(n, "DE", "solar", 100.0) == pytest.approx(2.5)
    assert list(n.generators.p_nom[["pv north", "pv south"]]) == [25.0, 75.0]
    assert list(n.generators.p_nom_min[["pv north", "pv south"]]) == [25.0, 75.0]
    assert n.generators.p_nom["gas"] == 200.0
    assert raise_to_floor(n, "DE", "solar", 80.0) == 1.0
    with pytest.raises(ValueError):
        raise_to_floor(n, "FR", "solar", 80.0)


def test_filter_by_year():
    projects = pd.DataFrame({"build_year": [2027, 2030, 2037]}, index=list("abc"))
    assert list(filter_by_year(projects, 2030).index) == ["a", "b"]
    projects.loc["a", "build_year"] = None
    with pytest.raises(ValueError):
        filter_by_year(projects, 2030)


def test_misplaced_bus_is_moved_and_line_length_updated():
    n = pypsa.Network()
    n.add("Bus", ["a", "b"], x=[10.0, 10.0], y=[52.0, 52.0])
    n.add("Line", "ab", bus0="a", bus1="b", length=0.0)
    regions = gpd.GeoDataFrame(
        {"name": ["a", "b"]},
        geometry=[box(9.5, 51.5, 10.5, 52.5), box(9.5, 53.0, 10.5, 54.0)],
        crs="EPSG:4326",
    )
    moved = misplaced_buses(n, regions)
    assert list(moved) == ["b"]
    assert move_buses(n, moved) == ["ab"]
    # 1.5 degrees of latitude
    assert n.lines.length["ab"] == pytest.approx(166.8, abs=0.5)


def test_german_number_format():
    assert slides.german(1234.56) == "1.234,6"
    assert slides.german(-0.001, 1) == "0,0"
    assert slides.signed(2.0, 0) == "+2"
    assert slides.signed(-2.0, 0) == "-2"
    assert slides.period_label(8760) == "pro Jahr"
    assert slides.period_label(168) == "in 7 Tagen"
    assert slides.region_name("DE8AC") == "Mecklenburg-Vorpommern"


def test_slides_are_built_from_the_result_tables(tmp_path):
    config = {
        "zone_regions": ["DE8"],
        "scenarios": {
            "A": {"label": "mit Leitung", "delayed": []},
            "B": {"label": "ohne Leitung", "delayed": ["DC5"]},
        },
        "corridor_links": {"DC5": ["DC5"]},
        "load_shedding_cost_eur_per_mwh": 10000,
        "solver": {"name": "highs", "options": OPTIONS},
    }
    path = tmp_path / "solved.nc"
    small_network().export_to_netcdf(path)
    table = run.run(path, tmp_path / "results", config)
    assert table.loc["period_hours", "A"] == 12
    slides.build(tmp_path / "results", tmp_path / "deck.pptx", config)
    deck = Presentation(tmp_path / "deck.pptx")
    assert len(deck.slides) == 6
    text = " ".join(
        shape.text_frame.text
        for slide in deck.slides
        for shape in slide.shapes
        if shape.has_text_frame
    )
    assert "Methodik" in text
    # the key result of the first slide is the difference between B and A
    extra = (
        table.loc["system_operating_cost_meur", "B"]
        - table.loc["system_operating_cost_meur", "A"]
    )
    assert f"Betriebskosten {slides.signed(extra, 0)} Mio. €" in text
    assert deck.core_properties.author == "Serikov Michael"
    assert "Prüfrechnung" not in text
    # with a check table the largest gap to the study appears on the slides
    check = table.copy()
    check.loc["rest_vre_curtailed_twh", "B"] += 2.5
    check.to_csv(tmp_path / "results" / "equal_costs.csv")
    slides.build(tmp_path / "results", tmp_path / "checked.pptx", config)
    checked = " ".join(
        shape.text_frame.text
        for shape in Presentation(tmp_path / "checked.pptx").slides[2].shapes
        if shape.has_text_frame
    )
    assert "übrigen Deutschland bis 2,50 TWh" in checked


def test_common_cost_only_changes_wind_and_solar():
    n = small_network()
    n.add(
        "Generator",
        "wind two",
        bus=SOUTH,
        carrier="onwind",
        p_nom=10.0,
        marginal_cost=0.02,
    )
    assert set_common_cost(n) == pytest.approx(0.01)
    assert list(n.generators.marginal_cost[["wind", "wind two"]]) == [0.01, 0.01]
    assert n.generators.marginal_cost["gas"] == 100.0
