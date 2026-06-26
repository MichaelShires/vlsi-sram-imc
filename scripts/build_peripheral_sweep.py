#!/usr/bin/env python3
"""
build_peripheral_sweep.py — Sense amp + precharge sizing sweep.

Sweeps SA NMOS/PMOS width and precharge PMOS width to find
optimal resolution speed vs energy tradeoff. Uses transient analysis
on a single-column testbench (1 cell + precharge + SA + BL cap).
"""

import os

VDD = 1.1
ROWS = 64
C_BL_PER_CELL = 0.18e-15
C_BL_TOTAL = C_BL_PER_CELL * ROWS  # 11.52 fF
C_CELL = 1.0e-15

NMOS_INC = '/net/hawksbill.ece.Virginia.EDU/hawkdata1/scratch/plato/app/lib/freepdk45/trunk/ncsu_basekit/models/hspice/tran_models/models_nom/NMOS_VTL.inc'
PMOS_INC = '/net/hawksbill.ece.Virginia.EDU/hawkdata1/scratch/plato/app/lib/freepdk45/trunk/ncsu_basekit/models/hspice/tran_models/models_nom/PMOS_VTL.inc'

# SA widths to sweep (NMOS and PMOS equal for cross-coupled latch)
SA_WIDTHS = [90, 135, 180, 270, 360, 540]  # nm

# Precharge PMOS widths to sweep
PRE_WIDTHS = [180, 270, 360, 540, 720]  # nm


def generate_netlist(filepath):
    """Single-column testbench: cell + BL cap + precharge + SA.
    Parameterized by SA width and precharge width."""

    with open(filepath, 'w') as f:
        f.write("// Peripheral Sizing Sweep: SA + Precharge\n")
        f.write(f'include "{NMOS_INC}"\n')
        f.write(f'include "{PMOS_INC}"\n\n')

        f.write("V0 (VDD 0) vsource dc=1.1\n")
        f.write("V1 (VSS 0) vsource dc=0\n\n")

        # For each (SA_width, PRE_width) combination, create a separate testbench
        for sa_w in SA_WIDTHS:
            for pre_w in PRE_WIDTHS:
                tag = f"s{sa_w}_p{pre_w}"
                sa_wn = f"{sa_w}n"
                pre_wn = f"{pre_w}n"

                f.write(f"// === SA={sa_w}nm, PRE={pre_w}nm ===\n")

                # BL and BLB with total column cap
                f.write(f"C_bl_{tag} (BL_{tag} 0) capacitor "
                        f"c={C_BL_TOTAL:.6e}\n")
                f.write(f"C_blb_{tag} (BLB_{tag} 0) capacitor "
                        f"c={C_BL_TOTAL:.6e}\n")

                # 6T cell (stores Q=0, QB=VDD)
                f.write(f"M_pd1_{tag} (Q_{tag} QB_{tag} VSS VSS) "
                        f"NMOS_VTL w=180n l=50n\n")
                f.write(f"M_pd2_{tag} (QB_{tag} Q_{tag} VSS VSS) "
                        f"NMOS_VTL w=180n l=50n\n")
                f.write(f"M_pu1_{tag} (Q_{tag} QB_{tag} VDD VDD) "
                        f"PMOS_VTL w=90n l=50n\n")
                f.write(f"M_pu2_{tag} (QB_{tag} Q_{tag} VDD VDD) "
                        f"PMOS_VTL w=90n l=50n\n")
                f.write(f"M_acc1_{tag} (BL_{tag} WL Q_{tag} VSS) "
                        f"NMOS_VTL w=135n l=50n\n")
                f.write(f"M_acc2_{tag} (BLB_{tag} WL QB_{tag} VSS) "
                        f"NMOS_VTL w=135n l=50n\n")

                # Precharge (parameterized width)
                f.write(f"M_pre1_{tag} (BL_{tag} PRE_B VDD VDD) "
                        f"PMOS_VTL w={pre_wn} l=50n\n")
                f.write(f"M_pre2_{tag} (BLB_{tag} PRE_B VDD VDD) "
                        f"PMOS_VTL w={pre_wn} l=50n\n")
                f.write(f"M_pre3_{tag} (BL_{tag} PRE_B BLB_{tag} VDD) "
                        f"PMOS_VTL w={pre_wn} l=50n\n")

                # Sense amp (parameterized width)
                f.write(f"M_sa1_{tag} (BL_{tag} BLB_{tag} TAIL_{tag} VSS) "
                        f"NMOS_VTL w={sa_wn} l=50n\n")
                f.write(f"M_sa2_{tag} (BLB_{tag} BL_{tag} TAIL_{tag} VSS) "
                        f"NMOS_VTL w={sa_wn} l=50n\n")
                f.write(f"M_sa3_{tag} (BL_{tag} BLB_{tag} VDD VDD) "
                        f"PMOS_VTL w={sa_wn} l=50n\n")
                f.write(f"M_sa4_{tag} (BLB_{tag} BL_{tag} VDD VDD) "
                        f"PMOS_VTL w={sa_wn} l=50n\n")
                f.write(f"M_sa5_{tag} (TAIL_{tag} SA_EN VSS VSS) "
                        f"NMOS_VTL w={2*sa_w}n l=50n\n")

                # IC
                f.write(f"ic Q_{tag}=0 QB_{tag}=1.1\n\n")

        # Global control signals (shared)
        f.write("// --- Control Timing (single read cycle) ---\n")
        f.write("// 0-1ns: precharge (PRE_B=0)\n")
        f.write("// 1-1.5ns: WL fires (precharge off)\n")
        f.write("// 1.5ns: SA fires\n")
        f.write("// 2ns: done\n")
        f.write("V_PRE (PRE_B 0) vsource type=pwl wave="
                "[0 0 1n 0 1.01n 1.1]\n")
        f.write("V_WL (WL 0) vsource type=pwl wave="
                "[0 0 1n 0 1.01n 1.1 2.5n 1.1 2.51n 0]\n")
        f.write("V_SA (SA_EN 0) vsource type=pwl wave="
                "[0 0 1.5n 0 1.51n 1.1]\n")


