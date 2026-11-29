#!/usr/bin/env bash
# Build, optimise and evaluate the study.
# Usage: ./run_study.sh debug|annual
set -eu
case "${1:-}" in
  debug) config=debug; run=grid-delay-debug ;;
  annual) config=annual; run=grid-delay-2013 ;;
  *) echo "usage: $0 debug|annual"; exit 64 ;;
esac

here="$(cd "$(dirname "$0")" && pwd)"
if [ -f "$here/local.env" ]; then . "$here/local.env"; fi
here="$(cygpath -m "$here" 2>/dev/null || echo "$here")"
export PYPSA_EUR_DIR="${PYPSA_EUR_DIR:-$HOME/pypsa-eur}"
model="$(cygpath -m "$PYPSA_EUR_DIR" 2>/dev/null || echo "$PYPSA_EUR_DIR")"
options=(--configfile "$here/config/base.yaml" "$here/config/$config.yaml" --scheduler greedy)
export CORES="${CORES:-1}"

"$here/run_python.sh" scripts/prepare_projects.py "$model"
# Snakemake does not watch the project lists: force their step while the network is not
# built yet. After a change of the lists run with FORCE_PROJECTS=1.
force=()
if [ ! -f "$model/resources/$run/networks/clustered.nc" ] || [ "${FORCE_PROJECTS:-0}" = 1 ]; then
  force=(--forcerun build_transmission_projects)
fi
"$here/run_snakemake.sh" "resources/$run/networks/clustered.nc" "${options[@]}" "${force[@]}"
"$here/run_python.sh" scripts/fix_coordinates.py \
  "$model/resources/$run/networks/clustered.nc" \
  "$model/resources/$run/onshore_regions.geojson"
"$here/run_snakemake.sh" "resources/$run/networks/composed_2030.nc" "${options[@]}"
"$here/run_python.sh" scripts/set_capacity_floor.py \
  "$model/resources/$run/networks/composed_2030.nc"
"$here/run_snakemake.sh" "results/$run/networks/solved_2030.nc" "${options[@]}"
"$here/run_python.sh" -m grid_delay.run \
  "$model/results/$run/networks/solved_2030.nc" "$here/results/$run"
"$here/run_python.sh" scripts/check_cost_ties.py \
  "$model/results/$run/networks/solved_2030.nc" "$here/results/$run/equal_costs.csv"
"$here/run_python.sh" -m grid_delay.slides \
  "$here/results/$run" "$here/results/$run/slides_de.pptx"
