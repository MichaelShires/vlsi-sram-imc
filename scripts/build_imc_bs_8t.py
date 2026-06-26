#!/usr/bin/env python3
"""
build_imc_bs_8t.py — 8T Bit-serial MAC testbench for in-memory compute.

Same computation as build_imc_bs.py (6T version):
  Y = Σ w[i] × X[i], 8-element dot product, 8-bit inputs, 8 cycles.

Key difference: uses sram8t cells with isolated read port (RWL+RBL).
  - Write path (WL+BL/BLB): identical to 6T, used for weight loading (via IC)
  - Read path (RWL+RBL): stacked NMOS buffer, single-ended RBL sensing
  - WL tied to gnd during MAC → no read disturb on stored weights
  - RWL masked with input bits, same AND-gate pattern as 6T
  - RBL discharges when Q=1 AND RWL=1 (active-low, same convention as 6T BL)

Other fixes from sweep v2:
  - No intermediate column access transistor model (lumped cap only)
"""

import os
import math

# ============================================================
# Constants (from the optimized 64×128 subarray)
# ============================================================

VDD = 1.1
ROWS = 64
COLS = 128
MAC_ROWS = 8

# 6T cell dimensions (for write path BL RC, unchanged)
CELL_WIDTH = 0.37e-6
CELL_HEIGHT_6T = 0.65e-6

# 8T cell dimensions (taller due to read buffer transistors)
CELL_HEIGHT_8T = 0.88e-6   # ~35% taller than 6T

# WL RC (same metal layer, same cell width)
R_WL_PER_CELL = 0.38 * (CELL_WIDTH / 65e-9)
C_WL_PER_CELL = 0.13e-15

# Write BL RC (6T dimensions, same physical BL)
R_BL_PER_CELL = 0.25 * (CELL_HEIGHT_6T / 70e-9)
C_BL_PER_CELL = 0.18e-15

# Read BL (RBL) RC — uses 8T cell height, slightly higher cap
R_RBL_PER_CELL = 0.25 * (CELL_HEIGHT_8T / 70e-9)
C_RBL_PER_CELL = 0.20e-15  # higher: M7+M8 diffusion cap

C_DBL_PER_ROW = 85e-15 / 64
C_CELL_Q = 1.0e-15

# Pi-model: WL RC for full 128-column row (same as 6T)
N_WL_INTER = COLS - 2
R_WL = R_WL_PER_CELL * N_WL_INTER
C_WL_HALF = C_WL_PER_CELL * N_WL_INTER / 2.0

# BL RC for non-MAC rows (write path, 56 rows)
NON_MAC_ROWS = ROWS - MAC_ROWS
R_BL_56 = R_BL_PER_CELL * max(NON_MAC_ROWS - 2, 0)
C_BL_HALF_56 = C_BL_PER_CELL * max(NON_MAC_ROWS - 2, 0) / 2.0
C_BL_PER_COL = C_BL_PER_CELL * ROWS

# RBL RC for non-MAC rows (read path, 56 rows)
R_RBL_56 = R_RBL_PER_CELL * max(NON_MAC_ROWS - 2, 0)
C_RBL_HALF_56 = C_RBL_PER_CELL * max(NON_MAC_ROWS - 2, 0) / 2.0
C_RBL_PER_COL = C_RBL_PER_CELL * ROWS

# Intermediate columns — lumped cap only (v2 fix: no access transistors)
N_MID_COLS = COLS - 2
C_BL_MID_TOTAL = C_BL_PER_COL * N_MID_COLS
C_RBL_MID_TOTAL = C_RBL_PER_COL * N_MID_COLS

# Dummy bitline — sized for RBL cap (read path timing)
C_DBL = C_DBL_PER_ROW * ROWS

CLK_PERIOD = 4e-9
N_CYCLES = 8
SIM_TIME = (N_CYCLES + 2) * CLK_PERIOD

NMOS_INC = '/net/hawksbill.ece.Virginia.EDU/hawkdata1/scratch/plato/app/lib/freepdk45/trunk/ncsu_basekit/models/hspice/tran_models/models_nom/NMOS_VTL.inc'
PMOS_INC = '/net/hawksbill.ece.Virginia.EDU/hawkdata1/scratch/plato/app/lib/freepdk45/trunk/ncsu_basekit/models/hspice/tran_models/models_nom/PMOS_VTL.inc'

