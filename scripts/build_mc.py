#!/usr/bin/env python3
"""
build_mc.py — Monte Carlo simulation for bit-serial MAC BL robustness.

Tests whether BL voltage levels for different popcounts remain
distinguishable under process variation (Vth mismatch).

Approach: For each popcount (0-8), run N Monte Carlo iterations with
Spectre's built-in statistical analysis. Measure BL voltage distribution.
If the distributions for adjacent popcounts don't overlap, the ADC works.

Since FreePDK45 models don't include statistical parameters, we model
Vth mismatch manually by adding small voltage sources in series with
each cell's gate, drawn from a Gaussian distribution.

We generate M separate netlists (one per MC sample), each with slightly
different Vth offsets, run them all, and collect BL statistics.
"""

import os
import random
import math

VDD = 1.1
MAC_ROWS = 8
ROWS = 64
COLS = 128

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

# MC parameters
N_MC_SAMPLES = 20        # Monte Carlo iterations per popcount
VTH_SIGMA = 0.030       # 30mV sigma for Vth mismatch (typical for 45nm)

# Key popcount levels (adjacent levels are the hardest to distinguish)
POPCOUNT_CONFIGS = [0, 1, 2, 3, 4, 5, 6, 7, 8]

random.seed(42)  # reproducible


def generate_mc_netlist(filepath, popcount, mc_idx, vth_offsets):
    """Generate one netlist for a specific popcount and MC sample.

    vth_offsets: list of 8 Vth offset voltages (one per cell).
    Modeled as voltage sources in series with the WL at each cell.
    """
    # Weight pattern: first `popcount` cells store 1, rest store 0
    weights = [1 if i < popcount else 0 for i in range(MAC_ROWS)]
    # All active WLs fire (simulating all X[i]=1 for bit k)
    # So WL mask = weights (all 1-weight cells fire)

    with open(filepath, 'w') as f:
        f.write(f"// MC sample {mc_idx}, popcount={popcount}\n")
        f.write(f"// Vth offsets (mV): {[round(v*1e3,1) for v in vth_offsets]}\n\n")

        f.write(f'include "{NMOS_INC}"\n')
        f.write(f'include "{PMOS_INC}"\n')
        f.write('include "sram_lib.inc"\n\n')

        f.write("V0 (VDD 0) vsource dc=1.1\n")
        f.write("V1 (VSS 0) vsource dc=0\n\n")

        # Self-timing
        f.write("Xctrl (VDD VSS CLK DBL PRE_B WL_EN SA_EN) sram_ctrl\n")
        f.write("Xdummy (VDD VSS WL_EN DBL) dummy_cell\n")
        f.write(f"C_DBL (DBL 0) capacitor c={C_DBL:.6e}\n\n")

        # 8 cells with Vth mismatch modeled as WL offset
        for i in range(MAC_ROWS):
            # WL with Vth offset: WL_cell[i] = WL_drv[i] + vth_offset[i]
            wl_node = f"WL_cell{i}"
            if weights[i]:
                # Active cell: WL driven by WL_EN (through AND gate)
                f.write(f"Xand_wl{i} (VDD VSS WL_EN VDD WL_drv{i}) and2\n")
            else:
                # Inactive cell: WL = 0
                f.write(f"V_wl_off{i} (WL_drv{i} 0) vsource dc=0\n")

            # Vth offset source in series with WL
            vth = vth_offsets[i]
            f.write(f"V_vth{i} ({wl_node} WL_drv{i}) vsource dc={vth:.6f}\n")

            # Cell
            f.write(f"Xcell{i} (VDD VSS {wl_node} BL_n BLB_n "
                    f"Q{i} QB{i}) sram6t\n")

        f.write("\n")

        # WL pi-RC (only for active cells)
        for i in range(MAC_ROWS):
            if weights[i]:
                f.write(f"C_wl{i}_L (WL_drv{i} 0) capacitor "
                        f"c={C_WL_HALF:.6e}\n")
                f.write(f"R_wl{i} (WL_drv{i} WL_drv{i}_far) resistor "
                        f"r={R_WL:.6e}\n")
                f.write(f"C_wl{i}_R (WL_drv{i}_far 0) capacitor "
                        f"c={C_WL_HALF:.6e}\n")

        # BL loading
        if R_BL_56 > 0:
            f.write(f"\nC_bl_nT (BL_n 0) capacitor c={C_BL_HALF_56:.6e}\n")
            f.write(f"R_bl_n (BL_n BL_n_bot) resistor r={R_BL_56:.6e}\n")
            f.write(f"C_bl_nB (BL_n_bot 0) capacitor "
                    f"c={C_BL_HALF_56:.6e}\n")
            f.write(f"C_blb_nT (BLB_n 0) capacitor "
                    f"c={C_BL_HALF_56:.6e}\n")
            f.write(f"R_blb_n (BLB_n BLB_n_bot) resistor "
                    f"r={R_BL_56:.6e}\n")
            f.write(f"C_blb_nB (BLB_n_bot 0) capacitor "
                    f"c={C_BL_HALF_56:.6e}\n")

        # Intermediate columns (simplified for MC speed)
        f.write(f"\nC_bl_mid (BL_mid 0) capacitor c={C_MID_TOTAL:.6e}\n")
        f.write(f"Xpre_mid (VDD PRE_B BL_mid BLB_mid) precharge "
                f"m={N_MID_COLS}\n")

        # Precharge
        f.write("\nXpre_n (VDD PRE_B BL_n BLB_n) precharge\n")

        # ICs
        ic_parts = []
        for i in range(MAC_ROWS):
            if weights[i]:
                ic_parts.append(f"Q{i}=1.1 QB{i}=0")
            else:
                ic_parts.append(f"Q{i}=0 QB{i}=1.1")
        f.write(f"\nic {' '.join(ic_parts)}\n")

        # Clock (just 3 cycles: settle, idle, read)
        f.write("\nV_CLK (CLK 0) vsource type=pulse val0=0 val1=1.1 "
                "period=4n delay=2n rise=0.01n fall=0.01n width=1.9n\n")


