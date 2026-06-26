#!/usr/bin/env python3
"""
build_m78_sweep.py — Sweep M7/M8 width in sram8t for optimal popcount spacing.

For each M7/M8 width, runs MC (9 popcounts × 20 samples) and measures RBL levels.
Tests: 65nm, 90nm, 120nm, 180nm (current).
"""

import os
import random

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

N_MC_SAMPLES = 5
VTH_SIGMA = 0.030
POPCOUNT_CONFIGS = [0, 1, 2, 4, 8]  # key levels only
M78_WIDTHS = [65, 90, 180]  # nm — min, mid, current

random.seed(42)


def generate_netlist(filepath, popcount, mc_idx, vth_offsets, m78_width):
    weights = [1 if i < popcount else 0 for i in range(MAC_ROWS)]

    with open(filepath, 'w') as f:
        f.write(f"// M7/M8 sweep: w={m78_width}nm, PC={popcount}, MC={mc_idx}\n\n")
        f.write(f'include "{NMOS_INC}"\n')
        f.write(f'include "{PMOS_INC}"\n')
        f.write('include "sram_lib.inc"\n\n')

        f.write("V0 (VDD 0) vsource dc=1.1\n")
        f.write("V1 (VSS 0) vsource dc=0\n\n")

        f.write("Xctrl (VDD VSS CLK DBL PRE_B WL_EN SA_EN) sram_ctrl\n")
        f.write("Xdummy (VDD VSS WL_EN DBL) dummy_cell\n")
        f.write(f"C_DBL (DBL 0) capacitor c={C_DBL:.6e}\n\n")

        # 8 cells with INLINE sram8t (custom M7/M8 width)
        for i in range(MAC_ROWS):
            rwl_node = f"RWL_cell{i}"
            if weights[i]:
                f.write(f"Xand_rwl{i} (VDD VSS WL_EN VDD RWL_drv{i}) and2\n")
            else:
                f.write(f"V_rwl_off{i} (RWL_drv{i} 0) vsource dc=0\n")

            vth = vth_offsets[i]
            f.write(f"V_vth{i} ({rwl_node} RWL_drv{i}) vsource dc={vth:.6f}\n")

            # Inline 8T cell with custom M7/M8 width
            q = f"Q{i}"
            qb = f"QB{i}"
            qint = f"QINT{i}"
            f.write(f"// Cell {i}: inline sram8t, M7/M8 w={m78_width}n\n")
            f.write(f"M1_{i} ({q} {qb} VSS VSS) NMOS_VTL w=180n l=50n m=1\n")
            f.write(f"M2_{i} ({qb} {q} VSS VSS) NMOS_VTL w=180n l=50n m=1\n")
            f.write(f"M3_{i} ({q} {qb} VDD VDD) PMOS_VTL w=90n l=50n m=1\n")
            f.write(f"M4_{i} ({qb} {q} VDD VDD) PMOS_VTL w=90n l=50n m=1\n")
            f.write(f"M5_{i} (BL_n VSS {q} VSS) NMOS_VTL w=135n l=50n m=1\n")
            f.write(f"M6_{i} (BLB_n VSS {qb} VSS) NMOS_VTL w=135n l=50n m=1\n")
            f.write(f"M8_{i} ({qint} {q} VSS VSS) NMOS_VTL w={m78_width}n l=50n m=1\n")
            f.write(f"M7_{i} (RBL_n {rwl_node} {qint} VSS) NMOS_VTL w={m78_width}n l=50n m=1\n")

        f.write("\n")

        for i in range(MAC_ROWS):
            if weights[i]:
                f.write(f"C_rwl{i}_L (RWL_drv{i} 0) capacitor c={C_WL_HALF:.6e}\n")
                f.write(f"R_rwl{i} (RWL_drv{i} RWL_drv{i}_far) resistor r={R_WL:.6e}\n")
                f.write(f"C_rwl{i}_R (RWL_drv{i}_far 0) capacitor c={C_WL_HALF:.6e}\n")

        if R_RBL_56 > 0:
            f.write(f"\nC_rbl_nT (RBL_n 0) capacitor c={C_RBL_HALF_56:.6e}\n")
            f.write(f"R_rbl_n (RBL_n RBL_n_bot) resistor r={R_RBL_56:.6e}\n")
            f.write(f"C_rbl_nB (RBL_n_bot 0) capacitor c={C_RBL_HALF_56:.6e}\n")

        f.write(f"\nC_rbl_mid (RBL_mid 0) capacitor c={C_RBL_MID:.6e}\n")
        f.write(f"Xpre_rbl_mid (VDD PRE_B RBL_mid) precharge_se m={N_MID_COLS}\n")
        f.write("\nXpre_rbl (VDD PRE_B RBL_n) precharge_se\n")
        f.write("Xpre_bl (VDD PRE_B BL_n BLB_n) precharge\n")

        ic_parts = []
        for i in range(MAC_ROWS):
            if weights[i]:
                ic_parts.append(f"Q{i}=1.1 QB{i}=0")
            else:
                ic_parts.append(f"Q{i}=0 QB{i}=1.1")
        f.write(f"\nic {' '.join(ic_parts)}\n")

        f.write("\nV_CLK (CLK 0) vsource type=pulse val0=0 val1=1.1 "
                "period=4n delay=2n rise=0.01n fall=0.01n width=1.9n\n")


