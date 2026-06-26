#!/usr/bin/env python3
"""
build_imc_bs.py — Bit-serial MAC testbench for in-memory compute.

Simulates an 8-element dot product: Y = Σ w[i] × X[i]
where w[i] are 1-bit weights stored in SRAM cells and X[i] are 8-bit inputs.

The computation proceeds bit-serially over 8 clock cycles.
Each cycle: activate WLs where X[i][bit_k]=1, BL develops analog sum.
The BL voltage after each cycle encodes the popcount (number of active
cells storing '1'), which is the partial product for that input bit.

Energy is measured in Spectre. ADC + digital accumulator overhead
is estimated analytically.
"""

import os
import math

# ============================================================
# Constants (from the optimized 64×128 subarray)
# ============================================================

VDD = 1.1
ROWS = 64
COLS = 128
MAC_ROWS = 8      # Number of weight rows in one MAC operation

CELL_WIDTH = 0.37e-6
CELL_HEIGHT = 0.65e-6
R_WL_PER_CELL = 0.38 * (CELL_WIDTH / 65e-9)
R_BL_PER_CELL = 0.25 * (CELL_HEIGHT / 70e-9)
C_WL_PER_CELL = 0.13e-15
C_BL_PER_CELL = 0.18e-15
C_DBL_PER_ROW = 85e-15 / 64
C_CELL_Q = 1.0e-15

# Pi-model: WL RC for full 128-column row
N_WL_INTER = COLS - 2
R_WL = R_WL_PER_CELL * N_WL_INTER
C_WL_HALF = C_WL_PER_CELL * N_WL_INTER / 2.0

# BL RC for non-MAC rows (64 - 8 = 56 rows)
NON_MAC_ROWS = ROWS - MAC_ROWS
R_BL_56 = R_BL_PER_CELL * max(NON_MAC_ROWS - 2, 0)
C_BL_HALF_56 = C_BL_PER_CELL * max(NON_MAC_ROWS - 2, 0) / 2.0
C_BL_PER_COL = C_BL_PER_CELL * ROWS  # total BL cap per column

# Intermediate columns
N_MID_COLS = COLS - 2
C_MID_TOTAL = C_BL_PER_COL * N_MID_COLS

# Dummy bitline
C_DBL = C_DBL_PER_ROW * ROWS

CLK_PERIOD = 4e-9  # 4ns per cycle
N_CYCLES = 8       # 8 bit-serial cycles
SIM_TIME = (N_CYCLES + 2) * CLK_PERIOD  # +2 for settle + idle

NMOS_INC = '/net/hawksbill.ece.Virginia.EDU/hawkdata1/scratch/plato/app/lib/freepdk45/trunk/ncsu_basekit/models/hspice/tran_models/models_nom/NMOS_VTL.inc'
PMOS_INC = '/net/hawksbill.ece.Virginia.EDU/hawkdata1/scratch/plato/app/lib/freepdk45/trunk/ncsu_basekit/models/hspice/tran_models/models_nom/PMOS_VTL.inc'

# ============================================================
# Test Vector
# ============================================================

# 1-bit weights (stored in cells: Q=VDD means w=1, Q=0 means w=0)
WEIGHTS = [1, 0, 1, 1, 0, 1, 0, 1]  # 5 ones

# 8-bit inputs
INPUTS = [3, 5, 7, 2, 4, 6, 1, 8]

# Expected result: Y = 1*3 + 0*5 + 1*7 + 1*2 + 0*4 + 1*6 + 0*1 + 1*8 = 26
EXPECTED = sum(w * x for w, x in zip(WEIGHTS, INPUTS))

# Pre-compute expected popcounts per cycle
def get_x_bit(inputs, bit_pos):
    """Get bit `bit_pos` of each input, masked with weights."""
    bits = []
    for i in range(MAC_ROWS):
        x_bit = (inputs[i] >> bit_pos) & 1
        bits.append(x_bit)
    return bits

EXPECTED_COUNTS = []
for k in range(N_CYCLES):
    x_bits = get_x_bit(INPUTS, k)
    masked = [w & x for w, x in zip(WEIGHTS, x_bits)]
    EXPECTED_COUNTS.append(sum(masked))


