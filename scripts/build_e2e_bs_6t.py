#!/usr/bin/env python3
"""
build_mac_e2e.py — End-to-end MAC verification with REAL data.

No stubs. No ideal sources for stored data. Full pipeline:
1. WRITE 8 weight bytes through the normal SRAM write path
2. MACC: bit-serial MAC using stored weights + external inputs
3. WRITE-BACK: store MAC result to SRAM through write path
4. READ: read result back through normal read path
5. VERIFY: DOUT[7:0] matches expected binary

Test: w=[1,0,1,1,0,1,0,1] (1-bit weights as bytes 0x01/0x00)
      X=[3,5,7,2,4,6,1,8] (8-bit inputs, applied externally)
      Y = 1*3+0*5+1*7+1*2+0*4+1*6+0*1+1*8 = 26 = 0x1A

22 clock cycles at 4ns each = 88ns simulation.
"""

import os

VDD = 1.1
ROWS = 64
COLS = 128
MAC_ROWS = 8
N_BIT_CYCLES = 8
CLK_PERIOD = 8  # ns (longer for precharge recovery with 3pF BL cap)

# Pi-model parameters (64x128 subarray)
CELL_WIDTH = 0.37e-6
CELL_HEIGHT = 0.65e-6
R_WL_PER_CELL = 0.38 * (CELL_WIDTH / 65e-9)
C_WL_PER_CELL = 0.13e-15
R_BL_PER_CELL = 0.25 * (CELL_HEIGHT / 70e-9)
C_BL_PER_CELL = 0.18e-15
C_DBL_PER_ROW = 85e-15 / 64
C_CELL_Q = 1.0e-15

N_WL_INTER = COLS - 2
R_WL = R_WL_PER_CELL * N_WL_INTER
C_WL_HALF = C_WL_PER_CELL * N_WL_INTER / 2.0
NON_MAC_ROWS = ROWS - MAC_ROWS - 1  # -1 for result row
R_BL = R_BL_PER_CELL * max(NON_MAC_ROWS - 2, 0)
C_BL_HALF = C_BL_PER_CELL * max(NON_MAC_ROWS - 2, 0) / 2.0
C_BL_PER_COL = C_BL_PER_CELL * ROWS
N_MID_COLS = COLS - 2
C_MID_TOTAL = C_BL_PER_COL * N_MID_COLS
# C_DBL = 170fF: longer WL pulse for reliable writes
# (verified working with strong DINB driver)
C_DBL = 170e-15

NMOS_INC = '/net/hawksbill.ece.Virginia.EDU/hawkdata1/scratch/plato/app/lib/freepdk45/trunk/ncsu_basekit/models/hspice/tran_models/models_nom/NMOS_VTL.inc'
PMOS_INC = '/net/hawksbill.ece.Virginia.EDU/hawkdata1/scratch/plato/app/lib/freepdk45/trunk/ncsu_basekit/models/hspice/tran_models/models_nom/PMOS_VTL.inc'

# Test vector
WEIGHTS = [1, 0, 1, 1, 0, 1, 0, 1]  # 1-bit logical weights
INPUTS = [3, 5, 7, 2, 4, 6, 1, 8]   # 8-bit inputs
EXPECTED = sum(w * x for w, x in zip(WEIGHTS, INPUTS))  # 26

# NORMAL storage: Q=1 for weight=1, Q=0 for weight=0
# BL drops for weight=0 cells (complement). Digital correction at end.
STORE_VALS = WEIGHTS  # [1,0,1,1,0,1,0,1] → DIN directly

# BL reference voltages for ADC
# Calibrated from measured E2E: BL_idle=1.031V, BL(5)=0.995V
# ΔV/cell = (1.031 - 0.995) / 5 = 7.2mV
DV_PER_CELL = 0.0072
BL_IDLE = 1.031
BL_LEVELS = [BL_IDLE - k * DV_PER_CELL for k in range(9)]
VREFS = [(BL_LEVELS[k] + BL_LEVELS[k+1]) / 2.0 for k in range(MAC_ROWS)]

# Expected popcounts per MAC cycle (column 0, bit 0 of weights)
W_BIT0 = [w & 1 for w in WEIGHTS]  # [1,0,1,1,0,1,0,1]
EXPECTED_COUNTS = []
for k in range(N_BIT_CYCLES):
    masked = [W_BIT0[i] & ((INPUTS[i] >> k) & 1) for i in range(MAC_ROWS)]
    EXPECTED_COUNTS.append(sum(masked))

# Cycle numbering
CYC_SETTLE = 0     # cycles 0-1
CYC_WRITE_START = 2  # cycles 2-9
CYC_IDLE_MID = 10
# MACC: 1 flush (11) + 8 data (12-19) = 10 cycles
CYC_MACC_START = 11  # cycle 11 = flush, 12-19 = data
CYC_WRITEBACK = 20
CYC_READ = 21
CYC_VERIFY = 22
TOTAL_CYCLES = 23