# ============================================================
# Test Vector (identical to 6T for comparison)
# ============================================================

WEIGHTS = [1, 0, 1, 1, 0, 1, 0, 1]
INPUTS = [3, 5, 7, 2, 4, 6, 1, 8]
EXPECTED = sum(w * x for w, x in zip(WEIGHTS, INPUTS))


def get_x_bit(inputs, bit_pos):
    return [(inputs[i] >> bit_pos) & 1 for i in range(MAC_ROWS)]


EXPECTED_COUNTS = []
for k in range(N_CYCLES):
    x_bits = get_x_bit(INPUTS, k)
    masked = [w & x for w, x in zip(WEIGHTS, x_bits)]
    EXPECTED_COUNTS.append(sum(masked))


def generate_netlist(filepath):
    """Generate the 8T bit-serial MAC testbench netlist."""

    with open(filepath, 'w') as f:
        f.write("// 8T Bit-Serial MAC Testbench\n")
        f.write(f"// {MAC_ROWS}-element dot product, 8-bit inputs, "
                f"{N_CYCLES} cycles\n")
        f.write(f"// Weights: {WEIGHTS}\n")
        f.write(f"// Inputs:  {INPUTS}\n")
        f.write(f"// Expected result: {EXPECTED}\n")
        f.write(f"// Expected popcounts per cycle: {EXPECTED_COUNTS}\n")
        f.write("// Cell: sram8t (isolated RWL+RBL read path)\n\n")

        f.write(f'include "{NMOS_INC}"\n')
        f.write(f'include "{PMOS_INC}"\n')
        f.write('include "sram_lib.inc"\n\n')

        f.write("V0 (VDD 0) vsource dc=1.1\n")
        f.write("V1 (VSS 0) vsource dc=0\n\n")

        # === Self-Timing Control ===
        # sram_ctrl provides PRE_B and WL_EN (used as RWL_EN for MAC).
        # WL_EN drives the RWL AND gates during MAC.
        # SA_EN is unused (we sample analog RBL voltage directly).
        f.write("// --- Self-Timing Control ---\n")
        f.write("Xctrl (VDD VSS CLK DBL PRE_B WL_EN SA_EN) sram_ctrl\n")
        f.write("Xdummy (VDD VSS WL_EN DBL) dummy_cell\n")
        f.write(f"C_DBL (DBL 0) capacitor c={C_DBL:.6e}\n\n")

        # === 8 Weight Cells (sram8t) ===
        # WL tied to gnd (write path off during MAC)
        # RWL individually masked with input bits
        # BL/BLB connected but inactive (WL=0 → access transistors off)
        # RBL shared across all 8 cells
        f.write("// --- 8 Weight Cells (sram8t, isolated read port) ---\n")
        f.write("// WL=gnd: write access off during MAC\n")
        f.write("// RWL_mac[i]: masked read wordline\n")
        f.write("// RBL_n: shared read bitline (single-ended)\n")
        for i in range(MAC_ROWS):
            f.write(f"Xcell{i} (VDD VSS VSS BL_n BLB_n RWL_mac{i} RBL_n "
                    f"Q{i} QB{i}) sram8t\n")
        f.write("\n")

        # === RWL Masking: RWL_mac[i] = WL_EN AND X_bit[i] ===
        f.write("// --- RWL Masking (read wordline) ---\n")
        f.write("// RWL_mac[i] = WL_EN AND X_bit_i\n")
        for i in range(MAC_ROWS):
            f.write(f"Xand_rwl{i} (VDD VSS WL_EN X_bit{i} "
                    f"RWL_mac{i}) and2\n")
        f.write("\n")

        # === RWL Pi-RC (each read WL has full-row RC) ===
        f.write("// --- RWL Pi-RC (8 read wordlines × 128-col RC) ---\n")
        for i in range(MAC_ROWS):
            f.write(f"C_rwl{i}_L (RWL_mac{i} 0) capacitor "
                    f"c={C_WL_HALF:.6e}\n")
            f.write(f"R_rwl{i} (RWL_mac{i} RWL_mac{i}_far) resistor "
                    f"r={R_WL:.6e}\n")
            f.write(f"C_rwl{i}_R (RWL_mac{i}_far 0) capacitor "
                    f"c={C_WL_HALF:.6e}\n")
        f.write("\n")

        # === RBL Loading (non-MAC rows, 56 rows) ===
        f.write(f"// --- RBL Loading ({NON_MAC_ROWS} non-MAC rows) ---\n")
        if R_RBL_56 > 0:
            f.write(f"C_rbl_nT (RBL_n 0) capacitor c={C_RBL_HALF_56:.6e}\n")
            f.write(f"R_rbl_n (RBL_n RBL_n_bot) resistor "
                    f"r={R_RBL_56:.6e}\n")
            f.write(f"C_rbl_nB (RBL_n_bot 0) capacitor "
                    f"c={C_RBL_HALF_56:.6e}\n")
        f.write("\n")

        # === BL Loading (write path, always precharged, WL=gnd) ===
        f.write(f"// --- BL Loading (write path, inactive during MAC) ---\n")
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

        # === Intermediate Column Loading (lumped cap only, v2 fix) ===
        f.write(f"// --- Intermediate Columns ({N_MID_COLS} cols, "
                f"lumped cap only) ---\n")
        # RBL intermediate columns
        f.write(f"C_rbl_mid (RBL_mid 0) capacitor "
                f"c={C_RBL_MID_TOTAL:.6e}\n")
        f.write(f"Xpre_rbl_mid (VDD PRE_B RBL_mid) precharge_se "
                f"m={N_MID_COLS}\n")
        # BL intermediate columns (write path, always precharged)
        f.write(f"C_bl_mid (BL_mid 0) capacitor c={C_BL_MID_TOTAL:.6e}\n")
        f.write(f"C_blb_mid (BLB_mid 0) capacitor "
                f"c={C_BL_MID_TOTAL:.6e}\n")
        f.write(f"Xpre_bl_mid (VDD PRE_B BL_mid BLB_mid) precharge "
                f"m={N_MID_COLS}\n")
        f.write("\n")

        # === Precharge on measured column ===
        f.write("// --- Precharge ---\n")
        f.write("// RBL: single-ended precharge (active during MAC)\n")
        f.write("Xpre_rbl (VDD PRE_B RBL_n) precharge_se\n")
        f.write("// BL/BLB: differential precharge (write path, always on)\n")
        f.write("Xpre_bl (VDD PRE_B BL_n BLB_n) precharge\n\n")

        # === Initial Conditions (weights via IC, same as 6T) ===
        f.write("// --- Initial Conditions (weights) ---\n")
        ic_parts = []
        for i in range(MAC_ROWS):
            if WEIGHTS[i]:
                ic_parts.append(f"Q{i}=1.1 QB{i}=0")
            else:
                ic_parts.append(f"Q{i}=0 QB{i}=1.1")
        f.write(f"ic {' '.join(ic_parts)}\n\n")

        # === Clock ===
        f.write("// --- Clock (4ns period) ---\n")
        f.write("V_CLK (CLK 0) vsource type=pulse val0=0 val1=1.1 "
                "period=4n delay=2n rise=0.01n fall=0.01n width=1.9n\n\n")

        # === Input Bit Stimuli (identical to 6T) ===
        f.write("// --- Input Bit Stimuli (X[i][bit_k] per cycle) ---\n")
        for i in range(MAC_ROWS):
            wave_points = ["0 0"]
            for k in range(N_CYCLES):
                x_bit = (INPUTS[i] >> k) & 1
                v = 1.1 if x_bit else 0
                t_start = 8 + 4 * k
                t_trans = t_start + 1.4
                wave_points.append(f"{t_trans}n {v}")
                if k < N_CYCLES - 1:
                    t_hold = t_start + 4 - 0.1
                    wave_points.append(f"{t_hold}n {v}")
            wave_str = " ".join(wave_points)
            f.write(f"V_xb{i} (X_bit{i} 0) vsource type=pwl "
                    f"wave=[{wave_str}]\n")
        f.write("\n")


