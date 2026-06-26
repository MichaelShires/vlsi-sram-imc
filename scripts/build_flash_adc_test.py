#!/usr/bin/env python3
"""
build_flash_adc_test.py — Flash ADC verification testbench.

Tests the 4-bit flash ADC (8 comparators + therm2bin encoder)
by presenting 9 known BL voltage levels (popcount 0 through 8)
and verifying the binary output matches.

Reference voltages from MC characterization midpoints.
Timing: 9 cycles, each presents a different BL voltage.
"""

import os

VDD = 1.1
MAC_ROWS = 8

# BL voltage levels from MC simulation (mean values)
# These represent the BL after multi-WL activation with different popcounts
BL_LEVELS = {
    0: 1.1004,   # no cells discharge
    1: 1.0345,   # 1 cell
    2: 0.9790,   # 2 cells
    3: 0.9655,   # 3 cells
    4: 0.9612,   # 4 cells
    5: 0.9589,   # 5 cells
    6: 0.9575,   # 6 cells
    7: 0.9564,   # 7 cells
    8: 0.9557,   # 8 cells
}

# Reference voltages: midpoint between adjacent BL levels
VREFS = []
for k in range(MAC_ROWS):
    mid = (BL_LEVELS[k] + BL_LEVELS[k + 1]) / 2.0
    VREFS.append(mid)
# VREF[0] = midpoint(PC=0, PC=1), ..., VREF[7] = midpoint(PC=7, PC=8)

NMOS_INC = '/net/hawksbill.ece.Virginia.EDU/hawkdata1/scratch/plato/app/lib/freepdk45/trunk/ncsu_basekit/models/hspice/tran_models/models_nom/NMOS_VTL.inc'
PMOS_INC = '/net/hawksbill.ece.Virginia.EDU/hawkdata1/scratch/plato/app/lib/freepdk45/trunk/ncsu_basekit/models/hspice/tran_models/models_nom/PMOS_VTL.inc'


def generate_netlist(filepath):
    """Generate flash ADC testbench.

    Presents 9 BL voltage levels sequentially (one per cycle).
    The flash ADC samples, compares, and outputs 4-bit binary.
    """

    with open(filepath, 'w') as f:
        f.write("// Flash ADC Verification Testbench\n")
        f.write(f"// 8 comparators + therm2bin encoder\n")
        f.write(f"// Tests popcount levels 0-8\n\n")

        f.write(f'include "{NMOS_INC}"\n')
        f.write(f'include "{PMOS_INC}"\n')
        f.write('include "sram_lib.inc"\n\n')

        f.write("V0 (VDD 0) vsource dc=1.1\n")
        f.write("V1 (VSS 0) vsource dc=0\n\n")

        # === Reference Voltage Sources ===
        f.write("// --- Reference Voltages (from MC characterization) ---\n")
        for k in range(MAC_ROWS):
            f.write(f"V_ref{k} (VREF{k} 0) vsource dc={VREFS[k]:.6f}\n")
        f.write("\n")

        # === 8 Level-Shifted Comparators ===
        f.write("// --- 8 Level-Shifted OTA Comparators ---\n")
        f.write("// Source follower shifts BL/VREF down by ~VTH for OTA headroom\n")
        for k in range(MAC_ROWS):
            f.write(f"Xcomp{k} (VDD VSS COMP_EN BL_test VREF{k} "
                    f"T{k}) ls_comp\n")
        f.write("\n")

        # === Thermometer-to-Binary Encoder ===
        f.write("// --- Thermometer to Binary Encoder ---\n")
        f.write("Xenc (VDD VSS T0 T1 T2 T3 T4 T5 T6 T7 "
                "B3 B2 B1 B0) therm2bin\n\n")

        # === BL Test Stimulus ===
        # Present 9 BL levels, one per 4ns cycle
        # Cycle 0: settle, Cycles 1-9: PC=0 through PC=8
        f.write("// --- BL Voltage Stimulus (9 levels, one per cycle) ---\n")

        wave_pts = ["0 1.1"]  # start at VDD
        for pc in range(9):
            t_start = 4 + 4 * pc  # cycles 1-9
            t_trans = t_start + 0.5
            bl_v = BL_LEVELS[pc]
            wave_pts.append(f"{t_trans}n {bl_v:.6f}")
            if pc < 8:
                t_hold = t_start + 3.5
                wave_pts.append(f"{t_hold}n {bl_v:.6f}")

        f.write(f"V_BL (BL_test 0) vsource type=pwl "
                f"wave=[{' '.join(wave_pts)}]\n\n")

        # === Control Timing ===
        # Each cycle: SAMPLE high for first 1.5ns, then COMP_EN for 1.5ns
        # CLK period = 4ns
        f.write("// --- Control Timing ---\n")
        f.write("// BL transitions at t_cycle + 0.5ns\n")
        f.write("// COMP_EN fires 1ns after BL settles, stays high 2ns\n")
        f.write("// Reset transistors pull latch to VDD when COMP_EN=0\n")
        f.write("V_COMP (COMP_EN 0) vsource type=pulse val0=0 val1=1.1 "
                "period=4n delay=5.5n rise=0.01n fall=0.01n width=2.0n\n")


