"""Write copies of the PyPSA-Eur transmission project lists limited to a horizon year.

PyPSA-Eur adds every listed project to the network regardless of its build year.
This script keeps the projects with ``build_year <= horizon`` and writes them into
new folders under ``data/transmission_projects/`` of the model, which is the
documented place for user project lists. Upstream files are not changed.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import pandas as pd

SOURCES = ("tyndp2020", "nep", "manual")
PROJECT_FILES = ("new_lines.csv", "new_links.csv")
# Commissioning years newer than the upstream lists:
# netzausbau.de project pages, read 28 November 2026.
BUILD_YEAR_UPDATES = {
    ("new_links.csv", "DC20"): 2032,  # SuedOstLink+, BBPlG project 5a
}
EXCLUDED = {
    (
        "new_links.csv",
        "TYNDP2020_22",
    ): "same corridor as NEP DC5 (TYNDP project 130), not deduplicated "
    "upstream because the coordinates differ",
    (
        "new_links.csv",
        "TYNDP2020_38",
    ): "Hansa PowerBridge, permit rejected by the Swedish government in "
    "June 2024, project ended",
}


def filter_by_year(projects: pd.DataFrame, horizon: int) -> pd.DataFrame:
    """Return the projects planned to be in operation by the end of ``horizon``."""
    if projects["build_year"].isna().any():
        missing = list(projects.index[projects["build_year"].isna()])
        raise ValueError(f"Projects without a build year: {missing}")
    return projects.loc[projects["build_year"] <= horizon]


def prepare(model_dir: Path, horizon: int, prefix: str) -> pd.DataFrame:
    """Write the filtered folders and return a summary of kept and dropped rows."""
    root = model_dir / "data" / "transmission_projects"
    summary = []
    for source in SOURCES:
        for name in PROJECT_FILES:
            path = root / source / name
            if not path.exists():
                continue
            projects = pd.read_csv(path, index_col=0)
            for (file, key), year in BUILD_YEAR_UPDATES.items():
                if file == name and key in projects.index:
                    projects.loc[key, "build_year"] = year
            kept = filter_by_year(projects, horizon).drop(
                index=[key for file, key in EXCLUDED if file == name], errors="ignore"
            )
            summary.append(
                {
                    "source": source,
                    "file": name,
                    "kept": len(kept),
                    "dropped": len(projects) - len(kept),
                }
            )
            target = root / f"{prefix}_{source}" / name
            if kept.empty:
                target.unlink(missing_ok=True)
                continue
            target.parent.mkdir(exist_ok=True)
            kept.to_csv(target)
    return pd.DataFrame(summary)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model_dir", type=Path, help="PyPSA-Eur checkout")
    parser.add_argument("--horizon", type=int, default=2030)
    parser.add_argument("--prefix", default="study2030")
    args = parser.parse_args()
    print(prepare(args.model_dir, args.horizon, args.prefix).to_string(index=False))


if __name__ == "__main__":
    main()
