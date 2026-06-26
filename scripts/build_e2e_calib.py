#!/usr/bin/env python3
"""
build_e2e_calib.py — ADC calibration for 6T bit-serial E2E model.

Runs 9 simulations (PC=0 through PC=8) using the SAME circuit as
build_e2e_bs_6t.py (including switchable BL cap). Each sim activates
a known number of weight=1 cells and measures the BL voltage.

Output: calibrated BL levels and VREF midpoints for the 3-bit ADC.
"""

import os

VDD = 1.1
MAC_ROWS = 8
CLK_PERIOD = 4

# Same circuit parameters as build_e2e_bs_6t.py
CELL_WIDTH = 0.37e-6
CELL_HEIGHT = 0.65e-6
R_WL_PER_CELL = 0.38 * (CELL_WIDTH / 65e-9)
C_WL_PER_CELL = 0.13e-15
R_BL_PER_CELL = 0.25 * (CELL_HEIGHT / 70e-9)
C_BL_PER_CELL = 0.18e-15
ROWS = 64
COLS = 128
N_WL_INTER = COLS - 2
R_WL = R_WL_PER_CELL * N_WL_INTER
C_WL_HALF = C_WL_PER_CELL * N_WL_INTER / 2.0
NON_MAC_ROWS = ROWS - MAC_ROWS - 1
R_BL = R_BL_PER_CELL * max(NON_MAC_ROWS - 2, 0)
C_BL_HALF = C_BL_PER_CELL * max(NON_MAC_ROWS - 2, 0) / 2.0
C_BL_PER_COL = C_BL_PER_CELL * ROWS
N_MID_COLS = COLS - 2
C_MID_TOTAL = C_BL_PER_COL * N_MID_COLS
C_DBL = 170e-15

NMOS_INC = '/net/hawksbill.ece.Virginia.EDU/hawkdata1/scratch/plato/app/lib/freepdk45/trunk/ncsu_basekit/models/hspice/tran_models/models_nom/NMOS_VTL.inc'
PMOS_INC = '/net/hawksbill.ece.Virginia.EDU/hawkdata1/scratch/plato/app/lib/freepdk45/trunk/ncsu_basekit/models/hspice/tran_models/models_nom/PMOS_VTL.inc'


