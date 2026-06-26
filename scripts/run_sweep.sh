#!/bin/bash
# run_sweep.sh - Run all pi-model subarray simulations in batch mode
# Usage: bash run_sweep.sh [config_name]
#   No args: run all configs
#   With arg: run only that config (e.g., "64x64")

SWEEP_DIR=~/test01/sweep
RESULTS_CSV=$SWEEP_DIR/sweep_results.csv

# Source Cadence environment
source ~/localVLSIsource 2>/dev/null

echo "============================================"
echo "  Pi-Model SRAM Subarray Energy Sweep"
echo "============================================"

# Write CSV header
echo "rows,cols,bits,n_sub,E_idle,E_write_raw,E_read_raw,E_write_net,E_read_net,E_write_total,E_read_total,E_global,func_ok" > "$RESULTS_CSV"

# Determine which configs to run
if [ -n "$1" ]; then
    CONFIG_DIRS="$SWEEP_DIR/$1"
    if [ ! -d "$CONFIG_DIRS" ]; then
        echo "ERROR: Config directory $CONFIG_DIRS not found"
        exit 1
    fi
else
    CONFIG_DIRS=$(ls -d $SWEEP_DIR/*x* 2>/dev/null | sort -t'x' -k1 -n)
fi

total=$(echo "$CONFIG_DIRS" | wc -w)
count=0

for config_dir in $CONFIG_DIRS; do
    config=$(basename "$config_dir")
    count=$((count + 1))

    echo ""
    echo "[$count/$total] Running: $config"
    echo "--------------------------------------------"

    cd "$config_dir" || continue

    # Create results directory for Spectre output
    mkdir -p results

    # Remove stale log
    rm -f sim.log

    # Run ocean in batch mode with timeout (5 minutes max per sim)
    timeout 300 ocean -nograph -log sim.log -replay sim.ocn 2>&1 | tail -3

    # Parse results from log file
    if [ ! -f sim.log ]; then
        echo "  ERROR: sim.log not found"
        continue
    fi

    # Extract values using the ### markers
    E_idle=$(grep "###ENERGY_IDLE=" sim.log | sed 's/.*###ENERGY_IDLE=//' | tr -d ' \t\r')
    E_wr_raw=$(grep "###ENERGY_WRITE_RAW=" sim.log | sed 's/.*###ENERGY_WRITE_RAW=//' | tr -d ' \t\r')
    E_rd_raw=$(grep "###ENERGY_READ_RAW=" sim.log | sed 's/.*###ENERGY_READ_RAW=//' | tr -d ' \t\r')
    E_wr_net=$(grep "###ENERGY_WRITE_NET=" sim.log | sed 's/.*###ENERGY_WRITE_NET=//' | tr -d ' \t\r')
    E_rd_net=$(grep "###ENERGY_READ_NET=" sim.log | sed 's/.*###ENERGY_READ_NET=//' | tr -d ' \t\r')
    E_wr_tot=$(grep "###ENERGY_WRITE_TOTAL=" sim.log | sed 's/.*###ENERGY_WRITE_TOTAL=//' | tr -d ' \t\r')
    E_rd_tot=$(grep "###ENERGY_READ_TOTAL=" sim.log | sed 's/.*###ENERGY_READ_TOTAL=//' | tr -d ' \t\r')
    E_global=$(grep "###ENERGY_GLOBAL=" sim.log | sed 's/.*###ENERGY_GLOBAL=//' | tr -d ' \t\r')
    func_ok=$(grep "###FUNC_OK=" sim.log | sed 's/.*###FUNC_OK=//' | tr -d ' \t\r')
    cfg_line=$(grep "###CONFIG=" sim.log | sed 's/.*###CONFIG=//' | tr -d ' \t\r')

    if [ -n "$E_idle" ] && [ -n "$cfg_line" ]; then
        echo "${cfg_line},${E_idle},${E_wr_raw},${E_rd_raw},${E_wr_net},${E_rd_net},${E_wr_tot},${E_rd_tot},${E_global},${func_ok}" >> "$RESULTS_CSV"
        echo "  Write energy (net): ${E_wr_net} J"
        echo "  Read energy  (net): ${E_rd_net} J"
        echo "  Functional:         $([ "$func_ok" = "1" ] && echo "PASS" || echo "FAIL")"
    else
        echo "  ERROR: Could not parse results from sim.log"
        echo "  Check: $config_dir/sim.log"
    fi

    cd - > /dev/null
done

echo ""
echo "============================================"
echo "  Sweep Complete!"
echo "  Results: $RESULTS_CSV"
echo "============================================"
cat "$RESULTS_CSV"
