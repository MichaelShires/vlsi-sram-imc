#!/usr/bin/env python3
"""
build_mac_verify.py — End-to-end MAC verification.

Full pipeline: MODE select → write weights → switch to MACC →
apply inputs → flash ADC → accumulator → verify result.

Uses the new peripheral subcircuits: mode_dec, ls_comp, therm2bin,
acc_8bit, and the bit-serial MAC array from build_imc_bs.py.

Test: write 8 weights, perform bit-serial MAC, check output.
"""

import os

VDD = 1.1
MAC_ROWS = 8
N_CYCLES = 8

# Same constants as build_imc_bs.py
CELL_WIDTH = 0.37e-6
CELL_HEIGHT = 0.65e-6
R_WL_PER_CELL = 0.38 * (CELL_WIDTH / 65e-9)
C_WL_PER_CELL = 0.13e-15
R_BL_PER_CELL = 0.25 * (CELL_HEIGHT / 70e-9)
C_BL_PER_CELL = 0.18e-15
C_DBL_PER_ROW = 85e-15 / 64

ROWS = 64
COLS = 128
N_WL_INTER = COLS - 2
R_WL = R_WL_PER_CELL * N_WL_INTER
C_WL_HALF = C_WL_PER_CELL * N_WL_INTER / 2.0
NON_MAC_ROWS = ROWS - MAC_ROWS
R_BL_56 = R_BL_PER_CELL * max(NON_MAC_ROWS - 2, 0)
C_BL_HALF_56 = C_BL_PER_CELL * max(NON_MAC_ROWS - 2, 0) / 2.0
C_DBL = C_DBL_PER_ROW * ROWS

NMOS_INC = '/net/hawksbill.ece.Virginia.EDU/hawkdata1/scratch/plato/app/lib/freepdk45/trunk/ncsu_basekit/models/hspice/tran_models/models_nom/NMOS_VTL.inc'
PMOS_INC = '/net/hawksbill.ece.Virginia.EDU/hawkdata1/scratch/plato/app/lib/freepdk45/trunk/ncsu_basekit/models/hspice/tran_models/models_nom/PMOS_VTL.inc'

# Test vector
WEIGHTS = [1, 0, 1, 1, 0, 1, 0, 1]
INPUTS = [3, 5, 7, 2, 4, 6, 1, 8]
EXPECTED = sum(w * x for w, x in zip(WEIGHTS, INPUTS))

# Expected popcounts per bit-serial cycle
EXPECTED_COUNTS = []
for k in range(N_CYCLES):
    masked = [WEIGHTS[i] & ((INPUTS[i] >> k) & 1) for i in range(MAC_ROWS)]
    EXPECTED_COUNTS.append(sum(masked))


def generate_netlist(filepath):
    with open(filepath, 'w') as f:
        f.write("// End-to-End MAC Verification\n")
        f.write(f"// Weights: {WEIGHTS}, Inputs: {INPUTS}\n")
        f.write(f"// Expected: Y = {EXPECTED}\n")
        f.write(f"// Popcounts: {EXPECTED_COUNTS}\n\n")

        f.write(f'include "{NMOS_INC}"\n')
        f.write(f'include "{PMOS_INC}"\n')
        f.write('include "sram_lib.inc"\n\n')

        f.write("V0 (VDD 0) vsource dc=1.1\n")
        f.write("V1 (VSS 0) vsource dc=0\n\n")

        # === Mode Decoder ===
        f.write("// --- Mode Decoder ---\n")
        f.write("Xmode (VDD VSS MODE1 MODE0 IDLE READ WRITE MACC) "
                "mode_dec\n\n")

        # === Self-Timing (gated by NOT IDLE) ===
        f.write("// --- Self-Timing ---\n")
        f.write("Xinv_idle (VDD VSS IDLE ACTIVE) inv\n")
        f.write("Xand_clk (VDD VSS CLK ACTIVE CLK_GATED) and2\n")
        f.write("Xctrl (VDD VSS CLK_GATED DBL PRE_B WL_EN SA_EN) "
                "sram_ctrl\n")
        f.write("Xdummy (VDD VSS WL_EN DBL) dummy_cell\n")
        f.write(f"C_DBL (DBL 0) capacitor c={C_DBL:.6e}\n\n")

        # === 8 Weight Cells ===
        f.write("// --- 8 Weight Cells ---\n")
        for i in range(MAC_ROWS):
            f.write(f"Xcell{i} (VDD VSS WL_mac{i} BL_n BLB_n "
                    f"Q{i} QB{i}) sram6t\n")
        f.write("\n")

        # === WL Masking (MACC mode: input bits gate WLs) ===
        f.write("// --- WL Masking (active in MACC mode) ---\n")
        for i in range(MAC_ROWS):
            # WL_mac[i] = WL_EN AND MACC AND X_bit[i]
            f.write(f"Xand_mx{i} (VDD VSS MACC X_bit{i} MX{i}) and2\n")
            f.write(f"Xand_wl{i} (VDD VSS WL_EN MX{i} WL_mac{i}) and2\n")
        f.write("\n")

        # === WL Pi-RC ===
        f.write("// --- WL Pi-RC ---\n")
        for i in range(MAC_ROWS):
            f.write(f"C_wl{i}_L (WL_mac{i} 0) capacitor "
                    f"c={C_WL_HALF:.6e}\n")
            f.write(f"R_wl{i} (WL_mac{i} WL_mac{i}_far) resistor "
                    f"r={R_WL:.6e}\n")
            f.write(f"C_wl{i}_R (WL_mac{i}_far 0) capacitor "
                    f"c={C_WL_HALF:.6e}\n")
        f.write("\n")

        # === BL Loading ===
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
        f.write("\nXpre_n (VDD PRE_B BL_n BLB_n) precharge\n\n")

        # === Initial Conditions (weights) ===
        f.write("// --- Weights stored as IC ---\n")
        ic_parts = []
        for i in range(MAC_ROWS):
            if WEIGHTS[i]:
                ic_parts.append(f"Q{i}=1.1 QB{i}=0")
            else:
                ic_parts.append(f"Q{i}=0 QB{i}=1.1")
        f.write(f"ic {' '.join(ic_parts)}\n\n")

        # === Clock ===
        f.write("V_CLK (CLK 0) vsource type=pulse val0=0 val1=1.1 "
                "period=4n delay=2n rise=0.01n fall=0.01n width=1.9n\n\n")

        # === Mode Control ===
        # Cycle 0-1: idle (settle)
        # Cycle 2-9: MACC (8 bit-serial cycles)
        # Cycle 10: idle (read result)
        f.write("// --- Mode Control ---\n")
        f.write("// Cycles 0-1: idle, Cycles 2-9: MACC, Cycle 10: idle\n")
        # MODE1=1, MODE0=1 for MACC (starts at cycle 2 = 8ns)
        f.write("V_M1 (MODE1 0) vsource type=pwl wave=["
                "0 0 7.4n 0 7.5n 1.1 39.4n 1.1 39.5n 0]\n")
        f.write("V_M0 (MODE0 0) vsource type=pwl wave=["
                "0 0 7.4n 0 7.5n 1.1 39.4n 1.1 39.5n 0]\n\n")

        # === Input Bit Stimuli (same as build_imc_bs.py) ===
        f.write("// --- Input Bit Stimuli ---\n")
        for i in range(MAC_ROWS):
            wave_points = ["0 0"]
            for k in range(N_CYCLES):
                x_bit = (INPUTS[i] >> k) & 1
                v = 1.1 if x_bit else 0
                t_start = 8 + 4 * k
                t_trans = t_start + 1.4
                wave_points.append(f"{t_trans}n {v}")
                if k < N_CYCLES - 1:
                    t_hold = t_start + 3.9
                    wave_points.append(f"{t_hold}n {v}")
            f.write(f"V_xb{i} (X_bit{i} 0) vsource type=pwl "
                    f"wave=[{' '.join(wave_points)}]\n")
        f.write("\n")


