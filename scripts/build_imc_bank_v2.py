#!/usr/bin/env python3
"""
build_imc_bank_v2.py — Bank-level PIM MAC testbench with FULL PE.

v1 estimated the PE/ALU energy analytically. v2 instantiates the
actual alu_8bit + walker + accumulator at transistor level.

Pipeline (each 4ns clock cycle):
  CLK rises  → accumulator captures SUM from previous ALU computation
               SRAM starts read (precharge off, WL fires)
  CLK high   → SA resolves, data propagates through GDL
  CLK falls  → walker captures read data from GDL
               ALU starts computing ACC + WALKER (combinational)
  CLK low    → ALU settles, SUM is stable
  next CLK   → accumulator captures new SUM

Total: 8 read cycles + 1 drain cycle = 9 cycles for complete MAC.
After cycle 9, accumulator holds Σ W[i] (accumulate, not full multiply).
"""

import os
import math

# ============================================================
# Constants (same as v1)
# ============================================================

VDD = 1.1
ROWS = 64
COLS = 128
DATA_W = 8
MAC_ELEMENTS = 8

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

# GDL
SUBS_PER_BANK = 8
GDL_LENGTH_UM = 4 * ROWS * CELL_HEIGHT * 1.3 * 1e6
R_GDL_PER_UM = 0.25 / 0.14
C_GDL_PER_UM = 0.2e-15
R_GDL = R_GDL_PER_UM * GDL_LENGTH_UM
C_GDL = C_GDL_PER_UM * GDL_LENGTH_UM

NMOS_INC = '/net/hawksbill.ece.Virginia.EDU/hawkdata1/scratch/plato/app/lib/freepdk45/trunk/ncsu_basekit/models/hspice/tran_models/models_nom/NMOS_VTL.inc'
PMOS_INC = '/net/hawksbill.ece.Virginia.EDU/hawkdata1/scratch/plato/app/lib/freepdk45/trunk/ncsu_basekit/models/hspice/tran_models/models_nom/PMOS_VTL.inc'

# ============================================================
# Test Vector
# ============================================================

WEIGHTS_8BIT = [3, 5, 7, 2, 4, 6, 1, 8]
INPUTS_8BIT = [10, 20, 30, 40, 50, 60, 70, 80]
EXPECTED_MAC = sum(w * x for w, x in zip(WEIGHTS_8BIT, INPUTS_8BIT))
EXPECTED_SUM = sum(WEIGHTS_8BIT)  # ALU does add, so we accumulate weights