def generate_netlist(filepath):
    """Generate the bit-serial MAC testbench netlist."""

    with open(filepath, 'w') as f:
        f.write("// Bit-Serial MAC Testbench\n")
        f.write(f"// {MAC_ROWS}-element dot product, 8-bit inputs, "
                f"{N_CYCLES} cycles\n")
        f.write(f"// Weights: {WEIGHTS}\n")
        f.write(f"// Inputs:  {INPUTS}\n")
        f.write(f"// Expected result: {EXPECTED}\n")
        f.write(f"// Expected popcounts per cycle: {EXPECTED_COUNTS}\n\n")

        f.write(f'include "{NMOS_INC}"\n')
        f.write(f'include "{PMOS_INC}"\n')
        f.write('include "sram_lib.inc"\n\n')

        f.write("V0 (VDD 0) vsource dc=1.1\n")
        f.write("V1 (VSS 0) vsource dc=0\n\n")

        # === Self-Timing Control ===
        f.write("// --- Self-Timing Control ---\n")
        f.write("Xctrl (VDD VSS CLK DBL PRE_B WL_EN SA_EN) sram_ctrl\n")
        f.write("Xdummy (VDD VSS WL_EN DBL) dummy_cell\n")
        f.write(f"C_DBL (DBL 0) capacitor c={C_DBL:.6e}\n\n")

        # === 8 Weight Cells on BL_n ===
        f.write("// --- 8 Weight Cells (individual masked WLs) ---\n")
        for i in range(MAC_ROWS):
            f.write(f"Xcell{i} (VDD VSS WL_mac{i} BL_n BLB_n "
                    f"Q{i} QB{i}) sram6t\n")
        f.write("\n")

        # === WL Masking: WL_mac[i] = WL_EN AND X_bit[i] ===
        f.write("// --- WL Masking ---\n")
        f.write("// WL_mac[i] = WL_EN AND X_bit_i (input bit for this cycle)\n")
        for i in range(MAC_ROWS):
            f.write(f"Xand_wl{i} (VDD VSS WL_EN X_bit{i} "
                    f"WL_mac{i}) and2\n")
        f.write("\n")

        # === WL Pi-RC (each of 8 WLs has full-row RC) ===
        f.write("// --- WL Pi-RC (8 wordlines × 128-col RC) ---\n")
        for i in range(MAC_ROWS):
            f.write(f"C_wl{i}_L (WL_mac{i} 0) capacitor "
                    f"c={C_WL_HALF:.6e}\n")
            f.write(f"R_wl{i} (WL_mac{i} WL_mac{i}_far) resistor "
                    f"r={R_WL:.6e}\n")
            f.write(f"C_wl{i}_R (WL_mac{i}_far 0) capacitor "
                    f"c={C_WL_HALF:.6e}\n")
        f.write("\n")

        # === BL Loading (non-MAC rows) ===
        f.write(f"// --- BL Loading ({NON_MAC_ROWS} non-MAC rows) ---\n")
        if R_BL_56 > 0:
            f.write(f"C_bl_nT (BL_n 0) capacitor c={C_BL_HALF_56:.6e}\n")
            f.write(f"R_bl_n (BL_n BL_n_bot) resistor r={R_BL_56:.6e}\n")
            f.write(f"C_bl_nB (BL_n_bot 0) capacitor "
                    f"c={C_BL_HALF_56:.6e}\n")
            f.write(f"C_blb_nT (BLB_n 0) capacitor c={C_BL_HALF_56:.6e}\n")
            f.write(f"R_blb_n (BLB_n BLB_n_bot) resistor "
                    f"r={R_BL_56:.6e}\n")
            f.write(f"C_blb_nB (BLB_n_bot 0) capacitor "
                    f"c={C_BL_HALF_56:.6e}\n")
        f.write("\n")

        # === Intermediate Column Loading ===
        f.write(f"// --- Intermediate Columns ({N_MID_COLS} cols) ---\n")
        f.write(f"C_bl_mid (BL_mid 0) capacitor c={C_MID_TOTAL:.6e}\n")
        f.write(f"C_blb_mid (BLB_mid 0) capacitor c={C_MID_TOTAL:.6e}\n")
        f.write(f"Xpre_mid (VDD PRE_B BL_mid BLB_mid) precharge "
                f"m={N_MID_COLS}\n")
        # Intermediate col discharge: 8 WL groups × 126 cols each
        for i in range(MAC_ROWS):
            c_q = C_CELL_Q * N_MID_COLS
            r_rst = 3e-9 / c_q
            f.write(f"M_mid{i} (BL_mid WL_mac{i} midQ{i} VSS) "
                    f"NMOS_VTL w=135n l=50n m={N_MID_COLS}\n")
            f.write(f"C_midQ{i} (midQ{i} 0) capacitor c={c_q:.6e}\n")
            f.write(f"R_midR{i} (midQ{i} 0) resistor r={r_rst:.6e}\n")
        f.write("\n")

        # === Precharge on measured column ===
        f.write("// --- Precharge ---\n")
        f.write("Xpre_n (VDD PRE_B BL_n BLB_n) precharge\n\n")

        # === Initial Conditions ===
        f.write("// --- Initial Conditions (weights) ---\n")
        ic_parts = []
        for i in range(MAC_ROWS):
            if WEIGHTS[i]:
                ic_parts.append(f"Q{i}=1.1 QB{i}=0")
            else:
                ic_parts.append(f"Q{i}=0 QB{i}=1.1")
        for i in range(MAC_ROWS):
            ic_parts.append(f"midQ{i}=0")
        f.write(f"ic {' '.join(ic_parts)}\n\n")

        # === Clock ===
        f.write("// --- Clock (4ns period) ---\n")
        f.write("V_CLK (CLK 0) vsource type=pulse val0=0 val1=1.1 "
                "period=4n delay=2n rise=0.01n fall=0.01n width=1.9n\n\n")

        # === Input Bit Stimuli ===
        # For each of 8 input rows, create a PWL source that presents
        # the correct bit of X[i] for each cycle.
        #
        # Cycle timing: CLK rising edges at 2, 6, 10, 14, 18, 22, 26, 30, 34ns
        # Cycle 0: 0-4ns (settle)
        # Cycle 1: 4-8ns (idle baseline)
        # MAC Cycle 0: 8-12ns (bit 0 of X)
        # MAC Cycle 1: 12-16ns (bit 1)
        # ...
        # MAC Cycle 7: 36-40ns (bit 7)

        f.write("// --- Input Bit Stimuli (X[i][bit_k] per cycle) ---\n")
        for i in range(MAC_ROWS):
            # Build PWL wave for X_bit_i
            # Before MAC (0-8ns): X_bit = 0 (no MAC activity)
            # MAC cycles: present bit k at time (8+4k)ns
            wave_points = ["0 0"]  # start at 0

            for k in range(N_CYCLES):
                x_bit = (INPUTS[i] >> k) & 1
                v = 1.1 if x_bit else 0
                # Transition just before the DFF capture edge
                t_start = 8 + 4 * k  # start of MAC cycle k (ns)
                t_trans = t_start + 1.4  # transition mid-cycle
                t_hold = t_start + 4 - 0.1  # hold until next cycle
                wave_points.append(f"{t_trans}n {v}")
                if k < N_CYCLES - 1:
                    # Reset before next transition
                    next_v = 1.1 if ((INPUTS[i] >> (k+1)) & 1) else 0
                    wave_points.append(f"{t_hold}n {v}")

            wave_str = " ".join(wave_points)
            f.write(f"V_xb{i} (X_bit{i} 0) vsource type=pwl "
                    f"wave=[{wave_str}]\n")
        f.write("\n")


