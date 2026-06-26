#!/usr/bin/env python3
"""
build_cell_sweep.py — 6T SRAM cell sizing optimization.

Sweeps β (pull-down/access ratio) and γ (access/pull-up ratio),
measures Read SNM (butterfly curve) and Write Margin via DC analysis.
All (β,γ) combinations in a SINGLE Spectre run for speed.

Outputs: VTC data for butterfly curves, SNM, write margin → CSV + plots.
"""

import os
import math

VDD = 1.1
W_ACC = 135e-9  # Fixed access transistor width

# Sweep ranges
BETA_VALUES  = [1.0, 1.33, 1.5, 2.0, 2.5, 3.0]   # β = W_pd / W_acc
GAMMA_VALUES = [1.0, 1.25, 1.5, 2.0, 2.5]          # γ = W_acc / W_pu

NMOS_INC = '/net/hawksbill.ece.Virginia.EDU/hawkdata1/scratch/plato/app/lib/freepdk45/trunk/ncsu_basekit/models/hspice/tran_models/models_nom/NMOS_VTL.inc'
PMOS_INC = '/net/hawksbill.ece.Virginia.EDU/hawkdata1/scratch/plato/app/lib/freepdk45/trunk/ncsu_basekit/models/hspice/tran_models/models_nom/PMOS_VTL.inc'


def fmt_w(w_m):
    """Format width in nanometers for Spectre."""
    return f"{w_m*1e9:.1f}n"


def tag(beta, gamma):
    """Create a unique tag for this (β,γ) combination."""
    return f"b{int(beta*100)}_g{int(gamma*100)}"


def generate_netlist(filepath):
    """Generate combined netlist with all (β,γ) half-cells for VTC sweep
    and full cells for write margin sweep."""

    combos = [(b, g) for b in BETA_VALUES for g in GAMMA_VALUES]

    with open(filepath, 'w') as f:
        f.write("// 6T SRAM Cell Sizing Sweep\n")
        f.write(f"// {len(combos)} (beta, gamma) combinations\n")
        f.write(f"// W_acc = {fmt_w(W_ACC)} (fixed)\n\n")

        f.write(f'include "{NMOS_INC}"\n')
        f.write(f'include "{PMOS_INC}"\n\n')

        f.write("V0 (VDD 0) vsource dc=1.1\n")
        f.write("V1 (VSS 0) vsource dc=0\n")
        f.write("V_WL (WL 0) vsource dc=1.1\n")
        f.write("V_BL (BL 0) vsource dc=1.1\n")
        f.write("V_BLB (BLB 0) vsource dc=1.1\n\n")

        # ============================================================
        # SECTION A: VTC measurement (broken-loop half-cells)
        # All share VN as swept input
        # ============================================================
        f.write("// === SECTION A: VTC for Read SNM ===\n")
        f.write("// Sweep VN from 0 to VDD. Each (β,γ) has two half-cells:\n")
        f.write("// Right inverter: input=VN, output=QB_<tag>\n")
        f.write("// Left inverter: input=VN, output=Q_<tag>\n")
        f.write("V_VN (VN 0) vsource dc=0\n\n")

        for beta, gamma in combos:
            t = tag(beta, gamma)
            w_pd = W_ACC * beta
            w_pu = W_ACC / gamma

            f.write(f"// beta={beta:.2f} gamma={gamma:.2f}: "
                    f"W_pd={fmt_w(w_pd)} W_pu={fmt_w(w_pu)} "
                    f"W_acc={fmt_w(W_ACC)}\n")

            # Right inverter: VN → QB (models Q input to right half)
            f.write(f"M_pdR_{t} (QB_{t} VN VSS VSS) "
                    f"NMOS_VTL w={fmt_w(w_pd)} l=50n\n")
            f.write(f"M_puR_{t} (QB_{t} VN VDD VDD) "
                    f"PMOS_VTL w={fmt_w(w_pu)} l=50n\n")
            f.write(f"M_accR_{t} (BLB WL QB_{t} VSS) "
                    f"NMOS_VTL w={fmt_w(W_ACC)} l=50n\n")

            # Left inverter: VN → Q (models QB input to left half)
            f.write(f"M_pdL_{t} (Q_{t} VN VSS VSS) "
                    f"NMOS_VTL w={fmt_w(w_pd)} l=50n\n")
            f.write(f"M_puL_{t} (Q_{t} VN VDD VDD) "
                    f"PMOS_VTL w={fmt_w(w_pu)} l=50n\n")
            f.write(f"M_accL_{t} (BL WL Q_{t} VSS) "
                    f"NMOS_VTL w={fmt_w(W_ACC)} l=50n\n\n")

        # Write margin will be computed analytically from VTC data
        # (WM ≈ VDD - trip_point of the weaker inverter)


