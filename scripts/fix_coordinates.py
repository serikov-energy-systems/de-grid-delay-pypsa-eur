"""Move clustered buses that lie outside their own region and update line lengths.

In PyPSA-Eur v2026.11.1 the administrative clustering gave the Hamburg bus the
coordinates of the Lower Saxony bus, which made the line between them 0 km long
and therefore free of impedance. The Danish bus is also placed outside its region. This step runs on ``clustered.nc``: every bus
outside its onshore region is moved to a point inside the region, and the lengths
of its lines are set to the great-circle distance between the buses, which is how
the clustered lengths are defined.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import geopandas as gpd
import pypsa
from pypsa.geo import haversine_pts
from shapely.geometry import Point


def misplaced_buses(n: pypsa.Network, regions: gpd.GeoDataFrame) -> dict[str, Point]:
    """Buses outside their region, with a replacement point inside the region."""
    shapes = regions.set_index("name").geometry
    moved = {}
    for bus, row in n.buses[n.buses.index.isin(shapes.index)].iterrows():
        shape = shapes[bus]
        if not shape.buffer(0.05).contains(Point(row.x, row.y)):
            moved[bus] = shape.representative_point()
    return moved


def move_buses(n: pypsa.Network, moved: dict[str, Point]) -> list[str]:
    """Move the buses and recompute the lengths of the connected lines (in place)."""
    for bus, point in moved.items():
        n.buses.loc[bus, ["x", "y"]] = [point.x, point.y]
    lines = n.lines.index[n.lines.bus0.isin(moved) | n.lines.bus1.isin(moved)]
    if len(lines):
        start = n.buses.loc[n.lines.bus0[lines], ["x", "y"]].to_numpy(float)
        end = n.buses.loc[n.lines.bus1[lines], ["x", "y"]].to_numpy(float)
        n.lines.loc[lines, "length"] = haversine_pts(start, end)
    return list(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("network", type=Path, help="clustered.nc, changed in place")
    parser.add_argument("regions", type=Path, help="onshore_regions.geojson")
    args = parser.parse_args()
    n = pypsa.Network(args.network)
    moved = misplaced_buses(n, gpd.read_file(args.regions))
    if not moved:
        print("All buses lie in their regions; nothing changed.")
        return
    before = n.buses.loc[list(moved), ["x", "y"]].copy()
    lines = move_buses(n, moved)
    n.export_to_netcdf(args.network)
    print(f"Moved buses: {sorted(moved)}")
    print(before.join(n.buses.loc[list(moved), ["x", "y"]], rsuffix="_new").to_string())
    print(n.lines.loc[lines, ["bus0", "bus1", "length"]].to_string())


if __name__ == "__main__":
    main()