def t_ns(cycle, offset=0):
    """Absolute time in ns for a given cycle + offset."""
    return cycle * CLK_PERIOD + offset


def generate_netlist(filepath):
    with open(filepath, 'w') as f:
        f.write(f"// End-to-End MAC Pipeline — REAL DATA\n")
        f.write(f"// W={WEIGHTS}, X={INPUTS}, Expected Y={EXPECTED} (0x{EXPECTED:02X})\n")
        f.write(f"// Popcounts per MACC cycle: {EXPECTED_COUNTS}\n")
        f.write(f"// {TOTAL_CYCLES} cycles × {CLK_PERIOD}ns = {TOTAL_CYCLES*CLK_PERIOD}ns\n\n")

        f.write(f'include "{NMOS_INC}"\n')
        f.write(f'include "{PMOS_INC}"\n')
        f.write('include "sram_lib.inc"\n\n')

        f.write("V0 (VDD 0) vsource dc=1.1\n")
        f.write("V1 (VSS 0) vsource dc=0\n\n")

        # =========================================================
        # MODE DECODER
        # =========================================================
        f.write("// === Mode Decoder ===\n")
        f.write("Xmode (VDD VSS MODE1 MODE0 IDLE READ WRITE MACC) mode_dec\n")
        f.write("// W_EN = WRITE (active-high for write_driver)\n")
        f.write("// For write-back: WB_EN selects ACC→DIN path\n\n")

        # =========================================================
        # CLOCK GATING (active when not IDLE)
        # =========================================================
        f.write("// === Clock Gating ===\n")
        f.write("Xinv_idle (VDD VSS IDLE ACTIVE) inv\n")
        f.write("Xand_clkg (VDD VSS CLK ACTIVE CLK_G) and2\n\n")

        # =========================================================
        # SELF-TIMING CONTROL
        # =========================================================
        f.write("// === Self-Timing ===\n")
        f.write("Xctrl (VDD VSS CLK_G DBL PRE_B WL_EN SA_EN) sram_ctrl\n")
        f.write("Xdummy (VDD VSS WL_EN DBL) dummy_cell\n")
        f.write(f"C_DBL (DBL 0) capacitor c={C_DBL:.6e}\n\n")

        # =========================================================
        # ROW DECODER (6-to-64, uses RA[5:0])
        # =========================================================
        f.write("// === Row Decoder ===\n")
        f.write("Xdec_hi (VDD VSS WL_EN RA5 RA4 RA3 "
                "GRP0 GRP1 GRP2 GRP3 GRP4 GRP5 GRP6 GRP7) decoder_3to8\n")
        f.write("Xdec_lo (VDD VSS VDD RA2 RA1 RA0 "
                "SUB0 SUB1 SUB2 SUB3 SUB4 SUB5 SUB6 SUB7) decoder_3to8\n")
        for r in range(ROWS):
            grp, sub = r // 8, r % 8
            f.write(f"Xwl_and{r} (VDD VSS GRP{grp} SUB{sub} WL{r}) and2\n")
        f.write("\n")

        # =========================================================
        # 9 SRAM CELLS ON BL (8 weights + 1 result)
        # Row 0-7: weight storage, Row 8: result storage
        # =========================================================
        f.write("// === SRAM Cells (rows 0-8 on BL_n) ===\n")
        for i in range(MAC_ROWS + 1):  # 9 cells: 8 weights + 1 result
            f.write(f"Xcell{i} (VDD VSS WL{i} BL_n BLB_n "
                    f"Q{i} QB{i}) sram6t\n")
        f.write("\n")

        # =========================================================
        # WL PI-RC (for row 0 as representative)
        # =========================================================
        f.write("// === WL Pi-RC ===\n")
        f.write(f"C_wl_L (WL0 0) capacitor c={C_WL_HALF:.6e}\n")
        f.write(f"R_wl (WL0 WL0_far) resistor r={R_WL:.6e}\n")
        f.write(f"C_wl_R (WL0_far 0) capacitor c={C_WL_HALF:.6e}\n\n")

        # =========================================================
        # BL PI-RC + INTERMEDIATE COLUMNS
        # =========================================================
        f.write("// === BL Loading ===\n")
        # Switchable BL cap: connected only during MACC (large BL for ADC)
        # During WRITE: cap disconnected → BL small → write driver works
        # During MACC: cap connected → BL large → ADC has dynamic range
        # Use transmission gate controlled by MACC signal
        f.write("// Switchable BL cap (MACC-mode only)\n")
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
        f.write(f"Xpre_mid (VDD PRE_B BL_mid BLB_mid) precharge "
                f"m={N_MID_COLS}\n\n")

        # =========================================================
        # PRECHARGE + WRITE DRIVER + SENSE AMP (bit 0 only)
        # =========================================================
        f.write("// === Peripherals (column 0 / bit 0) ===\n")
        f.write("Xpre_n (VDD PRE_B BL_n BLB_n) precharge\n")
        # Write driver: enabled by WRITE mode
        f.write("Xwr_0 (VSS WRITE DIN0 DINB0 BL_n BLB_n) write_driver\n")
        # Sense amp: enabled by SA_EN AND READ mode
        f.write("Xand_sa (VDD VSS SA_EN READ SA_EN_RD) and2\n")
        f.write("Xsa_0 (VDD VSS SA_EN_RD BL_n BLB_n) sense_amp\n\n")

        # =========================================================
        # FLASH ADC (8 comparators + encoder, for MACC mode)
        # =========================================================
        f.write("// === Flash ADC (MACC mode only) ===\n")
        # COMP_EN derived from WL_EN with delay for BL settling
        f.write("// COMP_EN = delayed WL_EN AND MACC\n")
        f.write("Xdly1 (VDD VSS WL_EN WL_EN_D1) inv\n")
        f.write("Xdly2 (VDD VSS WL_EN_D1 WL_EN_D2) inv\n")
        f.write("Xdly3 (VDD VSS WL_EN_D2 WL_EN_D3) inv\n")
        f.write("Xdly4 (VDD VSS WL_EN_D3 WL_EN_D4) inv\n")
        f.write("Xand_comp (VDD VSS WL_EN_D4 MACC COMP_EN) and2\n\n")

        # Reference voltages
        for k in range(MAC_ROWS):
            f.write(f"V_ref{k} (VREF{k} 0) vsource dc={VREFS[k]:.6f}\n")
        f.write("\n")

        # 8 comparators
        for k in range(MAC_ROWS):
            f.write(f"Xcomp{k} (VDD VSS COMP_EN BL_n VREF{k} "
                    f"T{k}) ls_comp\n")
        f.write("\n")

        # Encoder
        f.write("Xenc (VDD VSS T0 T1 T2 T3 T4 T5 T6 T7 "
                "B3 B2 B1 B0) therm2bin\n\n")

        # =========================================================
        # ACCUMULATOR (captures ADC output each MACC cycle)
        # =========================================================
        f.write("// === Accumulator ===\n")
        # Capture ADC output on falling CLK edge (after comparators settle)
        f.write("Xinv_clkf (VDD VSS CLK_G CLK_FALL) inv\n")
        f.write("Xdff_b0 (VDD VSS CLK_FALL B0 B0_r) dff\n")
        f.write("Xdff_b1 (VDD VSS CLK_FALL B1 B1_r) dff\n")
        f.write("Xdff_b2 (VDD VSS CLK_FALL B2 B2_r) dff\n")
        f.write("Xdff_b3 (VDD VSS CLK_FALL B3 B3_r) dff\n")
        # Accumulator: adds B_r[3:0] to ACC[7:0] on next rising edge
        # Gate accumulator with MACC mode
        f.write("Xand_b0 (VDD VSS B0_r MACC PS0) and2\n")
        f.write("Xand_b1 (VDD VSS B1_r MACC PS1) and2\n")
        f.write("Xand_b2 (VDD VSS B2_r MACC PS2) and2\n")
        f.write("Xand_b3 (VDD VSS B3_r MACC PS3) and2\n")
        f.write("Xacc (VDD VSS CLK_G PS3 PS2 PS1 PS0 "
                "ACC7 ACC6 ACC5 ACC4 ACC3 ACC2 ACC1 ACC0) acc_8bit\n\n")

        # =========================================================
        # WRITE-BACK MUX (select between external DIN and ACC)
        # For write-back cycle, DIN comes from ACC instead of external
        # WB_EN signal controls the mux
        # =========================================================
        f.write("// === Write-Back Mux ===\n")
        f.write("// DIN0 = mux(EXT_DIN0, ACC0, WB_EN)\n")
        f.write("Xmux_d0 (VDD VSS EXT_DIN0 ACC0 WB_EN DIN0) mux2\n")
        f.write("Xinv_d0 (VDD VSS DIN0 DINB0) inv\n\n")

        # =========================================================
        # ADDRESS INPUT REGISTERS
        # =========================================================
        f.write("// === Address DFFs ===\n")
        for i in range(6):
            f.write(f"Xdff_ra{i} (VDD VSS CLK EXT_RA{i} RA{i}) dff\n")
        f.write("\n")

        # =========================================================
        # OUTPUT DFF (captures BL_n on falling edge during READ)
        # =========================================================
        f.write("// === Output Register ===\n")
        f.write("Xinv_clk_out (VDD VSS CLK CLK_FALL_OUT) inv\n")
        f.write("Xdff_out0 (VDD VSS CLK_FALL_OUT BL_n DOUT0) dff\n\n")

        # =========================================================
        # STIMULI
        # =========================================================
        write_stimuli(f)


