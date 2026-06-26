#!/usr/bin/env python3
"""
build_mc_8t.py — Monte Carlo for 8T bit-serial MAC RBL robustness.

Same methodology as build_mc.py (6T) but for sram8t cells:
  - RWL masking instead of WL
  - RBL sensing instead of BL (single-ended)
  - Vth mismatch on RWL (models M7 access transistor variation)
  - Also adds Vth offset on the cell's internal nodes to model M8 variation
    (via a small voltage source between Q and M8 gate — approximation)

Since the 8T read buffer has M7 (RWL-gated) and M8 (Q-gated) in series,
process variation affects both transistors. The dominant effect is M7
Vth variation (directly on the read access path), while M8 variation
is modulated by Q (either VDD or 0, so small Vth shifts matter less).
For simplicity, we model Vth mismatch on the RWL path (same as 6T
models it on WL), which captures the primary variation source.

v2 fixes applied: no intermediate column access transistors, lumped cap only.
"""

import os
import random
import math

VDD = 1.1
MAC_ROWS = 8
ROWS = 64
COLS = 128

CELL_WIDTH = 0.37e-6
CELL_HEIGHT_8T = 0.88e-6

R_WL_PER_CELL = 0.38 * (CELL_WIDTH / 65e-9)
C_WL_PER_CELL = 0.13e-15
R_RBL_PER_CELL = 0.25 * (CELL_HEIGHT_8T / 70e-9)
C_RBL_PER_CELL = 0.20e-15
C_DBL_PER_ROW = 85e-15 / 64

N_WL_INTER = COLS - 2
R_WL = R_WL_PER_CELL * N_WL_INTER
C_WL_HALF = C_WL_PER_CELL * N_WL_INTER / 2.0

NON_MAC_ROWS = ROWS - MAC_ROWS
R_RBL_56 = R_RBL_PER_CELL * max(NON_MAC_ROWS - 2, 0)
C_RBL_HALF_56 = C_RBL_PER_CELL * max(NON_MAC_ROWS - 2, 0) / 2.0
C_RBL_PER_COL = C_RBL_PER_CELL * ROWS
N_MID_COLS = COLS - 2
C_RBL_MID = C_RBL_PER_COL * N_MID_COLS
C_DBL = C_DBL_PER_ROW * ROWS

NMOS_INC = '/net/hawksbill.ece.Virginia.EDU/hawkdata1/scratch/plato/app/lib/freepdk45/trunk/ncsu_basekit/models/hspice/tran_models/models_nom/NMOS_VTL.inc'
PMOS_INC = '/net/hawksbill.ece.Virginia.EDU/hawkdata1/scratch/plato/app/lib/freepdk45/trunk/ncsu_basekit/models/hspice/tran_models/models_nom/PMOS_VTL.inc'

N_MC_SAMPLES = 20
VTH_SIGMA = 0.030  # 30mV (same as 6T for fair comparison)
POPCOUNT_CONFIGS = [0, 1, 2, 3, 4, 5, 6, 7, 8]

random.seed(42)  # reproducible, same seed as 6T


def generate_mc_netlist(filepath, popcount, mc_idx, vth_offsets):
    """Generate one netlist for a specific popcount and MC sample."""
    weights = [1 if i < popcount else 0 for i in range(MAC_ROWS)]

    with open(filepath, 'w') as f:
        f.write(f"// 8T MC sample {mc_idx}, popcount={popcount}\n")
        f.write(f"// Vth offsets (mV): "
                f"{[round(v*1e3,1) for v in vth_offsets]}\n\n")

        f.write(f'include "{NMOS_INC}"\n')
        f.write(f'include "{PMOS_INC}"\n')
        f.write('include "sram_lib.inc"\n\n')

        f.write("V0 (VDD 0) vsource dc=1.1\n")
        f.write("V1 (VSS 0) vsource dc=0\n\n")

        # Self-timing (WL_EN drives RWL)
        f.write("Xctrl (VDD VSS CLK DBL PRE_B WL_EN SA_EN) sram_ctrl\n")
        f.write("Xdummy (VDD VSS WL_EN DBL) dummy_cell\n")
        f.write(f"C_DBL (DBL 0) capacitor c={C_DBL:.6e}\n\n")

        # 8 cells with Vth mismatch on RWL
        for i in range(MAC_ROWS):
            rwl_node = f"RWL_cell{i}"
            if weights[i]:
                # Active: RWL driven by WL_EN
                f.write(f"Xand_rwl{i} (VDD VSS WL_EN VDD "
                        f"RWL_drv{i}) and2\n")
            else:
                # Inactive: RWL = 0
                f.write(f"V_rwl_off{i} (RWL_drv{i} 0) vsource dc=0\n")

            # Vth offset in series with RWL
            vth = vth_offsets[i]
            f.write(f"V_vth{i} ({rwl_node} RWL_drv{i}) vsource "
                    f"dc={vth:.6f}\n")

            # 8T cell: WL=VSS (write off), RWL=RWL_cell, RBL=shared
            f.write(f"Xcell{i} (VDD VSS VSS BL_n BLB_n "
                    f"{rwl_node} RBL_n Q{i} QB{i}) sram8t\n")

        f.write("\n")

        # RWL pi-RC (only for active cells)
        for i in range(MAC_ROWS):
            if weights[i]:
                f.write(f"C_rwl{i}_L (RWL_drv{i} 0) capacitor "
                        f"c={C_WL_HALF:.6e}\n")
                f.write(f"R_rwl{i} (RWL_drv{i} RWL_drv{i}_far) resistor "
                        f"r={R_WL:.6e}\n")
                f.write(f"C_rwl{i}_R (RWL_drv{i}_far 0) capacitor "
                        f"c={C_WL_HALF:.6e}\n")

        # RBL loading (non-MAC rows)
        if R_RBL_56 > 0:
            f.write(f"\nC_rbl_nT (RBL_n 0) capacitor "
                    f"c={C_RBL_HALF_56:.6e}\n")
            f.write(f"R_rbl_n (RBL_n RBL_n_bot) resistor "
                    f"r={R_RBL_56:.6e}\n")
            f.write(f"C_rbl_nB (RBL_n_bot 0) capacitor "
                    f"c={C_RBL_HALF_56:.6e}\n")

        # Intermediate columns (lumped cap only, v2 fix)
        f.write(f"\nC_rbl_mid (RBL_mid 0) capacitor c={C_RBL_MID:.6e}\n")
        f.write(f"Xpre_rbl_mid (VDD PRE_B RBL_mid) precharge_se "
                f"m={N_MID_COLS}\n")

        # Precharge on measured RBL
        f.write("\nXpre_rbl (VDD PRE_B RBL_n) precharge_se\n")

        # BL precharge (write path, always precharged)
        f.write("Xpre_bl (VDD PRE_B BL_n BLB_n) precharge\n")

        # ICs
        ic_parts = []
        for i in range(MAC_ROWS):
            if weights[i]:
                ic_parts.append(f"Q{i}=1.1 QB{i}=0")
            else:
                ic_parts.append(f"Q{i}=0 QB{i}=1.1")
        f.write(f"\nic {' '.join(ic_parts)}\n")

        f.write("\nV_CLK (CLK 0) vsource type=pulse val0=0 val1=1.1 "
                "period=4n delay=2n rise=0.01n fall=0.01n width=1.9n\n")


