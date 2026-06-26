#!/usr/bin/env python3
"""
build_imc_bank_8t.py — 8T Bank-level PIM MAC testbench with FULL PE.

Same architecture as build_imc_bank_v2.py (6T) but uses sram8t cells:
  - Read path: RWL + RBL (isolated from storage nodes)
  - Write path: WL + BL/BLB (inactive during reads)
  - RBL is single-ended → precharge_se, no differential SA needed
  - Column mux operates on RBL only (half the mux width of 6T)
  - GDL carries RBL data to PE
  - PE pipeline identical: walker → ALU(add) → accumulator
"""

import os
import math

# ============================================================
# Constants
# ============================================================

VDD = 1.1
ROWS = 64
COLS = 128
DATA_W = 8
MAC_ELEMENTS = 8

CELL_WIDTH = 0.37e-6
CELL_HEIGHT_6T = 0.65e-6
CELL_HEIGHT_8T = 0.88e-6

R_WL_PER_CELL = 0.38 * (CELL_WIDTH / 65e-9)
C_WL_PER_CELL = 0.13e-15
R_BL_PER_CELL = 0.25 * (CELL_HEIGHT_6T / 70e-9)
C_BL_PER_CELL = 0.18e-15
R_RBL_PER_CELL = 0.25 * (CELL_HEIGHT_8T / 70e-9)
C_RBL_PER_CELL = 0.20e-15
C_DBL_PER_ROW = 85e-15 / 64
C_CELL_Q = 1.0e-15

# WL/RWL pi-RC (same metal, same width)
N_WL_INTER = COLS - 2
R_WL = R_WL_PER_CELL * N_WL_INTER
C_WL_HALF = C_WL_PER_CELL * N_WL_INTER / 2.0

# BL pi-RC (write path, 6T dimensions)
N_BL_INTER = ROWS - 2
R_BL = R_BL_PER_CELL * N_BL_INTER
C_BL_HALF = C_BL_PER_CELL * N_BL_INTER / 2.0
C_BL_PER_COL = C_BL_PER_CELL * ROWS

# RBL pi-RC (read path, 8T dimensions)
R_RBL = R_RBL_PER_CELL * N_BL_INTER
C_RBL_HALF = C_RBL_PER_CELL * N_BL_INTER / 2.0
C_RBL_PER_COL = C_RBL_PER_CELL * ROWS

N_MID_COLS = COLS - 2
C_BL_MID = C_BL_PER_COL * N_MID_COLS
C_RBL_MID = C_RBL_PER_COL * N_MID_COLS
C_DBL = C_DBL_PER_ROW * ROWS

# GDL
GDL_LENGTH_UM = 4 * ROWS * CELL_HEIGHT_8T * 1.3 * 1e6
R_GDL_PER_UM = 0.25 / 0.14
C_GDL_PER_UM = 0.2e-15
R_GDL = R_GDL_PER_UM * GDL_LENGTH_UM
C_GDL = C_GDL_PER_UM * GDL_LENGTH_UM

NMOS_INC = '/net/hawksbill.ece.Virginia.EDU/hawkdata1/scratch/plato/app/lib/freepdk45/trunk/ncsu_basekit/models/hspice/tran_models/models_nom/NMOS_VTL.inc'
PMOS_INC = '/net/hawksbill.ece.Virginia.EDU/hawkdata1/scratch/plato/app/lib/freepdk45/trunk/ncsu_basekit/models/hspice/tran_models/models_nom/PMOS_VTL.inc'

# ============================================================
# Test Vector (same as 6T for comparison)
# ============================================================

WEIGHTS_8BIT = [3, 5, 7, 2, 4, 6, 1, 8]
INPUTS_8BIT = [10, 20, 30, 40, 50, 60, 70, 80]
EXPECTED_SUM = sum(WEIGHTS_8BIT)