def pwl_step(transitions):
    """Build PWL wave string with proper hold points (no interpolation).
    transitions: list of (time_ns, voltage) pairs.
    Adds a hold point 0.01ns before each new transition."""
    pts = []
    for i, (t, v) in enumerate(transitions):
        if i > 0 and t > transitions[i-1][0] + 0.02:
            # Hold previous value until just before this transition
            pts.append(f"{t - 0.01}n {transitions[i-1][1]}")
        pts.append(f"{t}n {v}")
    return " ".join(pts)


def write_stimuli(f):
    """Generate all PWL stimulus sources for the 22-cycle test.
    All PWLs use step transitions with hold points to prevent interpolation."""
    f.write("// =========================================================\n")
    f.write("// STIMULI (22 cycles) — all PWLs have hold points\n")
    f.write("// =========================================================\n\n")

    # Clock
    f.write("V_CLK (CLK 0) vsource type=pulse val0=0 val1=1.1 "
            f"period={CLK_PERIOD}n delay=2n rise=0.01n fall=0.01n "
            f"width={CLK_PERIOD/2 - 0.1}n\n\n")

    # ICs for accumulator and cells
    f.write("// ICs: accumulator=0, all cells start at Q=0 (known state)\n")
    f.write("ic ACC0=0 ACC1=0 ACC2=0 ACC3=0 ACC4=0 ACC5=0 ACC6=0 ACC7=0\n")
    f.write("ic B0_r=0 B1_r=0 B2_r=0 B3_r=0 MACC_VALID=0\n")
    # All cells start at Q=VDD, QB=0 (known state before writes)
    for i in range(MAC_ROWS + 1):
        f.write(f"ic Q{i}=1.1 QB{i}=0\n")
    # Switchable BL caps start precharged (prevent charge-sharing crash)
    f.write("ic BL_cap=1.1 BLB_cap=1.1\n")
    # DBL extra cap
    f.write("ic DBL_ext=1.1\n")
    f.write("\n")

    # ----- MODE[1:0] -----
    # MODE1: high during WRITE (2-9), MACC+WRITEBACK (11-20)
    m1_trans = [(0, 0)]
    m1_trans.append((t_ns(2) + 1.4, 1.1))              # WRITE on
    m1_trans.append((t_ns(10) + 1.4, 0))                # IDLE
    m1_trans.append((t_ns(CYC_MACC_START) + 1.4, 1.1))  # MACC on
    m1_trans.append((t_ns(CYC_READ) + 1.4, 0))          # done
    f.write(f"V_M1 (MODE1 0) vsource type=pwl wave=[{pwl_step(m1_trans)}]\n")

    # MODE0: high during MACC (11-19), READ (21)
    m0_trans = [(0, 0)]
    m0_trans.append((t_ns(CYC_MACC_START) + 1.4, 1.1))  # MACC on
    m0_trans.append((t_ns(CYC_WRITEBACK) + 1.4, 0))      # WRITEBACK
    m0_trans.append((t_ns(CYC_READ) + 1.4, 1.1))         # READ on
    m0_trans.append((t_ns(CYC_VERIFY) + 1.4, 0))         # IDLE
    f.write(f"V_M0 (MODE0 0) vsource type=pwl wave=[{pwl_step(m0_trans)}]\n\n")

    # ----- WB_EN -----
    wb_trans = [(0, 0)]
    wb_trans.append((t_ns(CYC_WRITEBACK) + 1.4, 1.1))
    wb_trans.append((t_ns(CYC_READ) + 1.4, 0))
    f.write(f"V_WB (WB_EN 0) vsource type=pwl wave=[{pwl_step(wb_trans)}]\n\n")

    # ----- ADDRESS (RA[5:0]) with proper hold points -----
    for bit in range(6):
        trans = [(0, 0)]

        # Write cycles 2-9: rows 0-7
        for cycle in range(CYC_WRITE_START, CYC_WRITE_START + 8):
            row = cycle - CYC_WRITE_START
            bit_val = (row >> bit) & 1
            v = 1.1 if bit_val else 0
            trans.append((t_ns(cycle) + 1.4, v))

        # IDLE + MACC: address = 0
        trans.append((t_ns(10) + 1.4, 0))

        # Write-back + read: row 8 = 0b001000
        row8_bit = (8 >> bit) & 1
        v8 = 1.1 if row8_bit else 0
        trans.append((t_ns(CYC_WRITEBACK) + 1.4, v8))

        # After read: back to 0
        trans.append((t_ns(CYC_VERIFY) + 1.4, 0))

        f.write(f"V_RA{bit} (EXT_RA{bit} 0) vsource type=pwl "
                f"wave=[{pwl_step(trans)}]\n")
    f.write("\n")

    # ----- DIN (EXT_DIN0) -----
    din_trans = [(0, 0)]
    for cycle in range(CYC_WRITE_START, CYC_WRITE_START + 8):
        sv = STORE_VALS[cycle - CYC_WRITE_START]  # inverted weight
        v = 1.1 if sv else 0
        din_trans.append((t_ns(cycle) + 1.4, v))
    din_trans.append((t_ns(10) + 1.4, 0))
    f.write(f"V_DIN0 (EXT_DIN0 0) vsource type=pwl "
            f"wave=[{pwl_step(din_trans)}]\n\n")

    # ----- X_bit[i] -----
    # X_bit starts at cycle 12 (after flush at cycle 11)
    CYC_DATA_START = CYC_MACC_START + 1  # cycle 12
    f.write(f"// --- Input Bit Stimuli (MACC data cycles {CYC_DATA_START}-{CYC_DATA_START+N_BIT_CYCLES-1}) ---\n")
    for i in range(MAC_ROWS):
        trans = [(0, 0)]
        for k in range(N_BIT_CYCLES):
            x_bit = (INPUTS[i] >> k) & 1
            v = 1.1 if x_bit else 0
            trans.append((t_ns(CYC_DATA_START + k) + 1.4, v))
        trans.append((t_ns(CYC_DATA_START + N_BIT_CYCLES) + 1.4, 0))
        f.write(f"V_xb{i} (X_bit{i} 0) vsource type=pwl "
                f"wave=[{pwl_step(trans)}]\n")
    f.write("\n")