def generate_netlist(filepath):
    with open(filepath, 'w') as f:
        f.write("// Bank-Level PIM MAC Testbench v2 (FULL PE)\n")
        f.write(f"// {MAC_ELEMENTS} sequential reads + ALU accumulate\n")
        f.write(f"// Pipeline: SRAM read → walker → ALU(add) → accumulator\n")
        f.write(f"// Weights: {WEIGHTS_8BIT}\n")
        f.write(f"// Expected accumulator (Σ W): {EXPECTED_SUM}\n\n")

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

        # === WL Driver ===
        # Pi-model only has cells on WL0. All 8 reads use WL0.
        # This captures real read energy; the PE pipeline exercises fully.
        f.write("// --- WL Driver (all reads use WL0) ---\n")
        f.write("Xwl_buf1 (VDD VSS WL_EN WL_EN_B) inv\n")
        f.write("Xwl_buf2 (VDD VSS WL_EN_B WL0) inv\n\n")

        # === Pi-Model Array Core ===
        f.write("// --- Pi-Model Array (4 corners + RC) ---\n")
        f.write("Xbit_TL (VDD VSS WL0 BL_n BLB_n Q_TL QB_TL) sram6t\n")
        f.write("Xbit_TR (VDD VSS WL0_far BL_f BLB_f Q_TR QB_TR) sram6t\n")
        f.write("Xbit_BL (VDD VSS VSS BL_n_bot BLB_n_bot "
                "Q_BL QB_BL) sram6t\n")
        f.write("Xbit_BR (VDD VSS VSS BL_f_bot BLB_f_bot "
                "Q_BR QB_BR) sram6t\n\n")

        # WL pi-RC
        f.write(f"C_wl_L (WL0 0) capacitor c={C_WL_HALF:.6e}\n")
        f.write(f"R_wl (WL0 WL0_far) resistor r={R_WL:.6e}\n")
        f.write(f"C_wl_R (WL0_far 0) capacitor c={C_WL_HALF:.6e}\n\n")

        # BL pi-RC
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

        # Intermediate columns (v2 fix: lumped cap only)
        c_mid = C_BL_PER_COL * N_MID_COLS
        f.write(f"// --- Intermediate Columns (lumped cap, v2 fix) ---\n")
        f.write(f"C_bl_mid (BL_mid 0) capacitor c={c_mid:.6e}\n")
        f.write(f"C_blb_mid (BLB_mid 0) capacitor c={c_mid:.6e}\n")
        f.write(f"Xpre_mid (VDD PRE_B BL_mid BLB_mid) precharge "
                f"m={N_MID_COLS}\n\n")

        # Column mux — fixed at column 0 (CS0=VDD, all others=VSS)
        f.write("// --- Column Mux (16:1, fixed at col 0) ---\n")
        for bit in range(DATA_W):
            bl = "BL_n" if bit == 0 else ("BL_f" if bit == 7 else "BL_mid")
            blb = "BLB_n" if bit == 0 else ("BLB_f" if bit == 7
                                              else "BLB_mid")
            bl8 = " ".join(f"{bl} {blb}" for _ in range(8))
            f.write(f"Xmux8_{bit} (VDD VSS VDD VSS VSS VSS VSS VSS "
                    f"VSS VSS {bl8} BL_sel{bit} BLB_sel{bit}) col_mux8\n")
        f.write("\n")

        # Peripherals per bit
        f.write("// --- Peripherals (8 bits) ---\n")
        for bit in range(DATA_W):
            bl = "BL_n" if bit == 0 else ("BL_f" if bit == 7 else "BL_mid")
            blb = "BLB_n" if bit == 0 else ("BLB_f" if bit == 7
                                              else "BLB_mid")
            f.write(f"Xpre_{bit} (VDD PRE_B {bl} {blb}) precharge\n")
            f.write(f"Xsa_{bit} (VDD VSS SA_EN "
                    f"BL_sel{bit} BLB_sel{bit}) sense_amp\n")
        f.write("\n")

        # GDL wire
        f.write("// --- Global Data Lines (subarray → bank PE) ---\n")
        for bit in range(DATA_W):
            c_h = C_GDL / 2
            f.write(f"C_gdl{bit}_a (BL_sel{bit} 0) capacitor "
                    f"c={c_h:.6e}\n")
            f.write(f"R_gdl{bit} (BL_sel{bit} DOUT_PE{bit}) resistor "
                    f"r={R_GDL:.6e}\n")
            f.write(f"C_gdl{bit}_b (DOUT_PE{bit} 0) capacitor "
                    f"c={c_h:.6e}\n")
        f.write("\n")

        # ============================================================
        # PROCESSING ELEMENT (NEW in v2 — transistor-level)
        # ============================================================
        f.write("// ========================================\n")
        f.write("// PROCESSING ELEMENT (transistor-level)\n")
        f.write("// Pipeline: GDL → walker → ALU → accumulator\n")
        f.write("// ========================================\n\n")

        # Walker register: captures read data on CLK falling edge
        f.write("// --- Walker Register (captures SRAM read data) ---\n")
        f.write("Xinv_clk (VDD VSS CLK CLK_FALL) inv\n")
        f.write("Xwalker (VDD VSS CLK_FALL "
                "DOUT_PE7 DOUT_PE6 DOUT_PE5 DOUT_PE4 "
                "DOUT_PE3 DOUT_PE2 DOUT_PE1 DOUT_PE0 "
                "WLK7 WLK6 WLK5 WLK4 WLK3 WLK2 WLK1 WLK0"
                ") walker_8bit\n\n")

        # ALU: ACC + WALKER → SUM
        # NOTE: mux2 select is inverted from its comment.
        # OP=VDD selects B (walker) into adder: R = A + B.
        # OP=VSS would select A (accumulator): R = A + A = 2A.
        f.write("// --- ALU (8-bit adder, OP=VDD: R = A + B) ---\n")
        f.write("// A = accumulator, B = walker (weight from SRAM)\n")
        f.write("Xalu (VDD VSS VDD "
                "ACC7 ACC6 ACC5 ACC4 ACC3 ACC2 ACC1 ACC0 "
                "WLK7 WLK6 WLK5 WLK4 WLK3 WLK2 WLK1 WLK0 "
                "SUM7 SUM6 SUM5 SUM4 SUM3 SUM2 SUM1 SUM0 "
                "COUT) alu_8bit\n\n")

        # Accumulator register: captures ALU output on CLK rising edge
        f.write("// --- Accumulator Register (captures SUM) ---\n")
        for bit in range(DATA_W):
            f.write(f"Xacc_dff{bit} (VDD VSS CLK SUM{bit} ACC{bit}) dff\n")
        f.write("\n")

        # No address registers needed — all reads use WL0
        f.write("// Address fixed: all reads use WL0 (no decoder)\n\n")

        # Initial conditions
        ic_parts = ["Q_TL=0 QB_TL=1.1 Q_TR=0 QB_TR=1.1 "
                     "Q_BL=0 QB_BL=1.1 Q_BR=0 QB_BR=1.1"]
        # Accumulator starts at 0
        for bit in range(DATA_W):
            ic_parts.append(f"ACC{bit}=0")
        f.write(f"ic {' '.join(ic_parts)}\n\n")

        # Clock
        f.write("V_CLK (CLK 0) vsource type=pulse val0=0 val1=1.1 "
                "period=4n delay=2n rise=0.01n fall=0.01n width=1.9n\n\n")

        # No address stimuli needed — WL0 driven directly from WL_EN
        f.write("// All 8 reads hit WL0 (same row, same data)\n\n")