def generate_netlist(filepath):
    with open(filepath, 'w') as f:
        f.write("// 8T Bank-Level PIM MAC Testbench (FULL PE)\n")
        f.write(f"// {MAC_ELEMENTS} sequential reads via RWL+RBL\n")
        f.write(f"// Pipeline: SRAM read(RBL) → walker → ALU(add) → acc\n")
        f.write(f"// Weights: {WEIGHTS_8BIT}\n")
        f.write(f"// Expected accumulator (Σ W): {EXPECTED_SUM}\n\n")

        f.write(f'include "{NMOS_INC}"\n')
        f.write(f'include "{PMOS_INC}"\n')
        f.write('include "sram_lib.inc"\n\n')

        f.write("V0 (VDD 0) vsource dc=1.1\n")
        f.write("V1 (VSS 0) vsource dc=0\n\n")

        # === Self-Timing Control ===
        # sram_ctrl provides PRE_B and WL_EN.
        # WL_EN drives RWL (read wordline) for 8T reads.
        f.write("// --- Self-Timing Control ---\n")
        f.write("Xctrl (VDD VSS CLK DBL PRE_B WL_EN SA_EN) sram_ctrl\n")
        f.write("Xdummy (VDD VSS WL_EN DBL) dummy_cell\n")
        f.write(f"C_DBL (DBL 0) capacitor c={C_DBL:.6e}\n\n")

        # === RWL Driver (all reads use RWL0) ===
        f.write("// --- RWL Driver (all reads use RWL0) ---\n")
        f.write("Xrwl_buf1 (VDD VSS WL_EN WL_EN_B) inv\n")
        f.write("Xrwl_buf2 (VDD VSS WL_EN_B RWL0) inv\n\n")

        # === Pi-Model Array Core (sram8t) ===
        # WL tied to gnd (write path off), RWL driven for reads
        # BL/BLB connected but inactive, RBL used for sensing
        f.write("// --- Pi-Model Array (4 corners, sram8t) ---\n")
        f.write("// WL=gnd (write off), RWL=RWL0 (read active)\n")
        f.write("Xbit_TL (VDD VSS VSS BL_n BLB_n RWL0 RBL_n "
                "Q_TL QB_TL) sram8t\n")
        f.write("Xbit_TR (VDD VSS VSS BL_f BLB_f RWL0_far RBL_f "
                "Q_TR QB_TR) sram8t\n")
        f.write("Xbit_BL (VDD VSS VSS BL_n_bot BLB_n_bot VSS RBL_n_bot "
                "Q_BL QB_BL) sram8t\n")
        f.write("Xbit_BR (VDD VSS VSS BL_f_bot BLB_f_bot VSS RBL_f_bot "
                "Q_BR QB_BR) sram8t\n\n")

        # RWL pi-RC (same as WL RC)
        f.write(f"C_rwl_L (RWL0 0) capacitor c={C_WL_HALF:.6e}\n")
        f.write(f"R_rwl (RWL0 RWL0_far) resistor r={R_WL:.6e}\n")
        f.write(f"C_rwl_R (RWL0_far 0) capacitor c={C_WL_HALF:.6e}\n\n")

        # RBL pi-RC (8T read bitline)
        f.write("// --- RBL Pi-RC (read bitline, 8T params) ---\n")
        for pfx, rbl, rbl2 in [
            ("n", "RBL_n", "RBL_n_bot"),
            ("f", "RBL_f", "RBL_f_bot"),
        ]:
            f.write(f"C_rbl_{pfx}T ({rbl} 0) capacitor "
                    f"c={C_RBL_HALF:.6e}\n")
            f.write(f"R_rbl_{pfx} ({rbl} {rbl2}) resistor "
                    f"r={R_RBL:.6e}\n")
            f.write(f"C_rbl_{pfx}B ({rbl2} 0) capacitor "
                    f"c={C_RBL_HALF:.6e}\n")
        f.write("\n")

        # BL pi-RC (write path, always precharged, inactive)
        f.write("// --- BL Pi-RC (write path, inactive) ---\n")
        for pfx, bl, blb, bl2, blb2 in [
            ("n", "BL_n", "BLB_n", "BL_n_bot", "BLB_n_bot"),
            ("f", "BL_f", "BLB_f", "BL_f_bot", "BLB_f_bot"),
        ]:
            f.write(f"C_bl_{pfx}T ({bl} 0) capacitor c={C_BL_HALF:.6e}\n")
            f.write(f"R_bl_{pfx} ({bl} {bl2}) resistor r={R_BL:.6e}\n")
            f.write(f"C_bl_{pfx}B ({bl2} 0) capacitor c={C_BL_HALF:.6e}\n")
            f.write(f"C_blb_{pfx}T ({blb} 0) capacitor c={C_BL_HALF:.6e}\n")
            f.write(f"R_blb_{pfx} ({blb} {blb2}) resistor r={R_BL:.6e}\n")
            f.write(f"C_blb_{pfx}B ({blb2} 0) capacitor "
                    f"c={C_BL_HALF:.6e}\n")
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

        # Precharge on measured columns
        f.write("// --- Precharge ---\n")
        f.write("// RBL: single-ended (active read path)\n")
        f.write("Xpre_rbl_n (VDD PRE_B RBL_n) precharge_se\n")
        f.write("Xpre_rbl_f (VDD PRE_B RBL_f) precharge_se\n")
        f.write("// BL/BLB: differential (write path, always precharged)\n")
        f.write("Xpre_bl_n (VDD PRE_B BL_n BLB_n) precharge\n")
        f.write("Xpre_bl_f (VDD PRE_B BL_f BLB_f) precharge\n\n")

        # GDL wire — carries RBL data to PE (single-ended, not BL/BLB)
        # For 8-bit data: bit 0 = RBL_n, bit 7 = RBL_f, bits 1-6 = RBL_mid
        f.write("// --- Global Data Lines (RBL → PE, single-ended) ---\n")
        for bit in range(DATA_W):
            rbl = "RBL_n" if bit == 0 else ("RBL_f" if bit == 7
                                              else "RBL_mid")
            c_h = C_GDL / 2
            f.write(f"C_gdl{bit}_a ({rbl} 0) capacitor c={c_h:.6e}\n")
            f.write(f"R_gdl{bit} ({rbl} DOUT_PE{bit}) resistor "
                    f"r={R_GDL:.6e}\n")
            f.write(f"C_gdl{bit}_b (DOUT_PE{bit} 0) capacitor "
                    f"c={c_h:.6e}\n")
        f.write("\n")

        # ============================================================
        # PROCESSING ELEMENT (same as 6T v2)
        # ============================================================
        f.write("// ========================================\n")
        f.write("// PROCESSING ELEMENT (transistor-level)\n")
        f.write("// Pipeline: GDL → walker → ALU → accumulator\n")
        f.write("// ========================================\n\n")

        f.write("// --- Walker Register ---\n")
        f.write("Xinv_clk (VDD VSS CLK CLK_FALL) inv\n")
        f.write("Xwalker (VDD VSS CLK_FALL "
                "DOUT_PE7 DOUT_PE6 DOUT_PE5 DOUT_PE4 "
                "DOUT_PE3 DOUT_PE2 DOUT_PE1 DOUT_PE0 "
                "WLK7 WLK6 WLK5 WLK4 WLK3 WLK2 WLK1 WLK0"
                ") walker_8bit\n\n")

        f.write("// --- ALU (OP=VDD: R = A + B) ---\n")
        f.write("Xalu (VDD VSS VDD "
                "ACC7 ACC6 ACC5 ACC4 ACC3 ACC2 ACC1 ACC0 "
                "WLK7 WLK6 WLK5 WLK4 WLK3 WLK2 WLK1 WLK0 "
                "SUM7 SUM6 SUM5 SUM4 SUM3 SUM2 SUM1 SUM0 "
                "COUT) alu_8bit\n\n")

        f.write("// --- Accumulator Register ---\n")
        for bit in range(DATA_W):
            f.write(f"Xacc_dff{bit} (VDD VSS CLK SUM{bit} ACC{bit}) dff\n")
        f.write("\n")

        # Initial conditions
        ic_parts = ["Q_TL=0 QB_TL=1.1 Q_TR=0 QB_TR=1.1 "
                     "Q_BL=0 QB_BL=1.1 Q_BR=0 QB_BR=1.1"]
        for bit in range(DATA_W):
            ic_parts.append(f"ACC{bit}=0")
        f.write(f"ic {' '.join(ic_parts)}\n\n")

        f.write("V_CLK (CLK 0) vsource type=pulse val0=0 val1=1.1 "
                "period=4n delay=2n rise=0.01n fall=0.01n width=1.9n\n\n")