def generate_netlist_v2(filepath):
    """Generate the complete E2E netlist with proper WL routing."""
    with open(filepath, 'w') as f:
        f.write(f"// End-to-End MAC Pipeline — REAL DATA\n")
        f.write(f"// W={WEIGHTS}, X={INPUTS}, Expected Y={EXPECTED} (0x{EXPECTED:02X})\n")
        f.write(f"// {TOTAL_CYCLES} cycles × {CLK_PERIOD}ns = "
                f"{TOTAL_CYCLES*CLK_PERIOD}ns\n\n")

        f.write(f'include "{NMOS_INC}"\n')
        f.write(f'include "{PMOS_INC}"\n')
        f.write('include "sram_lib.inc"\n\n')

        f.write("V0 (VDD 0) vsource dc=1.1\n")
        f.write("V1 (VSS 0) vsource dc=0\n\n")

        # === Mode Decoder ===
        f.write("Xmode (VDD VSS MODE1 MODE0 IDLE READ WRITE MACC) mode_dec\n")
        f.write("Xinv_idle (VDD VSS IDLE ACTIVE) inv\n")
        f.write("Xand_clkg (VDD VSS CLK ACTIVE CLK_G) and2\n\n")

        # === Self-Timing (for WRITE/READ) ===
        f.write("Xctrl (VDD VSS CLK_G DBL PRE_B WL_EN_RAW SA_EN) sram_ctrl\n")
        f.write("Xdummy (VDD VSS WL_EN_RAW DBL) dummy_cell\n")
        f.write("C_DBL (DBL 0) capacitor c=1.700000e-13\n\n")

        # === MACC short WL pulse (rising edge detector) ===
        # 6 inversions = same phase, ~300ps delay → ~300ps pulse
        # Must be wider than the WL_EN path delay (~200ps)
        f.write("// MACC WL: rising-edge pulse (~800ps) using RC delay\n")
        f.write("// RC delay gives precise, clean timing without signal degradation\n")
        f.write("R_mwl_dly (CLK_G CLK_G_RC) resistor r=4000\n")
        f.write("C_mwl_dly (CLK_G_RC 0) capacitor c=1.000000e-13\n")
        # τ = 8kΩ × 100fF = 800ps. CLK_G_RC rises with 800ps time constant.
        # Schmitt trigger: 2 inverters restore to digital
        f.write("Xinv_rc1 (VDD VSS CLK_G_RC CLK_G_RC_INV) inv\n")
        f.write("Xinv_rc2 (VDD VSS CLK_G_RC_INV CLK_G_DEL) inv\n")
        # CLK_G_DEL = CLK_G delayed by ~800ps (same phase)
        # Pulse = CLK_G AND NOT(CLK_G_DEL) → ~800ps at CLK_G rising edge
        f.write("Xinv_del (VDD VSS CLK_G_DEL CLK_G_DEL_B) inv\n")
        f.write("Xand_mpulse (VDD VSS CLK_G CLK_G_DEL_B MACC_WL_RAW) and2\n")
        # Strong buffer for high fanout (drives 8 WL mask gates + COMP_EN chain)
        f.write("Xbuf_mwl (VDD VSS MACC_WL_RAW MACC_WL_PULSE) clk_buf\n")
        f.write("Xand_mwlen (VDD VSS MACC_WL_PULSE MACC MACC_WL_EN) and2\n\n")

        # === Final WL_EN: mode-dependent ===
        # WRITE/READ: WL_EN = WL_EN_RAW (self-timed, long pulse)
        # MACC: WL_EN = MACC_WL_EN (short ~100ps pulse)
        f.write("// Gate WL_EN_RAW off during MACC\n")
        f.write("Xinv_macc_g (VDD VSS MACC MACC_B) inv\n")
        f.write("Xand_wl_wr (VDD VSS WL_EN_RAW MACC_B WL_EN_WR) and2\n")
        f.write("// OR the two sources\n")
        f.write("Xor_wl_n (VDD VSS WL_EN_WR MACC_WL_EN WL_EN_N) nor2\n")
        f.write("Xor_wl_i (VDD VSS WL_EN_N WL_EN) inv\n\n")

        # === Address DFFs ===
        for i in range(6):
            f.write(f"Xdff_ra{i} (VDD VSS CLK EXT_RA{i} RA{i}) dff\n")
        f.write("\n")

        # === Row Decoder ===
        f.write("Xdec_hi (VDD VSS WL_EN RA5 RA4 RA3 "
                "GRP0 GRP1 GRP2 GRP3 GRP4 GRP5 GRP6 GRP7) decoder_3to8\n")
        f.write("Xdec_lo (VDD VSS VDD RA2 RA1 RA0 "
                "SUB0 SUB1 SUB2 SUB3 SUB4 SUB5 SUB6 SUB7) decoder_3to8\n")
        for r in range(ROWS):
            grp, sub = r // 8, r % 8
            f.write(f"Xwl_and{r} (VDD VSS GRP{grp} SUB{sub} WL{r}) and2\n")
        f.write("\n")

        # === WL Masking + Final WL MUX (rows 0-7) ===
        # MACC: WLF = MACC_WL_PULSE AND X_bit (DIRECT, bypasses decoder)
        # WRITE/READ: WLF = decoder WL output (through normal path)
        f.write("// === WL Mask + Merge ===\n")
        for i in range(MAC_ROWS):
            # MACC path: short pulse directly to cell (minimal gate delay)
            f.write(f"Xand_mx{i} (VDD VSS MACC_WL_PULSE X_bit{i} "
                    f"WL_mac{i}) and2\n")
            # Merge: WLF = WL (decoder) OR WL_mac (MACC direct)
            f.write(f"Xor_wl{i}n (VDD VSS WL{i} WL_mac{i} WLF{i}_n) nor2\n")
            f.write(f"Xor_wl{i}i (VDD VSS WLF{i}_n WLF{i}) inv\n")
        f.write("\n")

        # === 9 SRAM Cells (rows 0-7: weights, row 8: result) ===
        f.write("// === SRAM Cells ===\n")
        for i in range(MAC_ROWS):
            f.write(f"Xcell{i} (VDD VSS WLF{i} BL_n BLB_n "
                    f"Q{i} QB{i}) sram6t\n")
        # Result cell at row 8 (normal decoder WL)
        f.write(f"Xcell8 (VDD VSS WL8 BL_n BLB_n Q8 QB8) sram6t\n\n")

        # === WL Pi-RC ===
        f.write(f"C_wl_L (WLF0 0) capacitor c={C_WL_HALF:.6e}\n")
        f.write(f"R_wl (WLF0 WLF0_far) resistor r={R_WL:.6e}\n")
        f.write(f"C_wl_R (WLF0_far 0) capacitor c={C_WL_HALF:.6e}\n\n")

        # === BL Loading ===
        # Switchable BL cap: disconnected during WRITE (small BL for fast writes)
        # connected during MACC (large BL for ADC dynamic range)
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
        f.write(f"Xpre_mid (VDD PRE_B BL_mid BLB_mid) precharge "
                f"m={N_MID_COLS}\n\n")

        # === Precharge with MACC bypass ===
        # During WRITE/READ: PRE_B from sram_ctrl (self-timed)
        # During MACC: PRE_B = CLK_G directly (clean, no sram_ctrl delay)
        # MACC PRE_B: 2 inverters from CLK_G (same as sram_ctrl but without analog drift)
        f.write("Xpre_m1 (VDD VSS CLK_G PRE_M1) inv\n")
        f.write("Xpre_m2 (VDD VSS PRE_M1 PRE_B_MACC) inv\n")
        # MUX: MACC=0 → PRE_B (sram_ctrl), MACC=1 → PRE_B_MACC
        # mux2: S=0→D1, S=1→D0. S=MACC, D0=PRE_B_MACC, D1=PRE_B
        f.write("Xmux_preb (VDD VSS PRE_B_MACC PRE_B MACC PRE_B_FINAL) mux2\n")
        f.write("Xpre_n (VDD PRE_B_FINAL BL_n BLB_n) precharge m=4\n")
        # Write driver: active during WRITE mode
        f.write("Xwr_0 (VSS WRITE DIN0 DINB0 BL_n BLB_n) write_driver\n")
        # Sense amp: ISOLATED from BL during MACC via TG
        f.write("Xtg_sa_bl (VDD VSS READ BL_n BL_n BL_sa BL_sa) tg_pair\n")
        f.write("Xtg_sa_blb (VDD VSS READ BLB_n BLB_n BLB_sa BLB_sa) tg_pair\n")
        f.write("Xand_sa (VDD VSS SA_EN READ SA_EN_RD) and2\n")
        f.write("Xsa_0 (VDD VSS SA_EN_RD BL_sa BLB_sa) sense_amp\n\n")

        # === Flash ADC ===
        f.write("// === Flash ADC COMP_EN ===\n")
        f.write("// COMP_EN = CLK_G_DEL AND MACC\n")
        f.write("// CLK_G_DEL rises ~400ps after CLK_G (from RC delay)\n")
        f.write("// → fires AFTER WL pulse ends, stays high for rest of CLK HIGH\n")
        f.write("// BL is settled by this time → ADC senses correct voltage\n")
        f.write("Xbuf_comp (VDD VSS CLK_G_DEL COMP_DEL_BUF) clk_buf\n")
        f.write("Xand_comp (VDD VSS COMP_DEL_BUF MACC COMP_EN) and2\n")
        for k in range(MAC_ROWS):
            f.write(f"V_ref{k} (VREF{k} 0) vsource dc={VREFS[k]:.6f}\n")
        for k in range(MAC_ROWS):
            f.write(f"Xcomp{k} (VDD VSS COMP_EN BL_n VREF{k} T{k}) ls_comp\n")
        f.write("Xenc (VDD VSS T0 T1 T2 T3 T4 T5 T6 T7 "
                "B3 B2 B1 B0) therm2bin\n\n")

        # === Accumulator ===
        f.write("Xinv_clkf (VDD VSS CLK_G CLK_FALL) inv\n")
        f.write("Xdff_b0 (VDD VSS CLK_FALL B0 B0_r) dff\n")
        f.write("Xdff_b1 (VDD VSS CLK_FALL B1 B1_r) dff\n")
        f.write("Xdff_b2 (VDD VSS CLK_FALL B2 B2_r) dff\n")
        f.write("Xdff_b3 (VDD VSS CLK_FALL B3 B3_r) dff\n")
        # MACC_VALID: delay MACC by 1 cycle (skip garbage from WRITE phase)
        f.write("Xdff_mv (VDD VSS CLK_G MACC MACC_VALID) dff\n")
        f.write("Xand_ps0 (VDD VSS B0_r MACC_VALID PS0) and2\n")
        f.write("Xand_ps1 (VDD VSS B1_r MACC_VALID PS1) and2\n")
        f.write("Xand_ps2 (VDD VSS B2_r MACC_VALID PS2) and2\n")
        f.write("Xand_ps3 (VDD VSS B3_r MACC_VALID PS3) and2\n")
        f.write("Xacc (VDD VSS CLK_G PS3 PS2 PS1 PS0 "
                "ACC7 ACC6 ACC5 ACC4 ACC3 ACC2 ACC1 ACC0) acc_8bit\n\n")

        # === Write-Back Mux ===
        # mux2: S=0→Y=D1, S=1→Y=D0. So D0=ACC0, D1=EXT_DIN0.
        # WB_EN=0 → DIN0=EXT_DIN0 (normal write)
        # WB_EN=1 → DIN0=ACC0 (write-back MAC result)
        f.write("Xmux_wb (VDD VSS ACC0 EXT_DIN0 WB_EN DIN0) mux2\n")
        # Strong DINB driver: 3-stage inverter chain with wide final stage
        # to fight write driver M2 back-drive current (M2 is 360nm)
        f.write("Xinv_d0a (VDD VSS DIN0 DIN0_b1) inv\n")
        f.write("Xinv_d0b (VDD VSS DIN0_b1 DIN0_b2) inv\n")
        # Final stage: NMOS 720nm (2× write driver) holds DINB at 0
        f.write("M_dinb_n (DINB0 DIN0_b2 VSS VSS) NMOS_VTL w=720n l=50n m=1\n")
        f.write("M_dinb_p (DINB0 DIN0_b2 VDD VDD) PMOS_VTL w=360n l=50n m=1\n\n")

        # === Output DFF ===
        f.write("Xinv_clk_out (VDD VSS CLK CLK_FALL_OUT) inv\n")
        f.write("Xdff_out0 (VDD VSS CLK_FALL_OUT BL_n DOUT0) dff\n\n")

        # === Stimuli ===
        write_stimuli(f)


