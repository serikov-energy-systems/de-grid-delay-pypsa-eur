"""Raise the existing capacity of a technology in a country to a stated floor.

The power plant list that PyPSA-Eur v2026.11.1 builds for this study holds 63 GW of
German solar dated up to 2025, while 117 GW were installed at the end of that year (see
the study settings for the source). This step runs on the prepared network
(``composed_2030.nc``): the generators named in ``capacity_floors`` of the study
settings are scaled up in proportion to their present spatial distribution until they
reach the floor. A network that already meets the floor is left unchanged.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import pypsa
import yaml

TOLERANCE_MW = 1.0


def raise_to_floor(n: pypsa.Network, country: str, carrier: str, floor: float) -> float:
    """Scale ``p_nom`` of the carrier in the country up to ``floor`` MW (in place).

    Returns the scaling factor, 1.0 if nothing had to change.
    """
    gens = n.generators.index[
        (n.generators.carrier == carrier)
        & (n.generators.bus.map(n.buses.country) == country)
    ]
    current = float(n.generators.p_nom[gens].sum())
    if current <= 0:
        raise ValueError(f"No installed {carrier} in {country} to scale")
    if current >= floor - TOLERANCE_MW:
        return 1.0
    factor = floor / current
    scaled = n.generators.p_nom[gens] * factor
    above = list(gens[scaled > n.generators.p_nom_max[gens]])
    if above:
        raise ValueError(f"Floor exceeds the potential of: {above}")
    n.generators.loc[gens, "p_nom"] = scaled
    extendable = n.generators.p_nom_extendable[gens]
    n.generators.loc[gens[extendable], "p_nom_min"] *= factor
    return factor


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("network", type=Path, help="prepared network, changed in place")
    parser.add_argument("--config", type=Path, default=Path("config/study.yaml"))
    args = parser.parse_args()
    config = yaml.safe_load(args.config.read_text(encoding="utf-8"))
    n = pypsa.Network(args.network)
    changed = False
    for floor in config["capacity_floors"]:
        factor = raise_to_floor(
            n, floor["country"], floor["carrier"], floor["p_nom_mw"]
        )
        print(f"{floor['country']} {floor['carrier']}: factor {factor:.4f}")
        changed = changed or factor != 1.0
    if changed:
        n.export_to_netcdf(args.network)


if __name__ == "__main__":
    main()
