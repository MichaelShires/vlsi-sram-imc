#!/usr/bin/env python3
"""
build_imc_bp_8t.py — 8T Bit-parallel MAC using the READ PORT.

Drives RWL with analog voltage ∝ X[i] (via DAC). M7 conducts
proportionally to V_rwl. M8 gate = Q (weight): ON when Q=1, OFF when Q=0.
RBL discharge current ∝ X[i] for weight=1 cells. Single-ended sensing.

Key advantage over 6T: Q is only connected to M8's gate — no current
flows into/out of the storage node during compute. Weights are
protected from read disturb during analog WL activation.

WL (write port) is tied to VSS — only the read port is used.
"""

import os
import math

# ============================================================
# Constants
# ============================================================

VDD = 1.1
ROWS = 64
COLS = 128
MAC_ROWS = 8

CELL_WIDTH = 0.37e-6
CELL_HEIGHT_8T = 0.88e-6
CELL_HEIGHT_6T = 0.65e-6

# RWL RC (same metal as WL)
R_WL_PER_CELL = 0.38 * (CELL_WIDTH / 65e-9)
C_WL_PER_CELL = 0.13e-15

# RBL RC (8T read bitline)
R_RBL_PER_CELL = 0.25 * (CELL_HEIGHT_8T / 70e-9)
C_RBL_PER_CELL = 0.20e-15

# Write BL RC (inactive, always precharged)
R_BL_PER_CELL = 0.25 * (CELL_HEIGHT_6T / 70e-9)
C_BL_PER_CELL = 0.18e-15

C_DBL_PER_ROW = 85e-15 / 64

N_WL_INTER = COLS - 2
R_WL = R_WL_PER_CELL * N_WL_INTER
C_WL_HALF = C_WL_PER_CELL * N_WL_INTER / 2.0

NON_MAC_ROWS = ROWS - MAC_ROWS
R_RBL_56 = R_RBL_PER_CELL * max(NON_MAC_ROWS - 2, 0)
C_RBL_HALF_56 = C_RBL_PER_CELL * max(NON_MAC_ROWS - 2, 0) / 2.0
C_RBL_PER_COL = C_RBL_PER_CELL * ROWS

R_BL_56 = R_BL_PER_CELL * max(NON_MAC_ROWS - 2, 0)
C_BL_HALF_56 = C_BL_PER_CELL * max(NON_MAC_ROWS - 2, 0) / 2.0

N_MID_COLS = COLS - 2
C_RBL_MID = C_RBL_PER_COL * N_MID_COLS
C_BL_MID = C_BL_PER_CELL * ROWS * N_MID_COLS
C_DBL = C_DBL_PER_ROW * ROWS

NMOS_INC = '/net/hawksbill.ece.Virginia.EDU/hawkdata1/scratch/plato/app/lib/freepdk45/trunk/ncsu_basekit/models/hspice/tran_models/models_nom/NMOS_VTL.inc'
PMOS_INC = '/net/hawksbill.ece.Virginia.EDU/hawkdata1/scratch/plato/app/lib/freepdk45/trunk/ncsu_basekit/models/hspice/tran_models/models_nom/PMOS_VTL.inc'

WEIGHTS = [1, 0, 1, 1, 0, 1, 0, 1]
INPUTS = [3, 5, 7, 2, 4, 6, 1, 8]
EXPECTED = sum(w * x for w, x in zip(WEIGHTS, INPUTS))