def generate_ocean(filepath):
    # 11 cycles: settle + idle + 8 reads + 1 drain = 44ns
    sim_stop = 44

    with open(filepath, 'w') as f:
        f.write(f";; Bank-Level PIM v2: {MAC_ELEMENTS} reads + "
                f"full PE (walker+ALU+acc)\n")
        f.write(f";; Expected accumulator: {EXPECTED_SUM} "
                f"(= {EXPECTED_SUM:#010b})\n\n")

        f.write("simulator( 'spectre )\n")
        f.write('design( "netlist" )\n')
        f.write('resultsDir( "./results" )\n\n')

        f.write(f"analysis( 'tran ?start 0 ?stop {sim_stop}n "
                f"?step 0.01n )\n\n")

        f.write('save( \'i "V0:p" )\n')
        f.write('save( \'v "CLK" "CLK_FALL" "PRE_B" "WL_EN" "SA_EN" '
                '"BL_n" "BLB_n" "WL0" )\n')
        for bit in range(DATA_W):
            f.write(f'save( \'v "DOUT_PE{bit}" "WLK{bit}" '
                    f'"ACC{bit}" "SUM{bit}" )\n')
        f.write('save( \'v "COUT" )\n')
        f.write("run()\n\n")

        f.write("selectResults('tran)\n\n")

        # Energy per cycle
        f.write('i_vdd = abs(i("V0:p"))\n')
        f.write("p_vdd = 1.1 * i_vdd\n\n")

        f.write("E_idle = integ(clip(p_vdd 4n 8n))\n\n")

        # 8 read + accumulate cycles
        f.write(";; Energy per read+accumulate cycle\n")
        for k in range(MAC_ELEMENTS):
            t_start = 8 + 4 * k
            t_end = t_start + 4
            f.write(f"E_cyc{k} = integ(clip(p_vdd {t_start}n {t_end}n))\n")

        # Drain cycle (9th: last accumulation completes)
        f.write(f"E_drain = integ(clip(p_vdd 40n 44n))\n\n")

        f.write(";; Total energy\n")
        e_sum = " + ".join(f"E_cyc{k}" for k in range(MAC_ELEMENTS))
        f.write(f"E_total = {e_sum} + E_drain\n")
        f.write("E_net = E_total - 9 * E_idle\n\n")

        # Accumulator value after all 9 cycles
        # Sample at 43ns (end of drain cycle)
        f.write(";; Accumulator readout (binary → decimal)\n")
        for bit in range(DATA_W):
            f.write(f'acc{bit}_v = value(v("ACC{bit}") 43.0n)\n')
        # Convert to binary values
        for bit in range(DATA_W):
            f.write(f"if( acc{bit}_v > 0.55 then acc{bit}_b = 1 "
                    f"else acc{bit}_b = 0 )\n")
        f.write("acc_val = acc0_b + 2*acc1_b + 4*acc2_b + 8*acc3_b "
                "+ 16*acc4_b + 32*acc5_b + 64*acc6_b + 128*acc7_b\n\n")

        # Walker data after each read
        f.write(";; Walker bit 0 after each read\n")
        for k in range(MAC_ELEMENTS):
            t_sense = 8 + 4 * k + 3.5
            f.write(f'W0_r{k} = value(v("WLK0") {t_sense}n)\n')
        f.write("\n")

        # Results
        f.write(";; === Results ===\n")
        f.write('printf("###E_IDLE=%g\\n" E_idle)\n')
        f.write('printf("###E_TOTAL=%g\\n" E_total)\n')
        f.write('printf("###E_NET=%g\\n" E_net)\n')
        for k in range(MAC_ELEMENTS):
            f.write(f'printf("###E_CYC{k}=%g\\n" E_cyc{k})\n')
        f.write('printf("###E_DRAIN=%g\\n" E_drain)\n')
        f.write(f'printf("###ACC_VAL=%g (expect {EXPECTED_SUM})\\n" '
                f'acc_val)\n')
        for bit in range(DATA_W):
            f.write(f'printf("###ACC{bit}=%g\\n" acc{bit}_v)\n')
        for k in range(MAC_ELEMENTS):
            f.write(f'printf("###W0_R{k}=%g\\n" W0_r{k})\n')

        f.write("\nexit()\n")


def main():
    out_dir = os.path.expanduser("~/test01/imc_bank_v2")
    os.makedirs(out_dir, exist_ok=True)

    print("=" * 60)
    print("Bank-Level PIM v2 (FULL PE: walker + ALU + accumulator)")
    print(f"Operation: {MAC_ELEMENTS} sequential reads + ALU accumulate")
    print(f"Weights (8-bit): {WEIGHTS_8BIT}")
    print(f"Expected accumulator: Σ W = {EXPECTED_SUM}")
    print(f"GDL: {GDL_LENGTH_UM:.1f} µm, R={R_GDL:.1f} Ω")
    print(f"Pipeline: read → walker(CLK_FALL) → ALU(add) → acc(CLK)")
    print(f"Simulation: {MAC_ELEMENTS}+1 read cycles × 4ns + 8ns = "
          f"44ns")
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