def generate_calib_netlist(filepath, popcount):
    """Generate a netlist that writes `popcount` weight=1 cells,
    then runs 1 MACC cycle with all X_bit=1 (to activate all weight=1 cells).
    Measures BL_n at sense time."""

    # First `popcount` cells have weight=1, rest weight=0
    weights = [1 if i < popcount else 0 for i in range(MAC_ROWS)]
    store_vals = [1 - w for w in weights]  # inverted storage

    with open(filepath, 'w') as f:
        f.write(f"// ADC Calibration: popcount={popcount}\n")
        f.write(f"// Weights (logical): {weights}\n")
        f.write(f"// Store (inverted): {store_vals}\n\n")

        f.write(f'include "{NMOS_INC}"\n')
        f.write(f'include "{PMOS_INC}"\n')
        f.write('include "sram_lib.inc"\n\n')

        f.write("V0 (VDD 0) vsource dc=1.1\n")
        f.write("V1 (VSS 0) vsource dc=0\n\n")

        # Mode decoder
        f.write("Xmode (VDD VSS MODE1 MODE0 IDLE READ WRITE MACC) mode_dec\n")
        f.write("Xinv_idle (VDD VSS IDLE ACTIVE) inv\n")
        f.write("Xand_clkg (VDD VSS CLK ACTIVE CLK_G) and2\n\n")

        # Self-timing
        f.write("Xctrl (VDD VSS CLK_G DBL PRE_B WL_EN_RAW SA_EN) sram_ctrl\n")
        f.write("Xdummy (VDD VSS WL_EN_RAW DBL) dummy_cell\n")
        f.write(f"C_DBL (DBL 0) capacitor c={C_DBL:.6e}\n\n")

        # MACC WL pulse (same RC edge detector as E2E)
        f.write("R_mwl_dly (CLK_G CLK_G_RC) resistor r=4000\n")
        f.write("C_mwl_dly (CLK_G_RC 0) capacitor c=1.000000e-13\n")
        f.write("Xinv_rc1 (VDD VSS CLK_G_RC CLK_G_RC_INV) inv\n")
        f.write("Xinv_rc2 (VDD VSS CLK_G_RC_INV CLK_G_DEL) inv\n")
        f.write("Xinv_del (VDD VSS CLK_G_DEL CLK_G_DEL_B) inv\n")
        f.write("Xand_mpulse (VDD VSS CLK_G CLK_G_DEL_B MACC_WL_RAW) and2\n")
        f.write("Xbuf_mwl (VDD VSS MACC_WL_RAW MACC_WL_PULSE) clk_buf\n")
        f.write("Xand_mwlen (VDD VSS MACC_WL_PULSE MACC MACC_WL_EN) and2\n\n")

        # WL_EN merge
        f.write("Xinv_macc_g (VDD VSS MACC MACC_B) inv\n")
        f.write("Xand_wl_wr (VDD VSS WL_EN_RAW MACC_B WL_EN_WR) and2\n")
        f.write("Xor_wl_n (VDD VSS WL_EN_WR MACC_WL_EN WL_EN_N) nor2\n")
        f.write("Xor_wl_i (VDD VSS WL_EN_N WL_EN) inv\n\n")

        # Address DFFs
        for i in range(6):
            f.write(f"Xdff_ra{i} (VDD VSS CLK EXT_RA{i} RA{i}) dff\n")
        f.write("\n")

        # Row decoder
        f.write("Xdec_hi (VDD VSS WL_EN RA5 RA4 RA3 "
                "GRP0 GRP1 GRP2 GRP3 GRP4 GRP5 GRP6 GRP7) decoder_3to8\n")
        f.write("Xdec_lo (VDD VSS VDD RA2 RA1 RA0 "
                "SUB0 SUB1 SUB2 SUB3 SUB4 SUB5 SUB6 SUB7) decoder_3to8\n")
        for r in range(ROWS):
            grp, sub = r // 8, r % 8
            f.write(f"Xwl_and{r} (VDD VSS GRP{grp} SUB{sub} WL{r}) and2\n")
        f.write("\n")

        # WL masking + merge for MAC rows
        for i in range(MAC_ROWS):
            f.write(f"Xand_mx{i} (VDD VSS MACC_WL_PULSE X_bit{i} "
                    f"WL_mac{i}) and2\n")
            f.write(f"Xor_wl{i}n (VDD VSS WL{i} WL_mac{i} WLF{i}_n) nor2\n")
            f.write(f"Xor_wl{i}i (VDD VSS WLF{i}_n WLF{i}) inv\n")
        f.write("\n")

        # 8 cells
        for i in range(MAC_ROWS):
            f.write(f"Xcell{i} (VDD VSS WLF{i} BL_n BLB_n "
                    f"Q{i} QB{i}) sram6t\n")
        f.write("\n")

        # WL Pi-RC
        f.write(f"C_wl_L (WLF0 0) capacitor c={C_WL_HALF:.6e}\n")
        f.write(f"R_wl (WLF0 WLF0_far) resistor r={R_WL:.6e}\n")
        f.write(f"C_wl_R (WLF0_far 0) capacitor c={C_WL_HALF:.6e}\n\n")

        # BL loading — same switchable cap as E2E
        f.write("Xtg_blcap (VDD VSS MACC BL_n BL_n BL_cap BL_cap) tg_pair m=10\n")
        f.write("C_bl_extra (BL_cap 0) capacitor c=3.000000e-12\n")
        f.write("Xtg_blbcap (VDD VSS MACC BLB_n BLB_n BLB_cap BLB_cap) tg_pair m=10\n")
        f.write("C_blb_extra (BLB_cap 0) capacitor c=3.000000e-12\n")
        if R_BL > 0:
            f.write(f"C_bl_nT (BL_n 0) capacitor c={C_BL_HALF:.6e}\n")
            f.write(f"R_bl_n (BL_n BL_n_bot) resistor r={R_BL:.6e}\n")
            f.write(f"C_bl_nB (BL_n_bot 0) capacitor c={C_BL_HALF:.6e}\n")
            f.write(f"C_blb_nT (BLB_n 0) capacitor c={C_BL_HALF:.6e}\n")
            f.write(f"R_blb_n (BLB_n BLB_n_bot) resistor r={R_BL:.6e}\n")
            f.write(f"C_blb_nB (BLB_n_bot 0) capacitor c={C_BL_HALF:.6e}\n")
        f.write(f"C_bl_mid (BL_mid 0) capacitor c={C_MID_TOTAL:.6e}\n")
        f.write(f"C_blb_mid (BLB_mid 0) capacitor c={C_MID_TOTAL:.6e}\n")
        f.write(f"Xpre_mid (VDD PRE_B BL_mid BLB_mid) precharge m={N_MID_COLS}\n\n")

        # Precharge with MACC bypass (same as E2E)
        f.write("Xpre_m1 (VDD VSS CLK_G PRE_M1) inv\n")
        f.write("Xpre_m2 (VDD VSS PRE_M1 PRE_B_MACC) inv\n")
        f.write("Xmux_preb (VDD VSS PRE_B_MACC PRE_B MACC PRE_B_FINAL) mux2\n")
        f.write("Xpre_n (VDD PRE_B_FINAL BL_n BLB_n) precharge\n")
        f.write("Xwr_0 (VSS WRITE DIN0 DINB0 BL_n BLB_n) write_driver\n\n")

        # Write-back mux + DINB driver
        f.write("Xmux_wb (VDD VSS VSS EXT_DIN0 VSS DIN0) mux2\n")
        f.write("Xinv_d0a (VDD VSS DIN0 DIN0_b1) inv\n")
        f.write("Xinv_d0b (VDD VSS DIN0_b1 DIN0_b2) inv\n")
        f.write("M_dinb_n (DINB0 DIN0_b2 VSS VSS) NMOS_VTL w=720n l=50n m=1\n")
        f.write("M_dinb_p (DINB0 DIN0_b2 VDD VDD) PMOS_VTL w=360n l=50n m=1\n\n")

        # ICs
        f.write("ic BL_cap=1.1 BLB_cap=1.1\n")
        for i in range(MAC_ROWS):
            f.write(f"ic Q{i}=1.1 QB{i}=0\n")
        f.write("\n")

        # Clock
        f.write(f"V_CLK (CLK 0) vsource type=pulse val0=0 val1=1.1 "
                f"period={CLK_PERIOD}n delay=2n rise=0.01n fall=0.01n "
                f"width={CLK_PERIOD/2 - 0.1}n\n\n")

        # Timeline: settle(0-1), write(2-9), idle(10), MACC(11-12), idle(13)
        # MODE1: WRITE(2-9), MACC(11-12)
        f.write("V_M1 (MODE1 0) vsource type=pwl wave=["
                "0 0 9.4n 0 9.5n 1.1 "   # WRITE on at cycle 2
                "41.4n 1.1 41.5n 0 "      # WRITE off at cycle 10
                "45.4n 0 45.5n 1.1 "      # MACC on at cycle 11
                "53.4n 1.1 53.5n 0"       # MACC off at cycle 13
                "]\n")
        # MODE0: MACC(11-12)
        f.write("V_M0 (MODE0 0) vsource type=pwl wave=["
                "0 0 45.4n 0 45.5n 1.1 "
                "53.4n 1.1 53.5n 0"
                "]\n\n")

        # Address: rows 0-7 during write cycles
        for bit in range(6):
            pts = ["0 0"]
            for row in range(MAC_ROWS):
                t = 8 + 4 * row + 1.4
                bv = (row >> bit) & 1
                v = 1.1 if bv else 0
                pts.append(f"{t}n {v}")
            pts.append(f"41.4n 0")
            f.write(f"V_RA{bit} (EXT_RA{bit} 0) vsource type=pwl "
                    f"wave=[{' '.join(pts)}]\n")
        f.write("\n")

        # DIN: write inverted weights
        din_pts = ["0 0"]
        for row in range(MAC_ROWS):
            t = 8 + 4 * row + 1.4
            v = 1.1 if store_vals[row] else 0
            din_pts.append(f"{t}n {v}")
        din_pts.append("41.4n 0")
        f.write(f"V_DIN0 (EXT_DIN0 0) vsource type=pwl "
                f"wave=[{' '.join(din_pts)}]\n\n")

        # X_bit: all 1 during MACC (to activate all weight=1 cells)
        for i in range(MAC_ROWS):
            f.write(f"V_xb{i} (X_bit{i} 0) vsource type=pwl wave=["
                    f"0 0 49.4n 0 49.5n 1.1 53.4n 1.1 53.5n 0]\n")
        f.write("\n")