def generate_ocean(filepath):
    """Generate Ocean script for 8T bit-serial MAC energy measurement."""

    sim_stop = 8 + 4 * N_CYCLES + 4

    with open(filepath, 'w') as f:
        f.write(";; 8T Bit-Serial MAC Energy Measurement\n")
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
        f.write('save( \'v "CLK" "PRE_B" "WL_EN" "SA_EN" '
                '"RBL_n" "BL_n" "BLB_n" "DBL" )\n')
        for i in range(MAC_ROWS):
            f.write(f'save( \'v "RWL_mac{i}" "X_bit{i}" '
                    f'"Q{i}" "QB{i}" )\n')
        f.write("run()\n\n")

        f.write("selectResults('tran)\n\n")

        # Verify weights are stored correctly
        f.write(";; === Weight Verification ===\n")
        for i in range(MAC_ROWS):
            f.write(f'Q{i}_val = value(v("Q{i}") 5.0n)\n')
        f.write("\n")

        # Energy measurement per MAC cycle
        f.write(";; === Per-Cycle Energy ===\n")
        f.write('i_vdd = abs(i("V0:p"))\n')
        f.write("p_vdd = 1.1 * i_vdd\n\n")

        f.write("E_idle = integ(clip(p_vdd 4n 8n))\n\n")

        for k in range(N_CYCLES):
            t_start = 8 + 4 * k
            t_end = t_start + 4
            f.write(f"E_mac{k} = integ(clip(p_vdd {t_start}n {t_end}n))\n")
        f.write("\n")

        e_sum = " + ".join(f"E_mac{k}" for k in range(N_CYCLES))
        f.write(f"E_mac_total = {e_sum}\n")
        f.write("E_mac_net = E_mac_total - 8 * E_idle\n\n")

        # RBL voltage at sense time
        f.write(";; === RBL Voltage at Sense Time "
                "(popcount indicator) ===\n")
        for k in range(N_CYCLES):
            t_sense = 8 + 4 * k + 2.5
            f.write(f'RBL_mac{k} = value(v("RBL_n") {t_sense}n)\n')
        f.write("\n")

        # Print results
        f.write(";; === Results ===\n")

        # Weight verification
        for i in range(MAC_ROWS):
            exp = VDD if WEIGHTS[i] else 0
            f.write(f'printf("###Q{i}=%g (expect {exp})\\n" Q{i}_val)\n')

        f.write('printf("###E_IDLE=%g\\n" E_idle)\n')
        f.write('printf("###E_MAC_TOTAL=%g\\n" E_mac_total)\n')
        f.write('printf("###E_MAC_NET=%g\\n" E_mac_net)\n')

        for k in range(N_CYCLES):
            f.write(f'printf("###E_MAC{k}=%g\\n" E_mac{k})\n')

        for k in range(N_CYCLES):
            f.write(f'printf("###RBL_MAC{k}=%g '
                    f'(PC={EXPECTED_COUNTS[k]})\\n" RBL_mac{k})\n')

        # Delta-V per cell (analytical estimate for RBL)
        dv = VDD * C_CELL_Q / (C_CELL_Q + C_RBL_PER_COL)
        f.write(f'\nprintf("###DV_PER_CELL_RBL={dv:.6e}\\n")\n')

        f.write("\nexit()\n")


def main():
    out_dir = os.path.expanduser("~/test01/imc_bs_8t")
    os.makedirs(out_dir, exist_ok=True)

    dv_rbl = VDD * C_CELL_Q / (C_CELL_Q + C_RBL_PER_COL)
    dv_bl = VDD * C_CELL_Q / (C_CELL_Q + C_BL_PER_COL)

    print("=" * 60)
    print("8T Bit-Serial MAC Testbench Generator")
    print(f"Cell: sram8t (isolated RWL+RBL read path)")
    print(f"Weights: {WEIGHTS} ({sum(WEIGHTS)} ones)")
    print(f"Inputs:  {INPUTS}")
    print(f"Expected Y = {EXPECTED}")
    print(f"Expected popcounts: {EXPECTED_COUNTS}")
    print(f"ΔV per cell (RBL): {dv_rbl * 1e3:.1f} mV "
          f"(vs 6T BL: {dv_bl * 1e3:.1f} mV)")
    print(f"RBL cap/col: {C_RBL_PER_COL*1e15:.2f} fF "
          f"(vs 6T BL: {C_BL_PER_COL*1e15:.2f} fF)")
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
