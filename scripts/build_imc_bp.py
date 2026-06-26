#!/usr/bin/env python3
"""
build_imc_bp.py — Bit-parallel MAC testbench for in-memory compute.

Computes Y = Σ w[i] × X[i] in a SINGLE cycle.
Each input X[i] is applied as a binary-weighted WL drive:
  WL[i] voltage = (X[i] / 255) × VDD

This creates an analog current through the cell proportional to X[i].
The BL voltage/current encodes the weighted sum directly.

Key difference from bit-serial: 1 cycle vs 8, but requires
analog WL driving (DAC per row) and higher-resolution ADC.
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
CELL_HEIGHT = 0.65e-6
R_WL_PER_CELL = 0.38 * (CELL_WIDTH / 65e-9)
R_BL_PER_CELL = 0.25 * (CELL_HEIGHT / 70e-9)
C_WL_PER_CELL = 0.13e-15
C_BL_PER_CELL = 0.18e-15
C_DBL_PER_ROW = 85e-15 / 64
C_CELL_Q = 1.0e-15

N_WL_INTER = COLS - 2
R_WL = R_WL_PER_CELL * N_WL_INTER
C_WL_HALF = C_WL_PER_CELL * N_WL_INTER / 2.0

NON_MAC_ROWS = ROWS - MAC_ROWS
R_BL_56 = R_BL_PER_CELL * max(NON_MAC_ROWS - 2, 0)
C_BL_HALF_56 = C_BL_PER_CELL * max(NON_MAC_ROWS - 2, 0) / 2.0
C_BL_PER_COL = C_BL_PER_CELL * ROWS
N_MID_COLS = COLS - 2
C_MID_TOTAL = C_BL_PER_COL * N_MID_COLS
C_DBL = C_DBL_PER_ROW * ROWS

NMOS_INC = '/net/hawksbill.ece.Virginia.EDU/hawkdata1/scratch/plato/app/lib/freepdk45/trunk/ncsu_basekit/models/hspice/tran_models/models_nom/NMOS_VTL.inc'
PMOS_INC = '/net/hawksbill.ece.Virginia.EDU/hawkdata1/scratch/plato/app/lib/freepdk45/trunk/ncsu_basekit/models/hspice/tran_models/models_nom/PMOS_VTL.inc'

# ============================================================
# Test Vector (same as bit-serial for fair comparison)
# ============================================================

WEIGHTS = [1, 0, 1, 1, 0, 1, 0, 1]  # 1-bit weights
INPUTS = [3, 5, 7, 2, 4, 6, 1, 8]   # 8-bit inputs
EXPECTED = sum(w * x for w, x in zip(WEIGHTS, INPUTS))  # 26


def generate_netlist(filepath):
    """Generate bit-parallel MAC testbench.

    Key: each WL is driven with an ANALOG voltage proportional to X[i].
    WL_i = (X[i]/255) × VDD when WL_EN is active.
    The access transistor operates in the linear/saturation region
    depending on the WL voltage, creating a current ∝ X[i].
    """

    with open(filepath, 'w') as f:
        f.write("// Bit-Parallel MAC Testbench\n")
        f.write(f"// {MAC_ROWS}-element dot product, SINGLE CYCLE\n")
        f.write(f"// Weights: {WEIGHTS}\n")
        f.write(f"// Inputs:  {INPUTS}\n")
        f.write(f"// Expected result: {EXPECTED}\n")
        f.write("// WL[i] driven with analog voltage ∝ X[i]\n\n")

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

        # === 8 Weight Cells ===
        f.write("// --- 8 Weight Cells ---\n")
        for i in range(MAC_ROWS):
            f.write(f"Xcell{i} (VDD VSS WL_bp{i} BL_n BLB_n "
                    f"Q{i} QB{i}) sram6t\n")
        f.write("\n")

        # === Binary-Weighted WL Drivers ===
        # In bit-parallel, WL voltage = (X[i]/255) × VDD × WL_EN
        # Model: AND gate passes WL_EN to an analog voltage source
        # The analog voltage represents the DAC output for X[i]
        #
        # For Spectre: use a voltage-controlled voltage source, or
        # simpler: drive WL with a fixed voltage (since X doesn't change
        # during the MAC cycle). Use transmission gate gated by WL_EN.
        f.write("// --- Binary-Weighted WL Drivers ---\n")
        f.write("// Each WL driven with analog voltage = (X[i]/255) × VDD\n")
        f.write("// Gated by WL_EN via transmission gate\n\n")

        for i in range(MAC_ROWS):
            x_val = INPUTS[i]
            w_val = WEIGHTS[i]
            # DAC voltage: proportional to input value
            v_wl = (x_val / 255.0) * VDD if w_val else 0.0

            # Voltage source for the DAC output
            f.write(f"// Row {i}: w={w_val}, X={x_val}, "
                    f"V_WL = {v_wl:.4f}V\n")
            f.write(f"V_dac{i} (DAC{i} 0) vsource dc={v_wl:.6f}\n")

            # Gate with WL_EN using AND2 for digital gating
            # Since DAC is analog, use a transmission gate instead
            # tg_pair passes DAC[i] to WL_bp[i] when WL_EN=1
            f.write(f"Xtg_wl{i} (VDD VSS WL_EN "
                    f"DAC{i} DAC{i} WL_bp{i} WL_bp{i}) tg_pair\n")
        f.write("\n")

        # === WL Pi-RC ===
        f.write("// --- WL Pi-RC (8 wordlines × 128-col RC) ---\n")
        for i in range(MAC_ROWS):
            f.write(f"C_wl{i}_L (WL_bp{i} 0) capacitor "
                    f"c={C_WL_HALF:.6e}\n")
            f.write(f"R_wl{i} (WL_bp{i} WL_bp{i}_far) resistor "
                    f"r={R_WL:.6e}\n")
            f.write(f"C_wl{i}_R (WL_bp{i}_far 0) capacitor "
                    f"c={C_WL_HALF:.6e}\n")
        f.write("\n")

        # === BL Loading ===
        f.write(f"// --- BL Loading ({NON_MAC_ROWS} non-MAC rows) ---\n")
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

        # === Intermediate Columns ===
        f.write(f"// --- Intermediate Columns ({N_MID_COLS} cols) ---\n")
        f.write(f"C_bl_mid (BL_mid 0) capacitor c={C_MID_TOTAL:.6e}\n")
        f.write(f"C_blb_mid (BLB_mid 0) capacitor c={C_MID_TOTAL:.6e}\n")
        f.write(f"Xpre_mid (VDD PRE_B BL_mid BLB_mid) precharge "
                f"m={N_MID_COLS}\n")
        for i in range(MAC_ROWS):
            c_q = C_CELL_Q * N_MID_COLS
            r_rst = 3e-9 / c_q
            f.write(f"M_mid{i} (BL_mid WL_bp{i} midQ{i} VSS) "
                    f"NMOS_VTL w=135n l=50n m={N_MID_COLS}\n")
            f.write(f"C_midQ{i} (midQ{i} 0) capacitor c={c_q:.6e}\n")
            f.write(f"R_midR{i} (midQ{i} 0) resistor r={r_rst:.6e}\n")
        f.write("\n")

        # === Precharge ===
        f.write("Xpre_n (VDD PRE_B BL_n BLB_n) precharge\n\n")

        # === Initial Conditions ===
        ic_parts = []
        for i in range(MAC_ROWS):
            if WEIGHTS[i]:
                ic_parts.append(f"Q{i}=1.1 QB{i}=0")
            else:
                ic_parts.append(f"Q{i}=0 QB{i}=1.1")
        for i in range(MAC_ROWS):
            ic_parts.append(f"midQ{i}=0")
        f.write(f"ic {' '.join(ic_parts)}\n\n")

        # === Clock (only need 4 cycles: settle, idle, MAC, post) ===
        f.write("// --- Clock ---\n")
        f.write("V_CLK (CLK 0) vsource type=pulse val0=0 val1=1.1 "
                "period=4n delay=2n rise=0.01n fall=0.01n width=1.9n\n\n")

        f.write("// Cycle 0 (0-4ns): Settle\n")
        f.write("// Cycle 1 (4-8ns): Idle baseline\n")
        f.write("// Cycle 2 (8-12ns): MAC operation (single cycle!)\n")
        f.write("// Cycle 3 (12-16ns): Post-MAC\n")


def generate_ocean(filepath):
    """Generate Ocean script for bit-parallel MAC."""
    with open(filepath, 'w') as f:
        f.write(";; Bit-Parallel MAC Energy Measurement\n")
        f.write(f";; Single-cycle MAC, expected result: {EXPECTED}\n\n")

        f.write("simulator( 'spectre )\n")
        f.write('design( "netlist" )\n')
        f.write('resultsDir( "./results" )\n\n')

        f.write("analysis( 'tran ?start 0 ?stop 16n ?step 0.01n )\n\n")

        f.write('save( \'i "V0:p" )\n')
        f.write('save( \'v "CLK" "PRE_B" "WL_EN" "SA_EN" '
                '"BL_n" "BLB_n" "DBL" )\n')
        for i in range(MAC_ROWS):
            f.write(f'save( \'v "WL_bp{i}" "DAC{i}" )\n')
        f.write("run()\n\n")

        f.write("selectResults('tran)\n\n")

        # Energy
        f.write('i_vdd = abs(i("V0:p"))\n')
        f.write("p_vdd = 1.1 * i_vdd\n\n")

        f.write("E_idle = integ(clip(p_vdd 4n 8n))\n")
        f.write("E_mac = integ(clip(p_vdd 8n 12n))\n")
        f.write("E_mac_net = E_mac - E_idle\n\n")

        # BLB encodes the correct weighted sum
        # (weight=1 cells discharge BLB through M6→QB=0)
        f.write('BLB_mac = value(v("BLB_n") 10.5n)\n')
        f.write('BLB_idle = value(v("BLB_n") 6.5n)\n\n')

        # WL voltages during MAC
        for i in range(MAC_ROWS):
            f.write(f'WL_v{i} = value(v("WL_bp{i}") 10.5n)\n')

        f.write("\n")
        f.write('printf("###E_IDLE=%g\\n" E_idle)\n')
        f.write('printf("###E_MAC=%g\\n" E_mac)\n')
        f.write('printf("###E_MAC_NET=%g\\n" E_mac_net)\n')
        f.write('printf("###BLB_MAC=%g\\n" BLB_mac)\n')
        f.write('printf("###BLB_IDLE=%g\\n" BLB_idle)\n')
        for i in range(MAC_ROWS):
            f.write(f'printf("###WL{i}=%g\\n" WL_v{i})\n')

        f.write("\nexit()\n")


def main():
    out_dir = os.path.expanduser("~/test01/imc_bp")
    os.makedirs(out_dir, exist_ok=True)

    # Compute expected weighted sum on BL
    weighted_sum = sum(w * x for w, x in zip(WEIGHTS, INPUTS))
    max_sum = sum(WEIGHTS) * 255  # max possible
    print("=" * 60)
    print("Bit-Parallel MAC Testbench Generator")
    print(f"Weights: {WEIGHTS}")
    print(f"Inputs:  {INPUTS}")
    print(f"Expected Y = {weighted_sum}")
    print(f"WL voltages: ", end="")
    for i in range(MAC_ROWS):
        v = (INPUTS[i]/255.0)*VDD if WEIGHTS[i] else 0
        print(f"WL{i}={v:.3f}V ", end="")
    print()
    print("Single-cycle operation (vs 8 cycles for bit-serial)")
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

    lib_src = os.path.abspath(os.path.expanduser("~/test01/sram_lib.inc"))
    lib_dst = os.path.join(out_dir, "sram_lib.inc")
    if os.path.islink(lib_dst):
        os.unlink(lib_dst)
    if not os.path.exists(lib_dst):
        os.symlink(lib_src, lib_dst)

    print(f"\nGenerated: {out_dir}/")


if __name__ == "__main__":
    main()
