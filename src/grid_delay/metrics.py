"""Evaluation of dispatched networks, for the whole system and for a zone.

All energies are weighted with the snapshot weightings of the network, so they
refer to the modelled period (a month or a year).
"""

from __future__ import annotations

import pandas as pd
import pypsa

from grid_delay.scenarios import LOAD_SHEDDING

VRE_CARRIERS = (
    "onwind",
    "offwind-ac",
    "offwind-dc",
    "offwind-float",
    "solar",
    "solar-hsat",
)
BRANCHES = {"Line": "s", "Link": "p", "Transformer": "s"}


def zone_buses(n: pypsa.Network, regions: list[str]) -> pd.Index:
    """AC buses of the regions (names such as ``DE8AC`` or ``DE8 0``)."""
    ac = n.buses.index[n.buses.carrier == "AC"]
    return pd.Index(
        [bus for bus in ac if bus.split(" ")[0].removesuffix("AC") in set(regions)]
    )


def _weights(n: pypsa.Network, column: str = "generators") -> pd.Series:
    return n.snapshot_weightings[column]


def vre_energy(n: pypsa.Network, buses: pd.Index) -> pd.Series:
    """Available, used and curtailed wind and solar energy in TWh."""
    gens = n.generators.index[
        n.generators.carrier.isin(VRE_CARRIERS) & n.generators.bus.isin(buses)
    ]
    p_max_pu = n.get_switchable_as_dense("Generator", "p_max_pu")[gens]
    available = p_max_pu * n.generators.p_nom[gens]
    used = n.generators_t.p.reindex(columns=gens, fill_value=0.0)
    weights = _weights(n)
    total_available = available.mul(weights, axis=0).sum().sum() / 1e6
    total_used = used.mul(weights, axis=0).sum().sum() / 1e6
    return pd.Series(
        {
            "vre_available_twh": total_available,
            "vre_used_twh": total_used,
            "vre_curtailed_twh": total_available - total_used,
        }
    )


def nodal_price(n: pypsa.Network, buses: pd.Index) -> float:
    """Demand-weighted average marginal price of the buses in EUR/MWh."""
    load = n.get_switchable_as_dense("Load", "p_set")
    load = load.T.groupby(n.loads.bus).sum().T.reindex(columns=buses, fill_value=0.0)
    energy = load.mul(_weights(n, "objective"), axis=0)
    price = n.buses_t.marginal_price[buses]
    return float((price * energy).sum().sum() / energy.sum().sum())


def operating_cost(n: pypsa.Network) -> float:
    """System operating cost in million EUR, without load shedding."""
    weights = _weights(n, "objective")
    total = 0.0
    parts = (
        ("Generator", n.generators, n.generators_t.p),
        ("Link", n.links, n.links_t.p0),
        ("StorageUnit", n.storage_units, n.storage_units_t.p_dispatch),
        ("Store", n.stores, n.stores_t.p),
    )
    for component, static, series in parts:
        if static.empty or series.empty:
            continue
        names = static.index
        if component == "Generator":
            names = names[static.carrier != LOAD_SHEDDING]
        cost = n.get_switchable_as_dense(component, "marginal_cost")[names]
        flow = series.reindex(columns=names, fill_value=0.0)
        total += (cost * flow).mul(weights, axis=0).sum().sum()
    return total / 1e6


def emissions(n: pypsa.Network, buses: pd.Index) -> float:
    """CO2 emissions of the generators at the buses in million tonnes."""
    gens = n.generators[n.generators.bus.isin(buses)]
    factor = gens.carrier.map(n.carriers.co2_emissions).fillna(0.0) / gens.efficiency
    energy = n.generators_t.p.reindex(columns=gens.index, fill_value=0.0)
    return float(energy.mul(_weights(n), axis=0).sum().mul(factor).sum() / 1e6)


def load_shed(n: pypsa.Network, buses: pd.Index) -> float:
    """Unserved energy at the buses in GWh."""
    gens = n.generators.index[
        (n.generators.carrier == LOAD_SHEDDING) & n.generators.bus.isin(buses)
    ]
    energy = n.generators_t.p.reindex(columns=gens, fill_value=0.0)
    return float(energy.mul(_weights(n), axis=0).sum().sum() / 1e3)