def generate_ocean(filepath, popcount, mc_idx, m78_width):
    with open(filepath, 'w') as f:
        f.write(f";; M7/M8={m78_width}nm, PC={popcount}, MC={mc_idx}\n")
        f.write("simulator( 'spectre )\n")
        f.write('design( "netlist" )\n')
        f.write('resultsDir( "./results" )\n\n')
        f.write("analysis( 'tran ?start 0 ?stop 12n ?step 0.01n )\n\n")
        f.write('save( \'v "RBL_n" "WL_EN" )\n')
        f.write("run()\n")
        f.write("selectResults('tran)\n\n")
        f.write('rbl_val = value(v("RBL_n") 10.5n)\n')
        f.write(f'printf("###SWEEP,{m78_width},{popcount},{mc_idx},%g\\n" rbl_val)\n')
        f.write("exit()\n")


def main():
    base_dir = os.path.expanduser("~/test01/m78_sweep")
    os.makedirs(base_dir, exist_ok=True)

    total = len(M78_WIDTHS) * len(POPCOUNT_CONFIGS) * N_MC_SAMPLES
    print(f"M7/M8 Width Sweep: {len(M78_WIDTHS)} widths × "
          f"{len(POPCOUNT_CONFIGS)} PCs × {N_MC_SAMPLES} MC = {total} sims")

    for width in M78_WIDTHS:
        for pc in POPCOUNT_CONFIGS:
            for mc in range(N_MC_SAMPLES):
                vth_offsets = [random.gauss(0, VTH_SIGMA) for _ in range(MAC_ROWS)]

                run_dir = os.path.join(base_dir, f"w{width}_pc{pc}_mc{mc}")
                os.makedirs(run_dir, exist_ok=True)

                generate_netlist(os.path.join(run_dir, "netlist"),
                               pc, mc, vth_offsets, width)
                generate_ocean(os.path.join(run_dir, "sim.ocn"),
                              pc, mc, width)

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

                lib_src = os.path.abspath(os.path.expanduser("~/test01/sram_lib.inc"))
                lib_dst = os.path.join(run_dir, "sram_lib.inc")
                if os.path.islink(lib_dst):
                    os.unlink(lib_dst)
                if not os.path.exists(lib_dst):
                    os.symlink(lib_src, lib_dst)

    # Batch runner
    run_script = os.path.join(base_dir, "run_sweep.sh")
    with open(run_script, 'w') as f:
        f.write("#!/bin/bash\nsource ~/localVLSIsource 2>/dev/null\n\n")
        f.write(f"CSV={base_dir}/m78_results.csv\n")
        f.write('echo "width,popcount,mc_idx,rbl_voltage" > $CSV\n\n')
        f.write(f"echo 'Running {total} sims...'\ncount=0\n\n")
        for width in M78_WIDTHS:
            for pc in POPCOUNT_CONFIGS:
                for mc in range(N_MC_SAMPLES):
                    d = f"w{width}_pc{pc}_mc{mc}"
                    f.write(f'count=$((count+1))\n')
                    f.write(f'echo -ne "\\r[$count/{total}] {d}      "\n')
                    f.write(f'cd {base_dir}/{d}\n')
                    f.write(f'timeout 60 ocean -nograph -log sim.log '
                            f'-replay sim.ocn 2>/dev/null\n')
                    f.write(f'val=$(grep "\\\\o ###SWEEP" sim.log 2>/dev/null '
                            f'| sed "s/.*###SWEEP,//" | tr -d " \\t\\r")\n')
                    f.write(f'[ -n "$val" ] && echo "$val" >> $CSV\n')
                    f.write(f'cd {base_dir}\n\n')
        f.write('echo\necho "Done! Results: $CSV"\n')
    os.chmod(run_script, 0o755)

    print(f"Generated {total} directories")
    print(f"Run: cd {base_dir} && bash run_sweep.sh")


if __name__ == "__main__":
    main()
