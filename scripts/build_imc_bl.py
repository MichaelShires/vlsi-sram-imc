#!/usr/bin/env python3
"""
build_imc_bl.py — Bank-level MAC testbench for in-memory compute.

Computes Y = Σ w[i] × X[i] by activating MULTIPLE subarrays simultaneously.
Each subarray stores one weight w[i] and performs a normal 1-bit read.
An external digital adder tree combines the 8 subarray outputs
weighted by X[i].

Key: each subarray does a standard SRAM read (no analog tricks).
The parallelism comes from reading 8 subarrays at once.
Energy = 8 × subarray_read_energy + digital_adder_energy.
"""

import os
import math

# ============================================================
# Constants (same as other IMC testbenches)
# ============================================================

VDD = 1.1
ROWS = 64
COLS = 128
MAC_SUBS = 8  # 8 subarrays activated simultaneously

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

N_BL_INTER = ROWS - 2
R_BL = R_BL_PER_CELL * N_BL_INTER
C_BL_HALF = C_BL_PER_CELL * N_BL_INTER / 2.0
C_BL_PER_COL = C_BL_PER_CELL * ROWS
N_MID_COLS = COLS - 2
C_MID_TOTAL = C_BL_PER_COL * N_MID_COLS
C_DBL = C_DBL_PER_ROW * ROWS

NMOS_INC = '/net/hawksbill.ece.Virginia.EDU/hawkdata1/scratch/plato/app/lib/freepdk45/trunk/ncsu_basekit/models/hspice/tran_models/models_nom/NMOS_VTL.inc'
PMOS_INC = '/net/hawksbill.ece.Virginia.EDU/hawkdata1/scratch/plato/app/lib/freepdk45/trunk/ncsu_basekit/models/hspice/tran_models/models_nom/PMOS_VTL.inc'

# ============================================================
# Test Vector
# ============================================================

WEIGHTS = [1, 0, 1, 1, 0, 1, 0, 1]
INPUTS = [3, 5, 7, 2, 4, 6, 1, 8]
EXPECTED = sum(w * x for w, x in zip(WEIGHTS, INPUTS))