def net_exports(n: pypsa.Network, buses: pd.Index) -> float:
    """Net energy leaving the set of buses over lines and links in TWh."""
    weights = _weights(n)
    total = 0.0
    for component in BRANCHES:
        static = n.components[component].static
        dynamic = n.components[component].dynamic
        if static.empty:
            continue
        for end, other in (("0", "1"), ("1", "0")):
            crossing = static.index[
                static["bus" + end].isin(buses) & ~static["bus" + other].isin(buses)
            ]
            flow = dynamic["p" + end].reindex(columns=crossing, fill_value=0.0)
            total += flow.mul(weights, axis=0).sum().sum()
    return total / 1e6


def branch_loading(
    n: pypsa.Network, buses: pd.Index, threshold: float = 0.99
) -> pd.DataFrame:
    """Loading of AC lines and DC links that touch the buses.

    ``mean_loading`` is the weighted mean of flow over usable capacity,
    ``congested_share`` the weighted share of time at or above ``threshold``.
    Branches without capacity are left out.
    """
    weights = _weights(n)
    frames = []
    for component, prefix in (("Line", "s"), ("Link", "p")):
        static = n.components[component].static
        if static.empty:
            continue
        mask = static.bus0.isin(buses) | static.bus1.isin(buses)
        if component == "Link":
            mask &= static.carrier == "DC"
        names = static.index[mask & (static[prefix + "_nom"] > 0)]
        if names.empty:
            continue
        limit = n.get_switchable_as_dense(component, prefix + "_max_pu")[names]
        limit = limit * static.loc[names, prefix + "_nom"]
        loading = n.components[component].dynamic["p0"][names].abs() / limit
        frames.append(
            pd.DataFrame(
                {
                    "component": component,
                    "bus0": static.loc[names, "bus0"],
                    "bus1": static.loc[names, "bus1"],
                    "capacity_mw": limit.max(),
                    "mean_loading": loading.mul(weights, axis=0).sum() / weights.sum(),
                    "congested_share": (loading >= threshold).mul(weights, axis=0).sum()
                    / weights.sum(),
                }
            )
        )
    if not frames:
        columns = ["component", "bus0", "bus1", "capacity_mw"]
        columns += ["mean_loading", "congested_share"]
        return pd.DataFrame(columns=columns, index=pd.Index([], name="branch"))
    return pd.concat(frames).rename_axis("branch")


def balance_error(n: pypsa.Network) -> float:
    """Largest absolute violation of the power balance of any bus and snapshot (MW)."""
    balance = pd.DataFrame(0.0, index=n.snapshots, columns=n.buses.index)

    def add(series: pd.DataFrame, bus_of: pd.Series, sign: float) -> None:
        nonlocal balance
        if series.empty:
            return
        grouped = series.T.groupby(bus_of.loc[series.columns]).sum().T
        balance = balance.add(sign * grouped, fill_value=0.0)

    add(n.generators_t.p, n.generators.bus, 1.0)
    add(n.storage_units_t.p, n.storage_units.bus, 1.0)
    add(n.stores_t.p, n.stores.bus, 1.0)
    add(n.loads_t.p, n.loads.bus, -1.0)
    for component in BRANCHES:
        static = n.components[component].static
        dynamic = n.components[component].dynamic
        if static.empty:
            continue
        for end in ("0", "1"):
            add(dynamic["p" + end], static["bus" + end], -1.0)
    return float(balance.abs().max().max())


def summary(n: pypsa.Network, regions: list[str], country: str = "DE") -> pd.Series:
    """Key figures for the zone, the country and the whole system."""
    zone = zone_buses(n, regions)
    ac = n.buses[n.buses.carrier == "AC"]
    national = ac.index[ac.country == country]
    rest = national.difference(zone)
    out = {}
    for name, buses in (("zone", zone), ("rest", rest)):
        for key, value in vre_energy(n, buses).items():
            out[f"{name}_{key}"] = value
        out[f"{name}_price_eur_per_mwh"] = nodal_price(n, buses)
    # emissions and unserved energy include all buses of the country
    national_all = n.buses.index[n.buses.country == country]
    out["zone_net_exports_twh"] = net_exports(n, zone)
    out["country_emissions_mt"] = emissions(n, national_all)
    out["system_operating_cost_meur"] = operating_cost(n)
    out["system_load_shed_gwh"] = load_shed(n, n.buses.index)
    loading = branch_loading(n, zone)
    out["zone_mean_congested_share"] = (
        float(loading.congested_share.mean()) if len(loading) else float("nan")
    )
    out["balance_error_mw"] = balance_error(n)
    out["period_hours"] = float(_weights(n).sum())
    return pd.Series(out)