def generate_ocean(filepath):
    """Generate Ocean script for bit-serial MAC energy measurement."""

    sim_stop = 8 + 4 * N_CYCLES + 4  # ns (settle + idle + 8 MAC + 1 extra)

    with open(filepath, 'w') as f:
        f.write(";; Bit-Serial MAC Energy Measurement\n")
        f.write(f";; {MAC_ROWS}-element dot product, {N_CYCLES} cycles\n")
        f.write(f";; Expected result: {EXPECTED}\n")
        f.write(f";; Expected popcounts: {EXPECTED_COUNTS}\n\n")

        f.write("simulator( 'spectre )\n")
        f.write('design( "netlist" )\n')
        f.write('resultsDir( "./results" )\n\n')

        f.write(f"analysis( 'tran ?start 0 ?stop {sim_stop}n "
                f"?step 0.01n )\n\n")

        # Save signals
        f.write('save( \'i "V0:p" )\n')
        f.write('save( \'v "CLK" "PRE_B" "WL_EN" "SA_EN" "BL_n" '
                '"BLB_n" "DBL" )\n')
        for i in range(MAC_ROWS):
            f.write(f'save( \'v "WL_mac{i}" "X_bit{i}" )\n')
        f.write("run()\n\n")

        f.write("selectResults('tran)\n\n")

        # Energy measurement per MAC cycle
        f.write(";; === Per-Cycle Energy ===\n")
        f.write('i_vdd = abs(i("V0:p"))\n')
        f.write("p_vdd = 1.1 * i_vdd\n\n")

        # Idle baseline (cycle at 4-8ns)
        f.write("E_idle = integ(clip(p_vdd 4n 8n))\n\n")

        # Each MAC cycle
        for k in range(N_CYCLES):
            t_start = 8 + 4 * k
            t_end = t_start + 4
            f.write(f"E_mac{k} = integ(clip(p_vdd {t_start}n {t_end}n))\n")
        f.write("\n")

        # Total MAC energy
        f.write(";; Total MAC energy (8 cycles)\n")
        e_sum = " + ".join(f"E_mac{k}" for k in range(N_CYCLES))
        f.write(f"E_mac_total = {e_sum}\n")
        f.write("E_mac_net = E_mac_total - 8 * E_idle\n\n")

        # BLB voltage at sense time — BLB encodes correct popcount
        # (weight=1 cells discharge BLB through M6→QB=0; weight=0 cells
        # leave BLB at VDD since M6 connects BLB to QB=1.1)
        f.write(";; === BLB Voltage at Sense Time (correct popcount) ===\n")
        f.write(";; BLB drops for weight=1 cells (M6→QB=0), stays for weight=0\n")
        for k in range(N_CYCLES):
            t_sense = 8 + 4 * k + 2.5
            f.write(f'BLB_mac{k} = value(v("BLB_n") {t_sense}n)\n')
        f.write("\n")

        # Print results
        f.write(";; === Results ===\n")
        f.write('printf("###E_IDLE=%g\\n" E_idle)\n')
        f.write('printf("###E_MAC_TOTAL=%g\\n" E_mac_total)\n')
        f.write('printf("###E_MAC_NET=%g\\n" E_mac_net)\n')

        for k in range(N_CYCLES):
            f.write(f'printf("###E_MAC{k}=%g\\n" E_mac{k})\n')

        for k in range(N_CYCLES):
            f.write(f'printf("###BLB_MAC{k}=%g\\n" BLB_mac{k})\n')

        # Expected ΔV per cell
        dv = VDD * C_CELL_Q / (C_CELL_Q + C_BL_PER_COL)
        f.write(f'\nprintf("###DV_PER_CELL={dv:.6e}\\n")\n')

        f.write("\nexit()\n")