def generate_mc_ocean(filepath, popcount, mc_idx):
    """Ocean script for one MC sample: measure BL at sense time."""
    with open(filepath, 'w') as f:
        f.write(f";; MC sample {mc_idx}, popcount={popcount}\n")
        f.write("simulator( 'spectre )\n")
        f.write('design( "netlist" )\n')
        f.write('resultsDir( "./results" )\n\n')
        f.write("analysis( 'tran ?start 0 ?stop 12n ?step 0.01n )\n\n")
        f.write('save( \'v "BL_n" "BLB_n" "WL_EN" )\n')
        f.write("run()\n")
        f.write("selectResults('tran)\n\n")
        # Sample BLB — BLB encodes the correct popcount
        # (weight=1 cells discharge BLB through M6→QB=0)
        f.write('blb_val = value(v("BLB_n") 10.5n)\n')
        f.write(f'printf("###MC,{popcount},{mc_idx},%g\\n" blb_val)\n')
        f.write("exit()\n")


def main():
    base_dir = os.path.expanduser("~/test01/mc_sweep")
    os.makedirs(base_dir, exist_ok=True)

    print("=" * 60)
    print("Monte Carlo: BL Robustness Under Process Variation")
    print(f"Vth sigma: {VTH_SIGMA*1e3:.0f} mV")
    print(f"MC samples: {N_MC_SAMPLES}")
    print(f"Popcount levels: {POPCOUNT_CONFIGS}")
    print(f"Total simulations: {len(POPCOUNT_CONFIGS) * N_MC_SAMPLES}")
    print("=" * 60)

    # Generate all netlists and ocean scripts
    for pc in POPCOUNT_CONFIGS:
        for mc in range(N_MC_SAMPLES):
            # Random Vth offsets for this sample
            vth_offsets = [random.gauss(0, VTH_SIGMA) for _ in range(MAC_ROWS)]

            run_dir = os.path.join(base_dir, f"pc{pc}_mc{mc}")
            os.makedirs(run_dir, exist_ok=True)

            generate_mc_netlist(
                os.path.join(run_dir, "netlist"), pc, mc, vth_offsets)
            generate_mc_ocean(
                os.path.join(run_dir, "sim.ocn"), pc, mc)

            # Aux files
            with open(os.path.join(run_dir, "netlistHeader"), 'w') as hf:
                hf.write("simulator lang=spectre\nglobal 0\n")
            for aux in ["netlistFooter", ".modelFiles", ".stimulusFile",
                        ".designVariables", ".thermalNode",
                        ".specialFilesInclude", ".definitionFiles"]:
                open(os.path.join(run_dir, aux), 'w').close()
            with open(os.path.join(run_dir, ".controlStatements"), 'w') as cf:
                cf.write("simulatorOptions options reltol=1e-3 vabstol=1e-6 "
                         "iabstol=1e-12 temp=27 tnom=27 gmin=1e-12\n")
            os.makedirs(os.path.join(run_dir, "results"), exist_ok=True)

            # Symlink
            lib_src = os.path.abspath(
                os.path.expanduser("~/test01/sram_lib.inc"))
            lib_dst = os.path.join(run_dir, "sram_lib.inc")
            if os.path.islink(lib_dst):
                os.unlink(lib_dst)
            if not os.path.exists(lib_dst):
                os.symlink(lib_src, lib_dst)

    # Generate batch run script
    run_script = os.path.join(base_dir, "run_mc.sh")
    with open(run_script, 'w') as f:
        f.write("#!/bin/bash\n")
        f.write("# Monte Carlo batch runner\n")
        f.write("source ~/localVLSIsource 2>/dev/null\n\n")
        f.write(f"RESULTS={base_dir}/mc_results.csv\n")
        f.write('echo "popcount,mc_idx,bl_voltage" > $RESULTS\n\n')

        total = len(POPCOUNT_CONFIGS) * N_MC_SAMPLES
        f.write(f"echo 'Running {total} MC samples...'\n")
        f.write("count=0\n\n")

        for pc in POPCOUNT_CONFIGS:
            for mc in range(N_MC_SAMPLES):
                run_dir = f"pc{pc}_mc{mc}"
                f.write(f'count=$((count+1))\n')
                f.write(f'echo -ne "\\r[$count/{total}] {run_dir}"\n')
                f.write(f'cd {base_dir}/{run_dir}\n')
                f.write(f'timeout 60 ocean -nograph -log sim.log '
                        f'-replay sim.ocn 2>/dev/null\n')
                f.write(f'bl=$(grep "\\\\o ###MC" sim.log 2>/dev/null '
                        f'| sed "s/.*###MC,//" | tr -d " \\t\\r")\n')
                f.write(f'[ -n "$bl" ] && echo "$bl" >> $RESULTS\n')
                f.write(f'cd {base_dir}\n\n')

        f.write('echo\necho "Done! Results: $RESULTS"\n')

    os.chmod(run_script, 0o755)
    print(f"\nGenerated {len(POPCOUNT_CONFIGS) * N_MC_SAMPLES} MC directories")
    print(f"Run: cd {base_dir} && bash run_mc.sh")


if __name__ == "__main__":
    main()