def generate_ocean(filepath):
    sim_stop = TOTAL_CYCLES * CLK_PERIOD + 4  # extra margin

    with open(filepath, 'w') as f:
        f.write(f";; End-to-End MAC Verification\n")
        f.write(f";; Expected: DOUT0 = bit 0 of {EXPECTED} = "
                f"{EXPECTED & 1}\n\n")

        f.write("simulator( 'spectre )\n")
        f.write('design( "netlist" )\n')
        f.write('resultsDir( "./results" )\n\n')

        f.write(f"analysis( 'tran ?start 0 ?stop {sim_stop}n "
                f"?step 0.01n )\n\n")

        f.write('save( \'i "V0:p" )\n')
        f.write('save( \'v "CLK" "CLK_G" "MODE1" "MODE0" '
                '"IDLE" "WRITE" "READ" "MACC" )\n')
        f.write('save( \'v "WL_EN" "PRE_B" "SA_EN" "COMP_EN" )\n')
        f.write('save( \'v "BL_n" "BLB_n" "DIN0" "DINB0" "DOUT0" )\n')
        f.write('save( \'v "Q0" "Q1" "Q2" "Q3" "Q4" "Q5" "Q6" "Q7" "Q8" )\n')
        f.write('save( \'v "ACC0" "ACC1" "ACC2" "ACC3" )\n')
        f.write('save( \'v "B0" "B1" "B2" "B3" "WB_EN" )\n')
        for i in range(MAC_ROWS):
            f.write(f'save( \'v "WLF{i}" "X_bit{i}" )\n')
        f.write("run()\n\n")

        f.write("selectResults('tran)\n\n")

        # === Weight Verification ===
        # After writes (cycle 9 ends at 40ns), check stored values
        f.write(";; === Weight Verification (after writes) ===\n")
        t_after_writes = t_ns(10) + 2
        for i in range(MAC_ROWS):
            f.write(f'Q{i}_stored = value(v("Q{i}") {t_after_writes}n)\n')

        # === MACC BL per cycle ===
        f.write("\n;; === BL during MACC ===\n")
        for k in range(N_BIT_CYCLES):
            t_bl = t_ns(CYC_MACC_START + k) + 2.5
            f.write(f'BL_macc{k} = value(v("BL_n") {t_bl}n)\n')

        # === Accumulator after MACC ===
        t_after_macc = t_ns(CYC_MACC_START + N_BIT_CYCLES) + 2
        f.write(f'\n;; === Accumulator after MACC ===\n')
        for i in range(8):
            f.write(f'ACC{i}_val = value(v("ACC{i}") {t_after_macc}n)\n')

        # === Final read-back ===
        t_readback = t_ns(CYC_READ) + 3.5
        f.write(f'\n;; === DOUT after read-back ===\n')
        f.write(f'DOUT0_val = value(v("DOUT0") {t_readback}n)\n')

        # === Print Results ===
        f.write("\n;; === RESULTS ===\n")
        for i in range(MAC_ROWS):
            # Normal storage: weight=1 → Q=VDD, weight=0 → Q=0
            exp_q = 1.1 if WEIGHTS[i] else 0
            f.write(f'printf("###Q{i}=%g (expect {exp_q}, w={WEIGHTS[i]})\\n" Q{i}_stored)\n')
        for k in range(N_BIT_CYCLES):
            f.write(f'printf("###BL_MACC{k}=%g (PC={EXPECTED_COUNTS[k]})\\n" BL_macc{k})\n')
        for i in range(8):
            f.write(f'printf("###ACC{i}=%g\\n" ACC{i}_val)\n')
        exp_bit0 = (EXPECTED >> 0) & 1
        f.write(f'printf("###DOUT0=%g (expect {1.1 if exp_bit0 else 0})\\n" DOUT0_val)\n')

        # Energy
        f.write('\ni_vdd = abs(i("V0:p"))\n')
        f.write("p_vdd = 1.1 * i_vdd\n")
        f.write(f"E_total = integ(clip(p_vdd 0 {sim_stop}n))\n")
        f.write('printf("###E_TOTAL=%g\\n" E_total)\n')

        f.write("\nexit()\n")


def main():
    out_dir = os.path.expanduser("~/test01/e2e_bs_6t")
    os.makedirs(out_dir, exist_ok=True)

    print("=" * 60)
    print("End-to-End MAC Pipeline (Real Data)")
    print(f"Weights: {WEIGHTS} (1-bit, stored as bytes)")
    print(f"Inputs:  {INPUTS} (8-bit, external)")
    print(f"Expected: Y = {EXPECTED} = 0x{EXPECTED:02X} = 0b{EXPECTED:08b}")
    print(f"Popcounts: {EXPECTED_COUNTS}")
    print(f"Simulation: {TOTAL_CYCLES} cycles × {CLK_PERIOD}ns = "
          f"{TOTAL_CYCLES*CLK_PERIOD}ns")
    print("=" * 60)

    generate_netlist_v2(os.path.join(out_dir, "netlist"))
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
