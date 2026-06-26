#!/usr/bin/env python3
"""
build_clk_sweep.py — Minimum clock period test for optimized 8T bit-serial.

Tests PC=4 (mid-range) at clock periods: 1.5, 2.0, 2.5, 3.0, 4.0 ns.
Checks: does RBL reach the correct level (~0.974V at 4ns baseline)?
Also runs PC=0 to verify precharge recovery.
"""

import os

M78_WIDTH = 65
RBL_CAP = 500e-15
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
N_MID_COLS = COLS - 2
C_RBL_MID = C_RBL_PER_CELL * ROWS * N_MID_COLS
C_DBL = C_DBL_PER_ROW * ROWS

NMOS_INC = '/net/hawksbill.ece.Virginia.EDU/hawkdata1/scratch/plato/app/lib/freepdk45/trunk/ncsu_basekit/models/hspice/tran_models/models_nom/NMOS_VTL.inc'
PMOS_INC = '/net/hawksbill.ece.Virginia.EDU/hawkdata1/scratch/plato/app/lib/freepdk45/trunk/ncsu_basekit/models/hspice/tran_models/models_nom/PMOS_VTL.inc'

CLK_PERIODS = [1.5, 2.0, 2.5, 3.0, 4.0]  # ns
TEST_PCS = [0, 4]  # PC=0 (precharge check) and PC=4 (mid-range)


def generate(filepath, popcount, clk_ns):
    weights = [1 if i < popcount else 0 for i in range(MAC_ROWS)]
    clk_high = clk_ns / 2 - 0.05

    with open(filepath, 'w') as f:
        f.write(f"// Clock sweep: CLK={clk_ns}ns, PC={popcount}\n\n")
        f.write(f'include "{NMOS_INC}"\n')
        f.write(f'include "{PMOS_INC}"\n')
        f.write('include "sram_lib.inc"\n\n')
        f.write("V0 (VDD 0) vsource dc=1.1\n")
        f.write("V1 (VSS 0) vsource dc=0\n\n")
        f.write("Xctrl (VDD VSS CLK DBL PRE_B WL_EN SA_EN) sram_ctrl\n")
        f.write("Xdummy (VDD VSS WL_EN DBL) dummy_cell\n")
        f.write(f"C_DBL (DBL 0) capacitor c={C_DBL:.6e}\n\n")

        for i in range(MAC_ROWS):
            rwl = f"RWL{i}"
            if weights[i]:
                f.write(f"Xand_rwl{i} (VDD VSS WL_EN VDD {rwl}) and2\n")
            else:
                f.write(f"V_rwl_off{i} ({rwl} 0) vsource dc=0\n")

            q, qb, qint = f"Q{i}", f"QB{i}", f"QINT{i}"
            f.write(f"M1_{i} ({q} {qb} VSS VSS) NMOS_VTL w=180n l=50n m=1\n")
            f.write(f"M2_{i} ({qb} {q} VSS VSS) NMOS_VTL w=180n l=50n m=1\n")
            f.write(f"M3_{i} ({q} {qb} VDD VDD) PMOS_VTL w=90n l=50n m=1\n")
            f.write(f"M4_{i} ({qb} {q} VDD VDD) PMOS_VTL w=90n l=50n m=1\n")
            f.write(f"M5_{i} (BL_n VSS {q} VSS) NMOS_VTL w=135n l=50n m=1\n")
            f.write(f"M6_{i} (BLB_n VSS {qb} VSS) NMOS_VTL w=135n l=50n m=1\n")
            f.write(f"M8_{i} ({qint} {q} VSS VSS) NMOS_VTL w={M78_WIDTH}n l=50n m=1\n")
            f.write(f"M7_{i} (RBL_n {rwl} {qint} VSS) NMOS_VTL w={M78_WIDTH}n l=50n m=1\n")
        f.write("\n")

        for i in range(MAC_ROWS):
            if weights[i]:
                f.write(f"C_rwl{i}_L (RWL{i} 0) capacitor c={C_WL_HALF:.6e}\n")
                f.write(f"R_rwl{i} (RWL{i} RWL{i}_far) resistor r={R_WL:.6e}\n")
                f.write(f"C_rwl{i}_R (RWL{i}_far 0) capacitor c={C_WL_HALF:.6e}\n")

        f.write(f"\nC_rbl_add (RBL_n 0) capacitor c={RBL_CAP:.6e}\n")
        if R_RBL_56 > 0:
            f.write(f"C_rbl_nT (RBL_n 0) capacitor c={C_RBL_HALF_56:.6e}\n")
            f.write(f"R_rbl_n (RBL_n RBL_n_bot) resistor r={R_RBL_56:.6e}\n")
            f.write(f"C_rbl_nB (RBL_n_bot 0) capacitor c={C_RBL_HALF_56:.6e}\n")

        f.write(f"C_rbl_mid (RBL_mid 0) capacitor c={C_RBL_MID:.6e}\n")
        f.write(f"Xpre_rbl_mid (VDD PRE_B RBL_mid) precharge_se m={N_MID_COLS}\n")
        f.write("\nXpre_rbl (VDD PRE_B RBL_n) precharge_se m=2\n")
        f.write("Xpre_bl (VDD PRE_B BL_n BLB_n) precharge\n")

        ic_parts = []
        for i in range(MAC_ROWS):
            if weights[i]:
                ic_parts.append(f"Q{i}=1.1 QB{i}=0")
            else:
                ic_parts.append(f"Q{i}=0 QB{i}=1.1")
        f.write(f"\nic {' '.join(ic_parts)}\n")

        # 3 cycles: settle, idle, read — sample on cycle 3
        f.write(f"\nV_CLK (CLK 0) vsource type=pulse val0=0 val1=1.1 "
                f"period={clk_ns}n delay={clk_ns/2}n rise=0.01n fall=0.01n "
                f"width={clk_high}n\n")