def generate_netlist(filepath):
    with open(filepath, 'w') as f:
        f.write("// 8T Bit-Parallel MAC — Analog RWL + RBL Sensing\n")
        f.write(f"// {MAC_ROWS}-element dot product, SINGLE CYCLE\n")
        f.write(f"// RWL driven by DAC ∝ X[i], M8 gated by Q (weight)\n")
        f.write(f"// Weights: {WEIGHTS}, Inputs: {INPUTS}\n")
        f.write(f"// Expected: Y = {EXPECTED}\n\n")

        f.write(f'include "{NMOS_INC}"\n')
        f.write(f'include "{PMOS_INC}"\n')
        f.write('include "sram_lib.inc"\n\n')

        f.write("V0 (VDD 0) vsource dc=1.1\n")
        f.write("V1 (VSS 0) vsource dc=0\n\n")

        # Self-timing (WL_EN drives RWL gating)
        f.write("// --- Self-Timing Control ---\n")
        f.write("Xctrl (VDD VSS CLK DBL PRE_B WL_EN SA_EN) sram_ctrl\n")
        f.write("Xdummy (VDD VSS WL_EN DBL) dummy_cell\n")
        f.write(f"C_DBL (DBL 0) capacitor c={C_DBL:.6e}\n\n")

        # 8 weight cells — WL=VSS (write off), RWL driven by DAC
        f.write("// --- 8 Weight Cells (sram8t, analog RWL) ---\n")
        f.write("// WL=VSS (write port off, weights protected)\n")
        f.write("// RWL driven by DAC ∝ X[i], gated by WL_EN\n")
        for i in range(MAC_ROWS):
            f.write(f"Xcell{i} (VDD VSS VSS BL_n BLB_n "
                    f"RWL_bp{i} RBL_n Q{i} QB{i}) sram8t\n")
        f.write("\n")

        # DAC + RWL gating via transmission gate
        f.write("// --- Binary-Weighted RWL Drivers (analog) ---\n")
        f.write("// DAC output gated to RWL by WL_EN via tg_pair\n")
        for i in range(MAC_ROWS):
            x_val = INPUTS[i]
            w_val = WEIGHTS[i]
            # DAC voltage: for 8T, all cells get the DAC voltage on RWL.
            # The weight is in Q — M8 enables/disables the discharge.
            # So ALL cells get their input voltage, not just weight=1 cells.
            v_rwl = (x_val / 255.0) * VDD
            f.write(f"// Row {i}: w={w_val}, X={x_val}, "
                    f"V_RWL = {v_rwl:.4f}V\n")
            f.write(f"V_dac{i} (DAC{i} 0) vsource dc={v_rwl:.6f}\n")
            f.write(f"Xtg_rwl{i} (VDD VSS WL_EN "
                    f"DAC{i} DAC{i} RWL_bp{i} RWL_bp{i}) tg_pair\n")
        f.write("\n")

        # RWL Pi-RC
        f.write("// --- RWL Pi-RC (8 read wordlines × 128-col RC) ---\n")
        for i in range(MAC_ROWS):
            f.write(f"C_rwl{i}_L (RWL_bp{i} 0) capacitor "
                    f"c={C_WL_HALF:.6e}\n")
            f.write(f"R_rwl{i} (RWL_bp{i} RWL_bp{i}_far) resistor "
                    f"r={R_WL:.6e}\n")
            f.write(f"C_rwl{i}_R (RWL_bp{i}_far 0) capacitor "
                    f"c={C_WL_HALF:.6e}\n")
        f.write("\n")

        # RBL loading (non-MAC rows)
        f.write(f"// --- RBL Loading ({NON_MAC_ROWS} non-MAC rows) ---\n")
        if R_RBL_56 > 0:
            f.write(f"C_rbl_nT (RBL_n 0) capacitor "
                    f"c={C_RBL_HALF_56:.6e}\n")
            f.write(f"R_rbl_n (RBL_n RBL_n_bot) resistor "
                    f"r={R_RBL_56:.6e}\n")
            f.write(f"C_rbl_nB (RBL_n_bot 0) capacitor "
                    f"c={C_RBL_HALF_56:.6e}\n")
        f.write("\n")

        # BL loading (write path, inactive)
        f.write("// --- BL Loading (write path, inactive) ---\n")
        if R_BL_56 > 0:
            f.write(f"C_bl_nT (BL_n 0) capacitor c={C_BL_HALF_56:.6e}\n")
            f.write(f"R_bl_n (BL_n BL_n_bot) resistor r={R_BL_56:.6e}\n")
            f.write(f"C_bl_nB (BL_n_bot 0) capacitor "
                    f"c={C_BL_HALF_56:.6e}\n")
            f.write(f"C_blb_nT (BLB_n 0) capacitor "
                    f"c={C_BL_HALF_56:.6e}\n")
            f.write(f"R_blb_n (BLB_n BLB_n_bot) resistor "
                    f"r={R_BL_56:.6e}\n")
            f.write(f"C_blb_nB (BLB_n_bot 0) capacitor "
                    f"c={C_BL_HALF_56:.6e}\n")
        f.write("\n")

        # Intermediate columns (lumped cap only)
        f.write(f"// --- Intermediate Columns (lumped cap) ---\n")
        f.write(f"C_rbl_mid (RBL_mid 0) capacitor c={C_RBL_MID:.6e}\n")
        f.write(f"Xpre_rbl_mid (VDD PRE_B RBL_mid) precharge_se "
                f"m={N_MID_COLS}\n")
        f.write(f"C_bl_mid (BL_mid 0) capacitor c={C_BL_MID:.6e}\n")
        f.write(f"C_blb_mid (BLB_mid 0) capacitor c={C_BL_MID:.6e}\n")
        f.write(f"Xpre_bl_mid (VDD PRE_B BL_mid BLB_mid) precharge "
                f"m={N_MID_COLS}\n\n")

        # Precharge on measured column
        f.write("// --- Precharge ---\n")
        f.write("Xpre_rbl (VDD PRE_B RBL_n) precharge_se\n")
        f.write("Xpre_bl (VDD PRE_B BL_n BLB_n) precharge\n\n")

        # ICs
        ic_parts = []
        for i in range(MAC_ROWS):
            if WEIGHTS[i]:
                ic_parts.append(f"Q{i}=1.1 QB{i}=0")
            else:
                ic_parts.append(f"Q{i}=0 QB{i}=1.1")
        f.write(f"ic {' '.join(ic_parts)}\n\n")

        f.write("V_CLK (CLK 0) vsource type=pulse val0=0 val1=1.1 "
                "period=4n delay=2n rise=0.01n fall=0.01n width=1.9n\n")