def generate_calib_ocean(filepath, popcount):
    with open(filepath, 'w') as f:
        f.write(f";; ADC Calibration: PC={popcount}\n")
        f.write("simulator( 'spectre )\n")
        f.write('design( "netlist" )\n')
        f.write('resultsDir( "./results" )\n\n')
        f.write("analysis( 'tran ?start 0 ?stop 56n ?step 0.005n )\n\n")
        f.write('save( \'v "BL_n" "BLB_n" "CLK_G" "MACC" "WL_EN" )\n')
        f.write("run()\n")
        f.write("selectResults('tran)\n\n")
        # Sample BL at 2.5ns into the MACC data cycle (cycle 12 = 50ns)
        f.write('bl_val = value(v("BL_n") 50.5n)\n')
        f.write(f'printf("###CALIB,{popcount},%g\\n" bl_val)\n')
        f.write("exit()\n")


def main():
    base_dir = os.path.expanduser("~/test01/e2e_calib")
    os.makedirs(base_dir, exist_ok=True)

    print("=" * 60)
    print("ADC Calibration Sweep (6T E2E with switchable BL cap)")
    print(f"Popcounts: 0-{MAC_ROWS}")
    print("=" * 60)

    for pc in range(MAC_ROWS + 1):
        run_dir = os.path.join(base_dir, f"pc{pc}")
        os.makedirs(run_dir, exist_ok=True)

        generate_calib_netlist(os.path.join(run_dir, "netlist"), pc)
        generate_calib_ocean(os.path.join(run_dir, "sim.ocn"), pc)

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
    run_script = os.path.join(base_dir, "run_calib.sh")
    with open(run_script, 'w') as f:
        f.write("#!/bin/bash\nsource ~/localVLSIsource 2>/dev/null\n\n")
        for pc in range(MAC_ROWS + 1):
            f.write(f'cd {base_dir}/pc{pc} && '
                    f'ocean -nograph -log sim.log -replay sim.ocn 2>/dev/null && '
                    f'grep "###CALIB" sim.log | sed "s/.*###CALIB,//" && '
                    f'cd {base_dir}\n')
    os.chmod(run_script, 0o755)

    print(f"\nGenerated {MAC_ROWS + 1} calibration directories")
    print(f"Run: cd {base_dir} && bash run_calib.sh")


if __name__ == "__main__":
    main()
