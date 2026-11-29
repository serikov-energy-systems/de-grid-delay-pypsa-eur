"""Dispatch all delay scenarios and write the result tables.

Usage:
    python -m grid_delay.run SOLVED_NETWORK OUTPUT_DIR [--config config/study.yaml]
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import pandas as pd
import pypsa
import yaml

from grid_delay import metrics, scenarios

BALANCE_TOLERANCE_MW = 1e-2


def run(solved_path: Path, out_dir: Path, config: dict) -> pd.DataFrame:
    """Run every scenario of the configuration and save tables and networks."""
    solved = pypsa.Network(solved_path)
    out_dir.mkdir(parents=True, exist_ok=True)
    regions = config["zone_regions"]
    rows, loadings, corridors = {}, [], {}
    for key, spec in config["scenarios"].items():
        n, removed = scenarios.build_scenario(
            solved,
            spec["delayed"],
            config["corridor_links"],
            config["load_shedding_cost_eur_per_mwh"],
        )
        scenarios.dispatch(n, config["solver"]["name"], config["solver"]["options"])
        row = metrics.summary(n, regions)
        if row["balance_error_mw"] > BALANCE_TOLERANCE_MW:
            raise RuntimeError(
                f"Scenario {key}: power balance violated by {row['balance_error_mw']} MW"
            )
        rows[key] = row
        corridors[key] = removed
        loading = metrics.branch_loading(n, metrics.zone_buses(n, regions))
        loadings.append(loading.assign(scenario=key))
        n.export_to_netcdf(out_dir / f"dispatch_{key}.nc")
        print(f"Scenario {key}: optimal, objective {n.objective:.6g}", flush=True)

    table = pd.DataFrame(rows).rename_axis("metric")
    table.to_csv(out_dir / "summary.csv", float_format="%.6g")
    pd.concat(loadings).to_csv(out_dir / "branch_loading.csv", float_format="%.6g")
    (out_dir / "corridors.json").write_text(
        json.dumps(corridors, indent=2), encoding="utf-8"
    )
    fleet(scenarios.fixed_fleet(solved), regions).to_csv(
        out_dir / "fleet.csv", float_format="%.6g"
    )
    return table


def fleet(n: pypsa.Network, regions: list[str]) -> pd.DataFrame:
    """Installed generator capacity in GW by carrier for the zone and Germany."""
    zone = metrics.zone_buses(n, regions)
    german = n.generators[n.generators.bus.map(n.buses.country) == "DE"]
    return (
        pd.DataFrame(
            {
                "zone_gw": german[german.bus.isin(zone)].groupby("carrier").p_nom.sum(),
                "germany_gw": german.groupby("carrier").p_nom.sum(),
            }
        ).fillna(0.0)
        / 1e3
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("solved_network", type=Path)
    parser.add_argument("output_dir", type=Path)
    parser.add_argument("--config", type=Path, default=Path("config/study.yaml"))
    args = parser.parse_args()
    config = yaml.safe_load(args.config.read_text(encoding="utf-8"))
    print(run(args.solved_network, args.output_dir, config).to_string())


if __name__ == "__main__":
    main()