def main():
    out_dir = os.path.expanduser("~/test01/imc_bs")
    os.makedirs(out_dir, exist_ok=True)

    print("=" * 60)
    print("Bit-Serial MAC Testbench Generator")
    print(f"Weights: {WEIGHTS} ({sum(WEIGHTS)} ones)")
    print(f"Inputs:  {INPUTS}")
    print(f"Expected Y = {EXPECTED}")
    print(f"Expected popcounts: {EXPECTED_COUNTS}")
    print(f"ΔV per cell: {VDD * C_CELL_Q / (C_CELL_Q + C_BL_PER_COL) * 1e3:.1f} mV")
    print(f"Simulation: {N_CYCLES + 2} cycles × 4ns = "
          f"{(N_CYCLES + 2) * 4}ns")
    print("=" * 60)

    generate_netlist(os.path.join(out_dir, "netlist"))
    generate_ocean(os.path.join(out_dir, "sim.ocn"))

    # Aux files
    with open(os.path.join(out_dir, "netlistHeader"), 'w') as hf:
        hf.write("simulator lang=spectre\nglobal 0\n")
    for aux in ["netlistFooter", ".modelFiles", ".stimulusFile",
                ".designVariables", ".thermalNode",
                ".specialFilesInclude", ".definitionFiles"]:
        open(os.path.join(out_dir, aux), 'w').close()
    with open(os.path.join(out_dir, ".controlStatements"), 'w') as cf:
        cf.write("simulatorOptions options reltol=1e-3 vabstol=1e-6 "
                 "iabstol=1e-12 temp=27 tnom=27 gmin=1e-12\n")
    os.makedirs(os.path.join(out_dir, "results"), exist_ok=True)

    # Symlink sram_lib.inc
    lib_src = os.path.abspath(os.path.expanduser("~/test01/sram_lib.inc"))
    lib_dst = os.path.join(out_dir, "sram_lib.inc")
    if os.path.islink(lib_dst):
        os.unlink(lib_dst)
    if not os.path.exists(lib_dst):
        os.symlink(lib_src, lib_dst)

    print(f"\nGenerated: {out_dir}/")
    print(f"Run: source ~/localVLSIsource && cd {out_dir} && "
          "ocean -nograph -log sim.log -replay sim.ocn")


if __name__ == "__main__":
    main()