def generate_ocean(filepath):
    with open(filepath, 'w') as f:
        f.write(";; Peripheral Sizing Sweep\n\n")
        f.write("simulator( 'spectre )\n")
        f.write('design( "netlist" )\n')
        f.write('resultsDir( "./results" )\n\n')

        f.write("analysis( 'tran ?start 0 ?stop 4n ?step 0.001n )\n\n")

        f.write('save( \'i "V0:p" )\n')
        for sa_w in SA_WIDTHS:
            for pre_w in PRE_WIDTHS:
                tag = f"s{sa_w}_p{pre_w}"
                f.write(f'save( \'v "BL_{tag}" "BLB_{tag}" )\n')

        f.write("\nrun()\nselectResults('tran)\n\n")

        # For each combo: measure SA resolution time (when |BL-BLB| > 0.9V)
        # and total energy
        f.write('i_vdd = abs(i("V0:p"))\n')
        f.write('p_vdd = 1.1 * i_vdd\n')
        f.write('E_total = integ(clip(p_vdd 1n 4n))\n\n')

        # Measure BLB voltage at fixed times after SA fires (1.5ns)
        # t=2ns (500ps after SA), t=2.5ns (1ns after), t=3ns (1.5ns after)
        for sa_w in SA_WIDTHS:
            for pre_w in PRE_WIDTHS:
                tag = f"s{sa_w}_p{pre_w}"
                f.write(f'bl_2ns_{tag} = value(v("BL_{tag}") 2n)\n')
                f.write(f'blb_2ns_{tag} = value(v("BLB_{tag}") 2n)\n')
                f.write(f'bl_3ns_{tag} = value(v("BL_{tag}") 3n)\n')
                f.write(f'blb_3ns_{tag} = value(v("BLB_{tag}") 3n)\n')

        f.write("\n")

        for sa_w in SA_WIDTHS:
            for pre_w in PRE_WIDTHS:
                tag = f"s{sa_w}_p{pre_w}"
                f.write(f'printf("###PERI,{sa_w},{pre_w},%g,%g,%g,%g\\n" '
                        f'bl_2ns_{tag} blb_2ns_{tag} '
                        f'bl_3ns_{tag} blb_3ns_{tag})\n')

        f.write(f'\nprintf("###E_TOTAL=%g\\n" E_total)\n')
        f.write("exit()\n")


def main():
    out_dir = os.path.expanduser("~/test01/peri_sweep")
    os.makedirs(out_dir, exist_ok=True)

    print(f"Peripheral Sizing Sweep")
    print(f"SA widths: {SA_WIDTHS} nm")
    print(f"PRE widths: {PRE_WIDTHS} nm")
    print(f"Combinations: {len(SA_WIDTHS) * len(PRE_WIDTHS)}")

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

    print(f"Generated: {out_dir}/")


if __name__ == "__main__":
    main()