def generate_netlist(filepath):
    """Generate bank-level MAC testbench.

    8 pi-model subarrays, each storing one weight bit.
    All 8 fire simultaneously (one clock cycle).
    Each subarray's SA reads the weight bit (0 or 1).
    Digital adder tree (estimated analytically) multiplies each
    read result by X[i] and sums.
    """

    with open(filepath, 'w') as f:
        f.write("// Bank-Level MAC Testbench\n")
        f.write(f"// {MAC_SUBS} subarrays activated simultaneously\n")
        f.write(f"// Weights: {WEIGHTS} (1 bit per subarray)\n")
        f.write(f"// Expected result: {EXPECTED}\n")
        f.write("// Each subarray does a normal 1-bit read\n")
        f.write("// Digital adder tree combines results\n\n")

        f.write(f'include "{NMOS_INC}"\n')
        f.write(f'include "{PMOS_INC}"\n')
        f.write('include "sram_lib.inc"\n\n')

        f.write("V0 (VDD 0) vsource dc=1.1\n")
        f.write("V1 (VSS 0) vsource dc=0\n\n")

        # === 8 Independent Pi-Model Subarrays ===
        # Each has its own sram_ctrl, dummy cell, corner cells,
        # WL decoder, precharge, SA, and BL loading.
        # All share the same CLK (all fire simultaneously).

        for s in range(MAC_SUBS):
            f.write(f"// ========== Subarray {s} "
                    f"(w={WEIGHTS[s]}) ==========\n")

            # Self-timing (each subarray has own control)
            f.write(f"Xctrl{s} (VDD VSS CLK DBL{s} PRE_B{s} "
                    f"WL_EN{s} SA_EN{s}) sram_ctrl\n")
            f.write(f"Xdummy{s} (VDD VSS WL_EN{s} DBL{s}) dummy_cell\n")
            f.write(f"C_DBL{s} (DBL{s} 0) capacitor c={C_DBL:.6e}\n\n")

            # WL driver (buffers WL_EN to drive RC)
            f.write(f"Xwlb1_{s} (VDD VSS WL_EN{s} WL_ENB{s}) inv\n")
            f.write(f"Xwlb2_{s} (VDD VSS WL_ENB{s} WL_n{s}) inv\n\n")

            # Single corner cell (stores the weight bit)
            f.write(f"Xcell{s} (VDD VSS WL_n{s} BL{s} BLB{s} "
                    f"Q{s} QB{s}) sram6t\n")

            # WL pi-RC
            f.write(f"C_wl{s}_L (WL_n{s} 0) capacitor "
                    f"c={C_WL_HALF:.6e}\n")
            f.write(f"R_wl{s} (WL_n{s} WL_f{s}) resistor "
                    f"r={R_WL:.6e}\n")
            f.write(f"C_wl{s}_R (WL_f{s} 0) capacitor "
                    f"c={C_WL_HALF:.6e}\n")

            # Far corner cell (WL inactive for pi-model)
            f.write(f"Xcell_f{s} (VDD VSS WL_f{s} BL_f{s} BLB_f{s} "
                    f"Qf{s} QBf{s}) sram6t\n")

            # BL pi-RC
            f.write(f"C_bl{s}_T (BL{s} 0) capacitor "
                    f"c={C_BL_HALF:.6e}\n")
            f.write(f"R_bl{s} (BL{s} BL{s}_bot) resistor "
                    f"r={R_BL:.6e}\n")
            f.write(f"C_bl{s}_B (BL{s}_bot 0) capacitor "
                    f"c={C_BL_HALF:.6e}\n")
            f.write(f"C_blb{s}_T (BLB{s} 0) capacitor "
                    f"c={C_BL_HALF:.6e}\n")
            f.write(f"R_blb{s} (BLB{s} BLB{s}_bot) resistor "
                    f"r={R_BL:.6e}\n")
            f.write(f"C_blb{s}_B (BLB{s}_bot 0) capacitor "
                    f"c={C_BL_HALF:.6e}\n")

            # Bottom cells (inactive WL)
            f.write(f"Xcell_bl{s} (VDD VSS VSS BL{s}_bot BLB{s}_bot "
                    f"Qbl{s} QBbl{s}) sram6t\n")
            f.write(f"Xcell_br{s} (VDD VSS VSS BL_f{s}_bot BLB_f{s}_bot "
                    f"Qbr{s} QBbr{s}) sram6t\n\n")

            # BL far column RC
            f.write(f"C_blf{s}_T (BL_f{s} 0) capacitor "
                    f"c={C_BL_HALF:.6e}\n")
            f.write(f"R_blf{s} (BL_f{s} BL_f{s}_bot) resistor "
                    f"r={R_BL:.6e}\n")
            f.write(f"C_blf{s}_B (BL_f{s}_bot 0) capacitor "
                    f"c={C_BL_HALF:.6e}\n")
            f.write(f"C_blbf{s}_T (BLB_f{s} 0) capacitor "
                    f"c={C_BL_HALF:.6e}\n")
            f.write(f"R_blbf{s} (BLB_f{s} BLB_f{s}_bot) resistor "
                    f"r={R_BL:.6e}\n")
            f.write(f"C_blbf{s}_B (BLB_f{s}_bot 0) capacitor "
                    f"c={C_BL_HALF:.6e}\n\n")

            # Intermediate columns (lumped)
            c_mid = C_BL_PER_COL * N_MID_COLS
            c_q = C_CELL_Q * N_MID_COLS
            r_rst = 3e-9 / c_q
            f.write(f"C_mid{s} (BLmid{s} 0) capacitor "
                    f"c={c_mid:.6e}\n")
            f.write(f"C_midb{s} (BLBmid{s} 0) capacitor "
                    f"c={c_mid:.6e}\n")
            f.write(f"Xpre_mid{s} (VDD PRE_B{s} BLmid{s} BLBmid{s}) "
                    f"precharge m={N_MID_COLS}\n")
            f.write(f"M_mid{s} (BLmid{s} WL_n{s} midQ{s} VSS) "
                    f"NMOS_VTL w=135n l=50n m={N_MID_COLS}\n")
            f.write(f"C_midQ{s} (midQ{s} 0) capacitor c={c_q:.6e}\n")
            f.write(f"R_midR{s} (midQ{s} 0) resistor r={r_rst:.6e}\n\n")

            # Precharge + SA on near column
            f.write(f"Xpre{s} (VDD PRE_B{s} BL{s} BLB{s}) precharge\n")
            f.write(f"Xpre_f{s} (VDD PRE_B{s} BL_f{s} BLB_f{s}) "
                    f"precharge\n")
            f.write(f"Xsa{s} (VDD VSS SA_EN{s} BL{s} BLB{s}) "
                    f"sense_amp\n\n")

            # IC: weight stored in cell
            q_val = "1.1" if WEIGHTS[s] else "0"
            qb_val = "0" if WEIGHTS[s] else "1.1"
            f.write(f"ic Q{s}={q_val} QB{s}={qb_val} "
                    f"Qf{s}=0 QBf{s}=1.1 "
                    f"Qbl{s}=0 QBbl{s}=1.1 "
                    f"Qbr{s}=0 QBbr{s}=1.1 midQ{s}=0\n\n")

        # === Clock (shared, all subarrays fire simultaneously) ===
        f.write("// --- Clock (all 8 subarrays fire on same CLK) ---\n")
        f.write("V_CLK (CLK 0) vsource type=pulse val0=0 val1=1.1 "
                "period=4n delay=2n rise=0.01n fall=0.01n width=1.9n\n")
        f.write("// Cycle 0: Settle | Cycle 1: Idle | "
                "Cycle 2: MAC (all subs read) | Cycle 3: Post\n")


