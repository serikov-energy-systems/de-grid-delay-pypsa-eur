#!/usr/bin/env bash
# Run a PyPSA-Eur target and resume automatically after a failure (for example out of memory).
# Usage: ./run_snakemake.sh <target> [snakemake options]
# Snakemake keeps finished steps, so every attempt continues where the last one stopped.
set -u

# machine specific paths (PIXI, PYPSA_EUR_DIR, STUDY_PYTHON) can go into local.env
here="$(cd "$(dirname "$0")" && pwd)"
if [ -f "$here/local.env" ]; then . "$here/local.env"; fi

PYPSA_EUR_DIR="${PYPSA_EUR_DIR:-$HOME/pypsa-eur}"
PIXI="${PIXI:-pixi}"
export PYTHONUTF8=1

MAX_ATTEMPTS="${MAX_ATTEMPTS:-8}"
MIN_FREE_RAM_MB="${MIN_FREE_RAM_MB:-2500}"
MIN_FREE_DISK_GB="${MIN_FREE_DISK_GB:-3}"
CORES="${CORES:-4}"
MAX_SAME_ERROR="${MAX_SAME_ERROR:-3}"

free_ram_mb() {
  powershell -NoProfile -Command "[int]((Get-CimInstance Win32_OperatingSystem).FreePhysicalMemory/1024)" | tr -d '\r'
}
free_disk_gb() { df -BG --output=avail "$PYPSA_EUR_DIR" | tail -1 | tr -dc '0-9'; }

target="$1"; shift
cd "$PYPSA_EUR_DIR" || exit 1

attempt_log="$(mktemp)"; trap 'rm -f "$attempt_log"' EXIT
last_rule="none"; repeats=0

for attempt in $(seq 1 "$MAX_ATTEMPTS"); do
  disk=$(free_disk_gb)
  if [ "$disk" -lt "$MIN_FREE_DISK_GB" ]; then
    echo "STOP: only ${disk} GB of disk free"; exit 2
  fi
  waited=0
  while [ "$(free_ram_mb)" -lt "$MIN_FREE_RAM_MB" ] && [ "$waited" -lt 1800 ]; do
    sleep 60; waited=$((waited + 60))
  done
  echo "=== attempt $attempt of $MAX_ATTEMPTS, cores $CORES, free RAM $(free_ram_mb) MB, free disk ${disk} GB, $(date '+%F %T')"
  "$PIXI" run --frozen snakemake "$target" --cores "$CORES" --rerun-incomplete "$@" 2>&1 | tee "$attempt_log"
  rc=${PIPESTATUS[0]}
  if [ "$rc" -eq 0 ]; then echo "=== done at attempt $attempt"; exit 0; fi
  echo "=== attempt $attempt failed with exit $rc"
  "$PIXI" run --frozen snakemake "$target" --unlock "$@" >/dev/null 2>&1
  # a failure that is not about memory and repeats in the same rule will not fix itself
  if ! grep -qiE "MemoryError|bad_alloc|out of memory|Unable to allocate|cannot allocate|paging file" "$attempt_log"; then
    rule=$(grep -oE "Error in rule [A-Za-z0-9_]+" "$attempt_log" | head -1)
    if [ "$rule" = "$last_rule" ]; then repeats=$((repeats + 1)); else repeats=1; last_rule="$rule"; fi
    if [ "$repeats" -ge "$MAX_SAME_ERROR" ]; then
      echo "STOP: the same error outside memory ${repeats} times (${rule:-no rule named})"; exit 3
    fi
  fi
  # fewer parallel jobs lower the memory peak
  if [ "$CORES" -gt 1 ]; then CORES=$((CORES / 2)); fi
  sleep 30
done
echo "STOP: $MAX_ATTEMPTS attempts failed"; exit 1