def generate_ocean(filepath):
    with open(filepath, 'w') as f:
        f.write(f";; 8T Bit-Parallel MAC (analog RWL + RBL sensing)\n")
        f.write(f";; Single-cycle, expected: {EXPECTED}\n\n")

        f.write("simulator( 'spectre )\n")
        f.write('design( "netlist" )\n')
        f.write('resultsDir( "./results" )\n\n')

        f.write("analysis( 'tran ?start 0 ?stop 16n ?step 0.01n )\n\n")

        f.write('save( \'i "V0:p" )\n')
        f.write('save( \'v "CLK" "PRE_B" "WL_EN" "RBL_n" "BL_n" )\n')
        for i in range(MAC_ROWS):
            f.write(f'save( \'v "RWL_bp{i}" )\n')
        f.write("run()\n\n")
        f.write("selectResults('tran)\n\n")

        f.write('i_vdd = abs(i("V0:p"))\n')
        f.write("p_vdd = 1.1 * i_vdd\n\n")
        f.write("E_idle = integ(clip(p_vdd 4n 8n))\n")
        f.write("E_mac = integ(clip(p_vdd 8n 12n))\n")
        f.write("E_mac_net = E_mac - E_idle\n\n")

        # Sample RBL (correct sensing wire for 8T)
        f.write('RBL_mac = value(v("RBL_n") 10.5n)\n')
        f.write('RBL_idle = value(v("RBL_n") 6.5n)\n\n')

        # RWL voltages during MAC
        for i in range(MAC_ROWS):
            f.write(f'RWL_v{i} = value(v("RWL_bp{i}") 10.5n)\n')

        f.write('\nprintf("###E_IDLE=%g\\n" E_idle)\n')
        f.write('printf("###E_MAC=%g\\n" E_mac)\n')
        f.write('printf("###E_MAC_NET=%g\\n" E_mac_net)\n')
        f.write('printf("###RBL_MAC=%g\\n" RBL_mac)\n')
        f.write('printf("###RBL_IDLE=%g\\n" RBL_idle)\n')
        for i in range(MAC_ROWS):
            f.write(f'printf("###RWL{i}=%g\\n" RWL_v{i})\n')

        f.write("\nexit()\n")


def main():
    out_dir = os.path.expanduser("~/test01/imc_bp_8t")
    os.makedirs(out_dir, exist_ok=True)

    print("=" * 60)
    print("8T Bit-Parallel MAC (Analog RWL + RBL Sensing)")
    print(f"Cell: sram8t (read port for compute, write port off)")
    print(f"Weights: {WEIGHTS}, Inputs: {INPUTS}")
    print(f"Expected Y = {EXPECTED}")
    print(f"RWL voltages:")
    for i in range(MAC_ROWS):
        v = (INPUTS[i] / 255.0) * VDD
        print(f"  RWL[{i}]: {v:.4f}V (X={INPUTS[i]}, w={WEIGHTS[i]})")
    print("=" * 60)

    generate_netlist(os.path.join(out_dir, "netlist"))
    generate_ocean(os.path.join(out_dir, "sim.ocn"))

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

    lib_src = os.path.abspath(os.path.expanduser("~/test01/sram_lib.inc"))
    lib_dst = os.path.join(out_dir, "sram_lib.inc")
    if os.path.islink(lib_dst):
        os.unlink(lib_dst)
    if not os.path.exists(lib_dst):
        os.symlink(lib_src, lib_dst)

    print(f"\nGenerated: {out_dir}/")


if __name__ == "__main__":
    main()