def generate_ocean(filepath):
    """Generate Ocean script for bank-level MAC."""
    with open(filepath, 'w') as f:
        f.write(f";; Bank-Level MAC: {MAC_SUBS} subarrays simultaneous\n")
        f.write(f";; Expected: {EXPECTED}\n\n")

        f.write("simulator( 'spectre )\n")
        f.write('design( "netlist" )\n')
        f.write('resultsDir( "./results" )\n\n')

        f.write("analysis( 'tran ?start 0 ?stop 16n ?step 0.01n )\n\n")

        f.write('save( \'i "V0:p" )\n')
        f.write('save( \'v "CLK" )\n')
        for s in range(MAC_SUBS):
            f.write(f'save( \'v "BL{s}" "BLB{s}" "WL_n{s}" '
                    f'"SA_EN{s}" "Q{s}" )\n')
        f.write("run()\n\n")

        f.write("selectResults('tran)\n\n")

        f.write('i_vdd = abs(i("V0:p"))\n')
        f.write("p_vdd = 1.1 * i_vdd\n\n")

        f.write("E_idle = integ(clip(p_vdd 4n 8n))\n")
        f.write("E_mac = integ(clip(p_vdd 8n 12n))\n")
        f.write("E_mac_net = E_mac - E_idle\n\n")

        # Read each subarray's BL at sense time
        for s in range(MAC_SUBS):
            f.write(f'BL_s{s} = value(v("BL{s}") 10.5n)\n')

        f.write("\n")
        f.write('printf("###E_IDLE=%g\\n" E_idle)\n')
        f.write('printf("###E_MAC=%g\\n" E_mac)\n')
        f.write('printf("###E_MAC_NET=%g\\n" E_mac_net)\n')
        for s in range(MAC_SUBS):
            f.write(f'printf("###BL{s}=%g\\n" BL_s{s})\n')

        f.write("\nexit()\n")


def main():
    out_dir = os.path.expanduser("~/test01/imc_bl")
    os.makedirs(out_dir, exist_ok=True)

    print("=" * 60)
    print("Bank-Level MAC Testbench Generator")
    print(f"Weights: {WEIGHTS}")
    print(f"Inputs:  {INPUTS}")
    print(f"Expected Y = {EXPECTED}")
    print(f"{MAC_SUBS} subarrays activated simultaneously")
    print("Single-cycle operation (all subs read in parallel)")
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