def generate_ocean(filepath):
    """Ocean script to verify ADC output for each popcount level."""
    sim_stop = 4 + 4 * 9 + 2  # settle + 9 levels + margin = 42ns

    with open(filepath, 'w') as f:
        f.write(";; Flash ADC Verification\n\n")
        f.write("simulator( 'spectre )\n")
        f.write('design( "netlist" )\n')
        f.write('resultsDir( "./results" )\n\n')

        f.write(f"analysis( 'tran ?start 0 ?stop {sim_stop}n "
                f"?step 0.005n )\n\n")

        f.write('save( \'i "V0:p" )\n')
        f.write('save( \'v "BL_test" "COMP_EN" )\n')
        for k in range(MAC_ROWS):
            f.write(f'save( \'v "T{k}" )\n')
        f.write('save( \'v "B3" "B2" "B1" "B0" )\n')
        f.write("run()\n\n")

        f.write("selectResults('tran)\n\n")

        # Measure binary output at end of each COMP_EN pulse
        # COMP_EN fires at delay=5.9n, width=1.5n → falls at 7.4n
        # Sample output at 7.2n into each cycle
        f.write(";; === ADC Output per Popcount Level ===\n")
        for pc in range(9):
            t_read = 4 + 4 * pc + 3.2  # 3.2ns into each cycle
            f.write(f'b3_pc{pc} = value(v("B3") {t_read}n)\n')
            f.write(f'b2_pc{pc} = value(v("B2") {t_read}n)\n')
            f.write(f'b1_pc{pc} = value(v("B1") {t_read}n)\n')
            f.write(f'b0_pc{pc} = value(v("B0") {t_read}n)\n')

        f.write("\n;; === Results ===\n")
        for pc in range(9):
            f.write(f'printf("###ADC_PC{pc}=%g,%g,%g,%g\\n" '
                    f'b3_pc{pc} b2_pc{pc} b1_pc{pc} b0_pc{pc})\n')

        # Energy
        f.write('\ni_vdd = abs(i("V0:p"))\n')
        f.write("p_vdd = 1.1 * i_vdd\n")
        # Energy per conversion (one cycle: 4ns)
        f.write("E_conv = integ(clip(p_vdd 4n 8n))\n")
        f.write('printf("###E_CONV=%g\\n" E_conv)\n')

        f.write("\nexit()\n")


def main():
    out_dir = os.path.expanduser("~/test01/flash_adc_test")
    os.makedirs(out_dir, exist_ok=True)

    print("=" * 60)
    print("Flash ADC Testbench Generator")
    print(f"8 comparators + therm2bin encoder")
    print(f"Reference voltages (mV):")
    for k in range(MAC_ROWS):
        print(f"  VREF[{k}] = {VREFS[k]*1e3:.1f} mV "
              f"(between PC={k} @ {BL_LEVELS[k]*1e3:.1f} and "
              f"PC={k+1} @ {BL_LEVELS[k+1]*1e3:.1f})")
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

    # Symlink sram_lib.inc (points to updated version with comparator+therm2bin)
    lib_src = os.path.abspath(os.path.expanduser("~/test01/sram_lib.inc"))
    lib_dst = os.path.join(out_dir, "sram_lib.inc")
    if os.path.islink(lib_dst):
        os.unlink(lib_dst)
    if not os.path.exists(lib_dst):
        os.symlink(lib_src, lib_dst)

    print(f"\nGenerated: {out_dir}/")


if __name__ == "__main__":
    main()
