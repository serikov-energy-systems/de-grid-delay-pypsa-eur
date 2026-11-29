"""Build delay scenarios from an optimised network and dispatch them."""

from __future__ import annotations

import pypsa

LOAD_SHEDDING = "load shedding"


def fixed_fleet(n: pypsa.Network) -> pypsa.Network:
    """Copy the network with all optimised capacities fixed and no system limits."""
    fixed = n.copy()
    fixed.optimize.fix_optimal_capacities()
    if len(fixed.global_constraints):
        fixed.remove("GlobalConstraint", fixed.global_constraints.index)
    return fixed


def apply_delay(
    n: pypsa.Network, corridors: list[str], links: dict[str, list[str]]
) -> dict[str, list[str]]:
    """Set the capacity of the delayed corridors to zero (in place).

    ``links`` maps a corridor such as ``DC5`` to its link names in the network.
    """
    removed: dict[str, list[str]] = {}
    for corridor in corridors:
        names = links.get(corridor, [])
        missing = [name for name in names if name not in n.links.index]
        if not names or missing:
            raise ValueError(f"Links of corridor {corridor} not found: {missing}")
        n.links.loc[names, "p_nom"] = 0.0
        removed[corridor] = list(names)
    return removed


def add_load_shedding(n: pypsa.Network, cost: float) -> None:
    """Add an expensive generator at every bus with demand (in place)."""
    buses = n.loads.bus.unique()
    peak = (
        n.get_switchable_as_dense("Load", "p_set").T.groupby(n.loads.bus).sum().T.max()
    )
    if LOAD_SHEDDING not in n.carriers.index:
        n.add("Carrier", LOAD_SHEDDING)
    n.add(
        "Generator",
        [f"{bus} {LOAD_SHEDDING}" for bus in buses],
        bus=list(buses),
        carrier=LOAD_SHEDDING,
        p_nom=[float(peak.loc[bus]) for bus in buses],
        marginal_cost=cost,
    )


def dispatch(n: pypsa.Network, solver_name: str, solver_options: dict) -> None:
    """Optimise operation and fail unless the solver reports an optimum."""
    status, condition = n.optimize(
        solver_name=solver_name, solver_options=solver_options
    )
    if status != "ok" or condition != "optimal":
        raise RuntimeError(f"Dispatch failed: status {status}, condition {condition}")


def build_scenario(
    solved: pypsa.Network,
    delayed: list[str],
    links: dict[str, list[str]],
    shedding_cost: float,
) -> tuple[pypsa.Network, dict[str, list[str]]]:
    """Fixed fleet of the solved network with the delayed corridors removed."""
    n = fixed_fleet(solved)
    removed = apply_delay(n, delayed, links)
    add_load_shedding(n, shedding_cost)
    return n, removed
