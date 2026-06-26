#!/usr/bin/env python3
"""
build_imc_bank.py — Bank-level PIM MAC testbench (BLIMP-style).

Architecture (adapted from IISWC 2024 paper for SRAM):
  - Processing Element (PE) with ALU + walkers at each bank interface
  - Data flows through normal SRAM read path: subarray → SA → GDL → PE
  - PE performs multiply-accumulate in digital domain
  - No analog tricks — standard SRAM reads + digital compute
  - Banks operate independently; 8 banks = 8 parallel MACs

For a single 8-element MAC:
  - 8 sequential SRAM reads (fetch weights W[0]..W[7] into walker)
  - 8 ALU multiply-accumulate operations (pipelined with reads)
  - Total: ~9 cycles (pipelined) or 16 cycles (sequential)

Simulation: We simulate 8 sequential SRAM reads from a single
pi-model subarray (capturing read energy + GDL wire energy).
The PE/ALU energy is estimated analytically.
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
MAC_ELEMENTS = 8  # 8 weights to read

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

# GDL: wire from subarray output to bank PE
# In our 64KB SRAM: 8 subarrays per bank, arranged vertically
# GDL length ≈ 4 × subarray height (average distance)
SUBS_PER_BANK = 8
GDL_LENGTH_UM = 4 * ROWS * CELL_HEIGHT * 1.3 * 1e6  # ~140 µm
R_GDL_PER_UM = 0.25 / 0.14  # metal4
C_GDL_PER_UM = 0.2e-15
R_GDL = R_GDL_PER_UM * GDL_LENGTH_UM
C_GDL = C_GDL_PER_UM * GDL_LENGTH_UM
# For 8-bit data bus: 8 wires
R_GDL_TOTAL = R_GDL  # per wire
C_GDL_TOTAL = C_GDL * DATA_W  # total for 8 wires

NMOS_INC = '/net/hawksbill.ece.Virginia.EDU/hawkdata1/scratch/plato/app/lib/freepdk45/trunk/ncsu_basekit/models/hspice/tran_models/models_nom/NMOS_VTL.inc'
PMOS_INC = '/net/hawksbill.ece.Virginia.EDU/hawkdata1/scratch/plato/app/lib/freepdk45/trunk/ncsu_basekit/models/hspice/tran_models/models_nom/PMOS_VTL.inc'

# ============================================================
# Test Vector (same as other architectures for fair comparison)
# ============================================================

# For bank-level: weights are 8-bit values stored normally in SRAM
# The PE reads them as bytes and multiplies digitally
# For simulation: store 8 different values in 8 rows of the subarray
# Each read fetches one 8-bit weight

WEIGHTS_8BIT = [3, 5, 7, 2, 4, 6, 1, 8]  # 8-bit weights
INPUTS_8BIT = [10, 20, 30, 40, 50, 60, 70, 80]  # 8-bit inputs
EXPECTED = sum(w * x for w, x in zip(WEIGHTS_8BIT, INPUTS_8BIT))
# = 3*10 + 5*20 + 7*30 + 2*40 + 4*50 + 6*60 + 1*70 + 8*80
# = 30 + 100 + 210 + 80 + 200 + 360 + 70 + 640 = 1690


def generate_netlist(filepath):
    """Generate bank-level PIM testbench.

    Simulates 8 sequential SRAM reads from a single pi-model subarray,
    one per clock cycle. This captures the read energy accurately.
    The PE at the bank interface is modeled analytically.

    The subarray has a full pi-model (4 corners, WL/BL RC, intermediate
    columns, precharge, SA, column mux, row decoder). Each read cycle
    activates a different row (fetching a different weight).
    """

    with open(filepath, 'w') as f:
        f.write("// Bank-Level PIM MAC Testbench (BLIMP-style)\n")
        f.write(f"// {MAC_ELEMENTS} sequential reads from 1 subarray\n")
        f.write(f"// PE at bank interface does MAC digitally\n")
        f.write(f"// Weights: {WEIGHTS_8BIT}\n")
        f.write(f"// Inputs:  {INPUTS_8BIT}\n")
        f.write(f"// Expected: Y = {EXPECTED}\n\n")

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

        # === Row Decoder (6-to-64) ===
        # We need to access 8 different rows sequentially
        f.write("// --- Row Decoder (6-to-64) ---\n")
        f.write("Xdec_hi (VDD VSS WL_EN RA5 RA4 RA3 "
                "GRP7 GRP6 GRP5 GRP4 GRP3 GRP2 GRP1 GRP0) decoder_3to8\n")
        f.write("Xdec_lo (VDD VSS VDD RA2 RA1 RA0 "
                "SUB7 SUB6 SUB5 SUB4 SUB3 SUB2 SUB1 SUB0) decoder_3to8\n")
        for r in range(ROWS):
            grp = r // 8
            sub = r % 8
            f.write(f"Xwl_and{r} (VDD VSS GRP{grp} SUB{sub} WL{r}) and2\n")
        f.write("\n")

        # === Pi-Model Array Core ===
        f.write("// --- Pi-Model Array (4 corners + RC) ---\n")
        f.write("Xbit_TL (VDD VSS WL0 BL_n BLB_n Q_TL QB_TL) sram6t\n")
        f.write("Xbit_TR (VDD VSS WL0_far BL_f BLB_f Q_TR QB_TR) sram6t\n")
        f.write("Xbit_BL (VDD VSS VSS BL_n_bot BLB_n_bot "
                "Q_BL QB_BL) sram6t\n")
        f.write("Xbit_BR (VDD VSS VSS BL_f_bot BLB_f_bot "
                "Q_BR QB_BR) sram6t\n\n")

        # WL pi-RC (only WL0 has RC; others add loading via decoder)
        f.write(f"C_wl_L (WL0 0) capacitor c={C_WL_HALF:.6e}\n")
        f.write(f"R_wl (WL0 WL0_far) resistor r={R_WL:.6e}\n")
        f.write(f"C_wl_R (WL0_far 0) capacitor c={C_WL_HALF:.6e}\n\n")

        # BL pi-RC
        for pfx, bl, blb, blb2, blbb2 in [
            ("n", "BL_n", "BLB_n", "BL_n_bot", "BLB_n_bot"),
            ("f", "BL_f", "BLB_f", "BL_f_bot", "BLB_f_bot"),
        ]:
            f.write(f"C_bl_{pfx}T ({bl} 0) capacitor c={C_BL_HALF:.6e}\n")
            f.write(f"R_bl_{pfx} ({bl} {blb2}) resistor r={R_BL:.6e}\n")
            f.write(f"C_bl_{pfx}B ({blb2} 0) capacitor c={C_BL_HALF:.6e}\n")
            f.write(f"C_blb_{pfx}T ({blb} 0) capacitor c={C_BL_HALF:.6e}\n")
            f.write(f"R_blb_{pfx} ({blb} {blbb2}) resistor r={R_BL:.6e}\n")
            f.write(f"C_blb_{pfx}B ({blbb2} 0) capacitor "
                    f"c={C_BL_HALF:.6e}\n")
        f.write("\n")

        # Intermediate columns
        c_mid = C_BL_PER_COL * N_MID_COLS
        c_q = C_CELL_Q * N_MID_COLS
        r_rst = 3e-9 / c_q
        f.write(f"C_bl_mid (BL_mid 0) capacitor c={c_mid:.6e}\n")
        f.write(f"C_blb_mid (BLB_mid 0) capacitor c={c_mid:.6e}\n")
        f.write(f"Xpre_mid (VDD PRE_B BL_mid BLB_mid) precharge "
                f"m={N_MID_COLS}\n")
        f.write(f"M_mid_acc (BL_mid WL0 mid_Q VSS) NMOS_VTL "
                f"w=135n l=50n m={N_MID_COLS}\n")
        f.write(f"C_mid_Q (mid_Q 0) capacitor c={c_q:.6e}\n")
        f.write(f"R_mid_rst (mid_Q 0) resistor r={r_rst:.6e}\n\n")

        # Column decoder + mux (16:1 per bit)
        f.write("// --- Column Mux (16:1) ---\n")
        f.write("Xcol_dec (VDD VSS VDD CA2 CA1 CA0 "
                "CS0 CS1 CS2 CS3 CS4 CS5 CS6 CS7) decoder_3to8\n")
        for bit in range(DATA_W):
            bl = "BL_n" if bit == 0 else ("BL_f" if bit == 7 else "BL_mid")
            blb = "BLB_n" if bit == 0 else ("BLB_f" if bit == 7
                                              else "BLB_mid")
            bl8_pairs = " ".join(f"{bl} {blb}" for _ in range(8))
            f.write(f"Xmux8_{bit} (VDD VSS CS0 CS1 CS2 CS3 CS4 CS5 "
                    f"CS6 CS7 {bl8_pairs} BL_m8_{bit} BLB_m8_{bit}) "
                    f"col_mux8\n")
            f.write(f"Xmux2_{bit} (VDD VSS CA3 BL_m8_{bit} BLB_m8_{bit} "
                    f"BL_m8_{bit} BLB_m8_{bit} BL_sel{bit} "
                    f"BLB_sel{bit}) col_mux2\n")
        f.write("\n")

        # Precharge + SA + write driver per bit
        f.write("// --- Peripherals (8 bits) ---\n")
        for bit in range(DATA_W):
            bl = "BL_n" if bit == 0 else ("BL_f" if bit == 7 else "BL_mid")
            blb = "BLB_n" if bit == 0 else ("BLB_f" if bit == 7
                                              else "BLB_mid")
            f.write(f"Xpre_{bit} (VDD PRE_B {bl} {blb}) precharge\n")
            f.write(f"Xsa_{bit} (VDD VSS SA_EN "
                    f"BL_sel{bit} BLB_sel{bit}) sense_amp\n")
        f.write("\n")

        # GDL wire: subarray output → bank PE
        # Model as pi-RC on each data bit's output path
        f.write("// --- Global Data Lines (subarray → bank PE) ---\n")
        f.write(f"// GDL length: {GDL_LENGTH_UM:.1f} µm, "
                f"R={R_GDL:.1f} Ω, C={C_GDL*1e15:.2f} fF per wire\n")
        for bit in range(DATA_W):
            c_h = C_GDL / 2
            f.write(f"C_gdl{bit}_a (BL_sel{bit} 0) capacitor "
                    f"c={c_h:.6e}\n")
            f.write(f"R_gdl{bit} (BL_sel{bit} DOUT_PE{bit}) resistor "
                    f"r={R_GDL:.6e}\n")
            f.write(f"C_gdl{bit}_b (DOUT_PE{bit} 0) capacitor "
                    f"c={c_h:.6e}\n")
        f.write("\n")

        # Output DFFs (capture at PE input — models walker latch energy)
        f.write("// --- Walker Latch (captures read data at PE) ---\n")
        f.write("Xinv_clk (VDD VSS CLK CLK_FALL) inv\n")
        for bit in range(DATA_W):
            f.write(f"Xdff_pe{bit} (VDD VSS CLK_FALL "
                    f"DOUT_PE{bit} WALKER{bit}) dff\n")
        f.write("\n")

        # Input DFFs for address
        f.write("// --- Address Registers ---\n")
        for i in range(6):
            f.write(f"Xdff_ra{i} (VDD VSS CLK EXT_RA{i} RA{i}) dff\n")
        for i in range(4):
            f.write(f"Xdff_ca{i} (VDD VSS CLK EXT_CA{i} CA{i}) dff\n")
        f.write("\n")

        # ICs
        f.write("ic Q_TL=0 QB_TL=1.1 Q_TR=0 QB_TR=1.1 "
                "Q_BL=0 QB_BL=1.1 Q_BR=0 QB_BR=1.1 mid_Q=0\n\n")

        # === Clock ===
        f.write("V_CLK (CLK 0) vsource type=pulse val0=0 val1=1.1 "
                "period=4n delay=2n rise=0.01n fall=0.01n width=1.9n\n\n")

        # === Address Stimuli ===
        # 8 sequential reads: row 0, 1, 2, ..., 7
        # Column fixed at word 0 (CA=0000)
        # Timing: reads at cycles 2-9 (after settle + idle)
        # CLK edges at 2,6,10,14,18,22,26,30,34 ns
        # Cycle 0 (0-4ns): settle
        # Cycle 1 (4-8ns): idle
        # Cycles 2-9 (8-40ns): 8 sequential reads

        f.write("// --- Address: 8 sequential row reads ---\n")
        f.write("// RA changes each cycle: row 0,1,2,...,7\n")
        f.write("// CA fixed at 0\n\n")

        # RA[2:0] cycles through 0-7 (binary counter)
        # RA[5:3] = 0 (group 0)
        for i in range(3, 6):
            f.write(f"V_RA{i} (EXT_RA{i} 0) vsource dc=0\n")

        # RA[2:0] = row number (0-7), changes before each CLK edge
        # Row 0 at cycle 2 (edge at 10ns), row 1 at cycle 3 (edge 14ns), etc.
        for bit in range(3):
            wave_pts = ["0 0"]
            for row in range(MAC_ELEMENTS):
                bit_val = (row >> bit) & 1
                v = 1.1 if bit_val else 0
                t_trans = 8 + 4 * row + 1.4  # transition 1.4ns into cycle
                wave_pts.append(f"{t_trans}n {v}")
                if row < MAC_ELEMENTS - 1:
                    t_hold = 8 + 4 * row + 3.9
                    wave_pts.append(f"{t_hold}n {v}")
            f.write(f"V_RA{bit} (EXT_RA{bit} 0) vsource type=pwl "
                    f"wave=[{' '.join(wave_pts)}]\n")

        f.write("\n")

        # CA fixed at 0
        for i in range(4):
            f.write(f"V_CA{i} (EXT_CA{i} 0) vsource dc=0\n")
        f.write("\n")


def generate_ocean(filepath):
    """Generate Ocean script for bank-level PIM energy measurement."""

    # 10 cycles: settle + idle + 8 reads = 40ns
    sim_stop = 40

    with open(filepath, 'w') as f:
        f.write(f";; Bank-Level PIM MAC: {MAC_ELEMENTS} sequential reads\n")
        f.write(f";; Expected: Y = {EXPECTED}\n\n")

        f.write("simulator( 'spectre )\n")
        f.write('design( "netlist" )\n')
        f.write('resultsDir( "./results" )\n\n')

        f.write(f"analysis( 'tran ?start 0 ?stop {sim_stop}n "
                f"?step 0.01n )\n\n")

        f.write('save( \'i "V0:p" )\n')
        f.write('save( \'v "CLK" "PRE_B" "WL_EN" "SA_EN" '
                '"BL_n" "BLB_n" )\n')
        for bit in range(DATA_W):
            f.write(f'save( \'v "WALKER{bit}" "DOUT_PE{bit}" )\n')
        f.write('save( \'v "RA0" "RA1" "RA2" "WL0" "WL1" '
                '"WL2" "WL3" "WL4" "WL5" "WL6" "WL7" )\n')
        f.write("run()\n\n")

        f.write("selectResults('tran)\n\n")

        # Energy per cycle
        f.write('i_vdd = abs(i("V0:p"))\n')
        f.write("p_vdd = 1.1 * i_vdd\n\n")

        f.write("E_idle = integ(clip(p_vdd 4n 8n))\n\n")

        # 8 read cycles
        f.write(";; Energy per read cycle\n")
        for k in range(MAC_ELEMENTS):
            t_start = 8 + 4 * k
            t_end = t_start + 4
            f.write(f"E_read{k} = integ(clip(p_vdd {t_start}n {t_end}n))\n")

        f.write("\n;; Total read energy\n")
        e_sum = " + ".join(f"E_read{k}" for k in range(MAC_ELEMENTS))
        f.write(f"E_reads_total = {e_sum}\n")
        f.write("E_reads_net = E_reads_total - 8 * E_idle\n\n")

        # Walker data at end of each read
        f.write(";; Walker data after each read (bit 0)\n")
        for k in range(MAC_ELEMENTS):
            t_sense = 8 + 4 * k + 3.5  # late in the cycle
            f.write(f'W0_r{k} = value(v("WALKER0") {t_sense}n)\n')

        f.write("\n;; Results\n")
        f.write('printf("###E_IDLE=%g\\n" E_idle)\n')
        f.write('printf("###E_READS_TOTAL=%g\\n" E_reads_total)\n')
        f.write('printf("###E_READS_NET=%g\\n" E_reads_net)\n')
        for k in range(MAC_ELEMENTS):
            f.write(f'printf("###E_READ{k}=%g\\n" E_read{k})\n')
        for k in range(MAC_ELEMENTS):
            f.write(f'printf("###W0_R{k}=%g\\n" W0_r{k})\n')

        # GDL parameters for analytical section
        f.write(f'\nprintf("###GDL_R={R_GDL:.2f}\\n")\n')
        f.write(f'printf("###GDL_C={C_GDL_TOTAL*1e15:.2f}\\n")\n')

        f.write("\nexit()\n")


def main():
    out_dir = os.path.expanduser("~/test01/imc_bank")
    os.makedirs(out_dir, exist_ok=True)

    print("=" * 60)
    print("Bank-Level PIM MAC Testbench (BLIMP-style)")
    print(f"Architecture: PE with ALU + walkers at bank interface")
    print(f"Operation: {MAC_ELEMENTS} sequential SRAM reads + digital MAC")
    print(f"Weights (8-bit): {WEIGHTS_8BIT}")
    print(f"Inputs (8-bit):  {INPUTS_8BIT}")
    print(f"Expected Y = {EXPECTED}")
    print(f"GDL: {GDL_LENGTH_UM:.1f} µm, R={R_GDL:.1f} Ω, "
          f"C={C_GDL_TOTAL*1e15:.1f} fF (8 wires)")
    print(f"Simulation: {MAC_ELEMENTS} read cycles × 4ns = "
          f"{MAC_ELEMENTS*4}ns + 8ns settle/idle")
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