def generate_ocean(filepath, popcount, clk_ns):
    # Sample at 2.5 cycles into cycle 3
    t_sample = 2 * clk_ns + clk_ns * 0.625  # 62.5% into the evaluate window
    sim_stop = 4 * clk_ns

    with open(filepath, 'w') as f:
        f.write(f";; CLK={clk_ns}ns, PC={popcount}\n")
        f.write("simulator( 'spectre )\n")
        f.write('design( "netlist" )\n')
        f.write('resultsDir( "./results" )\n\n')
        f.write(f"analysis( 'tran ?start 0 ?stop {sim_stop}n ?step 0.005n )\n\n")
        f.write('save( \'v "RBL_n" "WL_EN" "PRE_B" )\n')
        f.write("run()\n")
        f.write("selectResults('tran)\n\n")
        f.write(f'rbl_val = value(v("RBL_n") {t_sample}n)\n')
        f.write(f'printf("###CLK,{clk_ns},{popcount},%g\\n" rbl_val)\n')
        f.write("exit()\n")


def main():
    base_dir = os.path.expanduser("~/test01/clk_sweep")
    os.makedirs(base_dir, exist_ok=True)

    total = len(CLK_PERIODS) * len(TEST_PCS)
    print(f"Clock sweep: {len(CLK_PERIODS)} periods × {len(TEST_PCS)} PCs = {total} sims")

    for clk in CLK_PERIODS:
        for pc in TEST_PCS:
            tag = f"clk{clk}_pc{pc}"
            d = os.path.join(base_dir, tag)
            os.makedirs(d, exist_ok=True)
            generate(os.path.join(d, "netlist"), pc, clk)
            generate_ocean(os.path.join(d, "sim.ocn"), pc, clk)

            with open(os.path.join(d, "netlistHeader"), 'w') as hf:
                hf.write("simulator lang=spectre\nglobal 0\n")
            for aux in ["netlistFooter", ".modelFiles", ".stimulusFile",
                        ".designVariables", ".thermalNode",
                        ".specialFilesInclude", ".definitionFiles"]:
                open(os.path.join(d, aux), 'w').close()
            with open(os.path.join(d, ".controlStatements"), 'w') as cf:
                cf.write("simulatorOptions options reltol=1e-3 vabstol=1e-6 "
                         "iabstol=1e-12 temp=27 tnom=27 gmin=1e-12\n")
            os.makedirs(os.path.join(d, "results"), exist_ok=True)

            lib_src = os.path.abspath(os.path.expanduser("~/test01/sram_lib.inc"))
            lib_dst = os.path.join(d, "sram_lib.inc")
            if os.path.islink(lib_dst):
                os.unlink(lib_dst)
            if not os.path.exists(lib_dst):
                os.symlink(lib_src, lib_dst)

    run_script = os.path.join(base_dir, "run.sh")
    with open(run_script, 'w') as f:
        f.write("#!/bin/bash\nsource ~/localVLSIsource 2>/dev/null\n")
        for clk in CLK_PERIODS:
            for pc in TEST_PCS:
                tag = f"clk{clk}_pc{pc}"
                f.write(f'cd {base_dir}/{tag} && '
                        f'ocean -nograph -log sim.log -replay sim.ocn 2>/dev/null && '
                        f'grep "###CLK" sim.log | sed "s/.*###CLK,//" && '
                        f'cd {base_dir}\n')
    os.chmod(run_script, 0o755)
    print(f"Run: cd {base_dir} && bash run.sh")


if __name__ == "__main__":
    main()