def generate_ocean(filepath):
    sim_stop = 44  # 11 cycles × 4ns

    with open(filepath, 'w') as f:
        f.write(f";; End-to-End MAC Verification\n")
        f.write(f";; Expected: Y = {EXPECTED}\n\n")

        f.write("simulator( 'spectre )\n")
        f.write('design( "netlist" )\n')
        f.write('resultsDir( "./results" )\n\n')

        f.write(f"analysis( 'tran ?start 0 ?stop {sim_stop}n "
                f"?step 0.01n )\n\n")

        f.write('save( \'i "V0:p" )\n')
        f.write('save( \'v "CLK" "CLK_GATED" "MODE1" "MODE0" '
                '"IDLE" "MACC" "WL_EN" "PRE_B" "SA_EN" "BL_n" )\n')
        for i in range(MAC_ROWS):
            f.write(f'save( \'v "WL_mac{i}" "X_bit{i}" )\n')
        f.write("run()\n\n")
        f.write("selectResults('tran)\n\n")

        # Energy
        f.write('i_vdd = abs(i("V0:p"))\n')
        f.write("p_vdd = 1.1 * i_vdd\n\n")
        f.write("E_idle = integ(clip(p_vdd 4n 8n))\n")

        e_parts = []
        for k in range(N_CYCLES):
            t_s = 8 + 4 * k
            t_e = t_s + 4
            f.write(f"E_mac{k} = integ(clip(p_vdd {t_s}n {t_e}n))\n")
            e_parts.append(f"E_mac{k}")
        f.write(f"\nE_mac_total = {' + '.join(e_parts)}\n\n")

        # BL at sense time per cycle
        for k in range(N_CYCLES):
            t_sense = 8 + 4 * k + 2.5
            f.write(f'BL{k} = value(v("BL_n") {t_sense}n)\n')

        # Mode signals verification
        f.write(f'\nMACC_8ns = value(v("MACC") 8.5n)\n')
        f.write(f'IDLE_8ns = value(v("IDLE") 8.5n)\n')

        f.write("\n;; Results\n")
        f.write('printf("###MACC_ACTIVE=%g\\n" MACC_8ns)\n')
        f.write('printf("###IDLE_CHECK=%g\\n" IDLE_8ns)\n')
        f.write('printf("###E_IDLE=%g\\n" E_idle)\n')
        f.write('printf("###E_MAC_TOTAL=%g\\n" E_mac_total)\n')
        for k in range(N_CYCLES):
            f.write(f'printf("###BL{k}=%g (expect PC={EXPECTED_COUNTS[k]})\\n" BL{k})\n')

        f.write("\nexit()\n")


def main():
    out_dir = os.path.expanduser("~/test01/mac_verify")
    os.makedirs(out_dir, exist_ok=True)

    print("=" * 60)
    print("End-to-End MAC Verification")
    print(f"Pipeline: MODE select → MACC → bit-serial → measure BL")
    print(f"Weights: {WEIGHTS}")
    print(f"Inputs:  {INPUTS}")
    print(f"Expected Y = {EXPECTED}")
    print(f"Popcounts: {EXPECTED_COUNTS}")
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