def generate_mc_ocean(filepath, popcount, mc_idx):
    with open(filepath, 'w') as f:
        f.write(f";; 8T MC sample {mc_idx}, popcount={popcount}\n")
        f.write("simulator( 'spectre )\n")
        f.write('design( "netlist" )\n')
        f.write('resultsDir( "./results" )\n\n')
        f.write("analysis( 'tran ?start 0 ?stop 12n ?step 0.01n )\n\n")
        f.write('save( \'v "RBL_n" "WL_EN" )\n')
        f.write("run()\n")
        f.write("selectResults('tran)\n\n")
        f.write('rbl_val = value(v("RBL_n") 10.5n)\n')
        f.write(f'printf("###MC,{popcount},{mc_idx},%g\\n" rbl_val)\n')
        f.write("exit()\n")


def main():
    base_dir = os.path.expanduser("~/test01/mc_8t")
    os.makedirs(base_dir, exist_ok=True)

    print("=" * 60)
    print("8T Monte Carlo: RBL Robustness Under Process Variation")
    print(f"Cell: sram8t (RWL+RBL read path)")
    print(f"Vth sigma: {VTH_SIGMA*1e3:.0f} mV")
    print(f"MC samples: {N_MC_SAMPLES}")
    print(f"Popcount levels: {POPCOUNT_CONFIGS}")
    print(f"Total simulations: {len(POPCOUNT_CONFIGS) * N_MC_SAMPLES}")
    print("=" * 60)

    for pc in POPCOUNT_CONFIGS:
        for mc in range(N_MC_SAMPLES):
            vth_offsets = [random.gauss(0, VTH_SIGMA)
                          for _ in range(MAC_ROWS)]

            run_dir = os.path.join(base_dir, f"pc{pc}_mc{mc}")
            os.makedirs(run_dir, exist_ok=True)

            generate_mc_netlist(
                os.path.join(run_dir, "netlist"), pc, mc, vth_offsets)
            generate_mc_ocean(
                os.path.join(run_dir, "sim.ocn"), pc, mc)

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

            lib_src = os.path.abspath(
                os.path.expanduser("~/test01/sram_lib.inc"))
            lib_dst = os.path.join(run_dir, "sram_lib.inc")
            if os.path.islink(lib_dst):
                os.unlink(lib_dst)
            if not os.path.exists(lib_dst):
                os.symlink(lib_src, lib_dst)

    # Batch runner
    run_script = os.path.join(base_dir, "run_mc.sh")
    with open(run_script, 'w') as f:
        f.write("#!/bin/bash\n")
        f.write("source ~/localVLSIsource 2>/dev/null\n\n")
        f.write(f"RESULTS={base_dir}/mc_8t_results.csv\n")
        f.write('echo "popcount,mc_idx,rbl_voltage" > $RESULTS\n\n')

        total = len(POPCOUNT_CONFIGS) * N_MC_SAMPLES
        f.write(f"echo 'Running {total} 8T MC samples...'\n")
        f.write("count=0\n\n")

        for pc in POPCOUNT_CONFIGS:
            for mc in range(N_MC_SAMPLES):
                run_dir = f"pc{pc}_mc{mc}"
                f.write(f'count=$((count+1))\n')
                f.write(f'echo -ne "\\r[$count/{total}] {run_dir}"\n')
                f.write(f'cd {base_dir}/{run_dir}\n')
                f.write(f'timeout 60 ocean -nograph -log sim.log '
                        f'-replay sim.ocn 2>/dev/null\n')
                f.write(f'val=$(grep "\\\\o ###MC" sim.log 2>/dev/null '
                        f'| sed "s/.*###MC,//" | tr -d " \\t\\r")\n')
                f.write(f'[ -n "$val" ] && echo "$val" >> $RESULTS\n')
                f.write(f'cd {base_dir}\n\n')

        f.write('echo\necho "Done! Results: $RESULTS"\n')

    os.chmod(run_script, 0o755)
    print(f"\nGenerated {len(POPCOUNT_CONFIGS) * N_MC_SAMPLES} MC directories")
    print(f"Run: cd {base_dir} && bash run_mc.sh")


if __name__ == "__main__":
    main()