def generate_ocean(filepath):
    sim_stop = 44

    with open(filepath, 'w') as f:
        f.write(f";; 8T Bank-Level PIM: {MAC_ELEMENTS} reads + "
                f"full PE (walker+ALU+acc)\n")
        f.write(f";; Cell: sram8t, read via RWL+RBL\n\n")

        f.write("simulator( 'spectre )\n")
        f.write('design( "netlist" )\n')
        f.write('resultsDir( "./results" )\n\n')

        f.write(f"analysis( 'tran ?start 0 ?stop {sim_stop}n "
                f"?step 0.01n )\n\n")

        f.write('save( \'i "V0:p" )\n')
        f.write('save( \'v "CLK" "CLK_FALL" "PRE_B" "WL_EN" '
                '"RWL0" "RBL_n" "RBL_f" )\n')
        for bit in range(DATA_W):
            f.write(f'save( \'v "DOUT_PE{bit}" "WLK{bit}" '
                    f'"ACC{bit}" "SUM{bit}" )\n')
        f.write("run()\n\n")

        f.write("selectResults('tran)\n\n")

        f.write('i_vdd = abs(i("V0:p"))\n')
        f.write("p_vdd = 1.1 * i_vdd\n\n")

        f.write("E_idle = integ(clip(p_vdd 4n 8n))\n\n")

        for k in range(MAC_ELEMENTS):
            t_s = 8 + 4 * k
            f.write(f"E_cyc{k} = integ(clip(p_vdd {t_s}n {t_s+4}n))\n")
        f.write(f"E_drain = integ(clip(p_vdd 40n 44n))\n\n")

        e_sum = " + ".join(f"E_cyc{k}" for k in range(MAC_ELEMENTS))
        f.write(f"E_total = {e_sum} + E_drain\n")
        f.write("E_net = E_total - 9 * E_idle\n\n")

        # Accumulator readout
        for bit in range(DATA_W):
            f.write(f'acc{bit}_v = value(v("ACC{bit}") 43.0n)\n')

        # Walker bit 0 per read
        f.write("\n")
        for k in range(MAC_ELEMENTS):
            t = 8 + 4 * k + 3.5
            f.write(f'W0_r{k} = value(v("WLK0") {t}n)\n')

        # RBL at sense time
        f.write("\n")
        for k in range(MAC_ELEMENTS):
            t = 8 + 4 * k + 2.5
            f.write(f'RBL_r{k} = value(v("RBL_n") {t}n)\n')

        f.write("\n;; === Results ===\n")
        f.write('printf("###E_IDLE=%g\\n" E_idle)\n')
        f.write('printf("###E_TOTAL=%g\\n" E_total)\n')
        f.write('printf("###E_NET=%g\\n" E_net)\n')
        for k in range(MAC_ELEMENTS):
            f.write(f'printf("###E_CYC{k}=%g\\n" E_cyc{k})\n')
        f.write('printf("###E_DRAIN=%g\\n" E_drain)\n')
        for bit in range(DATA_W):
            f.write(f'printf("###ACC{bit}=%g\\n" acc{bit}_v)\n')
        for k in range(MAC_ELEMENTS):
            f.write(f'printf("###W0_R{k}=%g\\n" W0_r{k})\n')
        for k in range(MAC_ELEMENTS):
            f.write(f'printf("###RBL_R{k}=%g\\n" RBL_r{k})\n')

        f.write("\nexit()\n")


def main():
    out_dir = os.path.expanduser("~/test01/imc_bank_8t")
    os.makedirs(out_dir, exist_ok=True)

    print("=" * 60)
    print("8T Bank-Level PIM (FULL PE: walker + ALU + accumulator)")
    print(f"Cell: sram8t (RWL+RBL read path)")
    print(f"Operation: {MAC_ELEMENTS} sequential reads + ALU accumulate")
    print(f"Weights (8-bit): {WEIGHTS_8BIT}")
    print(f"Expected accumulator: Σ W = {EXPECTED_SUM}")
    print(f"GDL: {GDL_LENGTH_UM:.1f} µm (8T cell height)")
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
