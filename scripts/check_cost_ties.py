"""Does the split of curtailment depend on the small marginal costs of wind and solar?

PyPSA-Eur adds small random numbers to marginal costs. Where several wind and solar
plants can be curtailed at the same system cost, these differences decide which one.
This check dispatches every scenario again with one common value for all of them and
writes the same key figures as the study.

Usage:
    python scripts/check_cost_ties.py SOLVED_NETWORK OUTPUT_CSV [--config config/study.yaml]
"""

from __future__ import annotations

import argparse
import gc
from pathlib import Path

import pandas as pd
import pypsa
import yaml

from grid_delay import metrics, scenarios


def set_common_cost(n: pypsa.Network) -> float:
    """Give all wind and solar generators their mean marginal cost (in place)."""
    names = n.generators.index[n.generators.carrier.isin(metrics.VRE_CARRIERS)]
    cost = float(n.generators.marginal_cost[names].mean())
    n.generators.loc[names, "marginal_cost"] = cost
    return cost


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("solved_network", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--config", type=Path, default=Path("config/study.yaml"))
    args = parser.parse_args()
    config = yaml.safe_load(args.config.read_text(encoding="utf-8"))
    solved = pypsa.Network(args.solved_network)
    rows = {}
    for key, spec in config["scenarios"].items():
        n, _ = scenarios.build_scenario(
            solved,
            spec["delayed"],
            config["corridor_links"],
            config["load_shedding_cost_eur_per_mwh"],
        )
        set_common_cost(n)
        scenarios.dispatch(n, config["solver"]["name"], config["solver"]["options"])
        rows[key] = metrics.summary(n, config["zone_regions"])
        print(f"Scenario {key}: optimal", flush=True)
        # the solver model stays attached to the network and takes several GB
        del n
        gc.collect()
    table = pd.DataFrame(rows).rename_axis("metric")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    table.to_csv(args.output, float_format="%.6g")
    print(table.to_string())


if __name__ == "__main__":
    main()
