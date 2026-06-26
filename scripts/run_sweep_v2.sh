#!/bin/bash
# run_sweep_v2.sh — Run all subarray sweep v2 simulations
# Usage: bash run_sweep_v2.sh

set -e
source ~/localVLSIsource

SWEEP_DIR=~/test01/sweep_v2
CSV="$SWEEP_DIR/sweep_v2_results.csv"

echo "rows,cols,bits,n_sub,E_idle,E_write_raw,E_read_raw,E_write_net,E_read_net,access_delay_ps,bl_diff_mv,func_ok" > "$CSV"

for dir in "$SWEEP_DIR"/*/; do
    tag=$(basename "$dir")
    echo ""
    echo "========== $tag =========="

    cd "$dir"
    LOG="sim.log"

    echo "  Running Ocean..."
    ocean -nograph -log "$LOG" -replay sim.ocn 2>&1 | tail -5

    # Extract results from log
    E_idle=$(grep '###ENERGY_IDLE=' "$LOG" | tail -1 | sed 's/.*=//')
    E_wr=$(grep '###ENERGY_WRITE_RAW=' "$LOG" | tail -1 | sed 's/.*=//')
    E_rr=$(grep '###ENERGY_READ_RAW=' "$LOG" | tail -1 | sed 's/.*=//')
    E_wn=$(grep '###ENERGY_WRITE_NET=' "$LOG" | tail -1 | sed 's/.*=//')
    E_rn=$(grep '###ENERGY_READ_NET=' "$LOG" | tail -1 | sed 's/.*=//')
    T_acc=$(grep '###ACCESS_DELAY_PS=' "$LOG" | tail -1 | sed 's/.*=//')
    BL_d=$(grep '###BL_DIFF_MV=' "$LOG" | tail -1 | sed 's/.*=//')
    F_ok=$(grep '###FUNC_OK=' "$LOG" | tail -1 | sed 's/.*=//')
    CFG=$(grep '###CONFIG=' "$LOG" | tail -1 | sed 's/.*=//')

    echo "  Config: $CFG"
    echo "  E_read_net: $E_rn  E_write_net: $E_wn  Delay: ${T_acc}ps  BL_diff: ${BL_d}mV  Func: $F_ok"

    echo "$CFG,$E_idle,$E_wr,$E_rr,$E_wn,$E_rn,$T_acc,$BL_d,$F_ok" >> "$CSV"

    cd "$SWEEP_DIR"
done

echo ""
echo "=========================================="
echo "Results saved to: $CSV"
echo "=========================================="
cat "$CSV"