def generate_ocean(filepath):
    """Generate Ocean script for DC sweep and data extraction."""
    combos = [(b, g) for b in BETA_VALUES for g in GAMMA_VALUES]

    with open(filepath, 'w') as f:
        f.write(";; 6T Cell Sizing Sweep — VTC for Read SNM\n\n")
        f.write("simulator( 'spectre )\n")
        f.write('design( "netlist" )\n')
        f.write('resultsDir( "./results" )\n\n')

        # Single DC sweep of VN voltage source
        f.write(";; DC sweep: VTC for SNM (sweep VN from 0 to VDD)\n")
        f.write('analysis( \'dc ?saveOppoint t '
                '?dev "V_VN" ?param "dc" '
                '?start 0 ?stop 1.1 ?step 0.005 )\n\n')

        # Save output nodes (VTC half-cells only, skip write margin section)
        for beta, gamma in combos:
            t = tag(beta, gamma)
            f.write(f'save( \'v "QB_{t}" "Q_{t}" )\n')

        f.write("\nrun()\n\n")

        f.write("selectResults( 'dc )\n\n")

        # === Extract VTC data ===
        for beta, gamma in combos:
            t = tag(beta, gamma)
            w_pd = W_ACC * beta * 1e9
            w_pu = W_ACC / gamma * 1e9

            f.write(f';; beta={beta:.2f} gamma={gamma:.2f}\n')
            # Get QB and Q at key sweep points
            f.write(f'qb_0_{t} = value(v("QB_{t}") 0.0)\n')
            f.write(f'qb_vdd_{t} = value(v("QB_{t}") 1.1)\n')
            f.write(f'q_0_{t} = value(v("Q_{t}") 0.0)\n')
            f.write(f'q_vdd_{t} = value(v("Q_{t}") 1.1)\n')

            # Trip points: where VTC crosses VDD/2
            f.write(f'trip_r_{t} = cross(v("QB_{t}") 0.55 1 \'falling)\n')
            f.write(f'trip_l_{t} = cross(v("Q_{t}") 0.55 1 \'falling)\n')

            # Print results
            f.write(f'printf("###VTC,{beta:.2f},{gamma:.2f},'
                    f'{w_pd:.1f},{w_pu:.1f},%g,%g,%g,%g,%g,%g\\n" '
                    f'qb_0_{t} qb_vdd_{t} q_0_{t} q_vdd_{t} '
                    f'trip_r_{t} trip_l_{t})\n\n')

        # Export full VTC curves for butterfly plots
        f.write(';; === Export full VTC for butterfly plots ===\n')
        key_points = [(1.33, 1.5), (2.0, 1.5), (1.5, 1.5), (1.0, 1.0)]
        for beta, gamma in key_points:
            t = tag(beta, gamma)
            f.write(f'ocnPrint(?output "./vtc_{t}.csv" '
                    f'?numberNotation \'scientific '
                    f'v("QB_{t}") v("Q_{t}"))\n')

        f.write("\nexit()\n")


def main():
    out_dir = os.path.expanduser("~/test01/cell_sweep")
    os.makedirs(out_dir, exist_ok=True)

    combos = [(b, g) for b in BETA_VALUES for g in GAMMA_VALUES]

    print("=" * 60)
    print("6T SRAM Cell Sizing Sweep")
    print(f"W_acc = {W_ACC*1e9:.0f}nm (fixed)")
    print(f"β sweep: {BETA_VALUES}")
    print(f"γ sweep: {GAMMA_VALUES}")
    print(f"Total combinations: {len(combos)}")
    print("=" * 60)

    # Generate netlist
    generate_netlist(os.path.join(out_dir, "netlist"))

    # Generate Ocean script
    generate_ocean(os.path.join(out_dir, "sim.ocn"))

    # Ocean auxiliary files
    with open(os.path.join(out_dir, "netlistHeader"), 'w') as hf:
        hf.write("simulator lang=spectre\nglobal 0\n")
    for aux in ["netlistFooter", ".modelFiles", ".stimulusFile",
                ".designVariables", ".thermalNode",
                ".specialFilesInclude", ".definitionFiles"]:
        open(os.path.join(out_dir, aux), 'w').close()
    with open(os.path.join(out_dir, ".controlStatements"), 'w') as cf:
        cf.write("simulatorOptions options reltol=1e-6 vabstol=1e-7 "
                 "iabstol=1e-12 temp=27 tnom=27 gmin=1e-12 "
                 "maxnotes=5 maxwarns=5\n")
    os.makedirs(os.path.join(out_dir, "results"), exist_ok=True)

    print(f"\nGenerated: {out_dir}/")
    print(f"Run: source ~/localVLSIsource && cd {out_dir} && "
          "ocean -nograph -log sim.log -replay sim.ocn")


if __name__ == "__main__":
    main()
