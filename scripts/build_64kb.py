#!/usr/bin/env python3
"""
build_64kb.py — Generate a complete 64KB SRAM macro netlist for Spectre.

Architecture: 64 pi-model subarrays (64 rows × 128 cols), 8-bit word.
External interface: CLK, CEN, WEN, OEN, ADDR[15:0], DIN[7:0], DOUT[7:0]
~5,400 elements — runs in seconds on Spectre.
"""

import os
import math

# ============================================================
# FreePDK45 and Architecture Constants
# ============================================================

VDD = 1.1
ROWS = 64          # rows per subarray
COLS = 128         # columns per subarray
N_SUB = 64         # number of subarrays
DATA_W = 8         # word width (bits)
WORDS_PER_ROW = COLS // DATA_W  # 16
N_MUX_LEVELS = int(math.log2(N_SUB))  # 6

# Address field widths
SA_BITS = int(math.log2(N_SUB))    # 6 bits: ADDR[15:10]
RA_BITS = int(math.log2(ROWS))     # 6 bits: ADDR[9:4]
CA_BITS = int(math.log2(WORDS_PER_ROW))  # 4 bits: ADDR[3:0]
ADDR_W = SA_BITS + RA_BITS + CA_BITS     # 16 bits

# Pi-model parameters for 64×128 subarray
CELL_WIDTH = 0.37e-6
CELL_HEIGHT = 0.65e-6
R_WL_PER_CELL = 0.38 * (CELL_WIDTH / 65e-9)    # ~2.16 Ω
R_BL_PER_CELL = 0.25 * (CELL_HEIGHT / 70e-9)   # ~2.32 Ω
C_WL_PER_CELL = 0.13e-15                         # ~0.13 fF
C_BL_PER_CELL = 0.18e-15                         # ~0.18 fF
C_DBL_PER_ROW = 85e-15 / 64                      # ~1.33 fF/row
C_CELL_Q = 1.0e-15                                # 1 fF storage node

N_WL_INTER = COLS - 2   # 126 intermediate WL cells
N_BL_INTER = ROWS - 2   # 62 intermediate BL rows
N_MID_COLS = COLS - 2    # 126 intermediate columns

R_WL = R_WL_PER_CELL * N_WL_INTER
C_WL_HALF = C_WL_PER_CELL * N_WL_INTER / 2.0
R_BL = R_BL_PER_CELL * N_BL_INTER
C_BL_HALF = C_BL_PER_CELL * N_BL_INTER / 2.0
C_BL_PER_COL = C_BL_PER_CELL * ROWS
C_DBL = C_DBL_PER_ROW * ROWS

# Global routing (metal4)
R_GLOBAL_PER_UM = 0.25 / 0.14
C_GLOBAL_PER_UM = 0.2e-15
PERIPHERAL_OVERHEAD = 1.3
SUB_WIDTH = COLS * CELL_WIDTH * PERIPHERAL_OVERHEAD   # ~61.6 µm
SUB_HEIGHT = ROWS * CELL_HEIGHT * PERIPHERAL_OVERHEAD  # ~54.1 µm

# PDK includes
NMOS_INC = '/net/hawksbill.ece.Virginia.EDU/hawkdata1/scratch/plato/app/lib/freepdk45/trunk/ncsu_basekit/models/hspice/tran_models/models_nom/NMOS_VTL.inc'
PMOS_INC = '/net/hawksbill.ece.Virginia.EDU/hawkdata1/scratch/plato/app/lib/freepdk45/trunk/ncsu_basekit/models/hspice/tran_models/models_nom/PMOS_VTL.inc'


def compute_wire_params():
    """Compute global mux tree wire RC for 8×8 grid of 64 subarrays."""
    n_lx = N_MUX_LEVELS // 2  # 3 X-levels
    n_ly = N_MUX_LEVELS - n_lx  # 3 Y-levels
    params = []
    for k in range(n_lx):
        wl_um = 2**k * SUB_WIDTH * 1e6
        params.append({
            'R': R_GLOBAL_PER_UM * wl_um,
            'C_half': C_GLOBAL_PER_UM * wl_um / 2.0,
            'len_um': wl_um,
        })
    for k in range(n_ly):
        wl_um = 2**k * SUB_HEIGHT * 1e6
        params.append({
            'R': R_GLOBAL_PER_UM * wl_um,
            'C_half': C_GLOBAL_PER_UM * wl_um / 2.0,
            'len_um': wl_um,
        })
    return params


# ============================================================
# Netlist Generation
# ============================================================

def write_pi_subarray(f):
    """Write the pi_subarray subcircuit definition."""

    # Port list
    din_ports = " ".join(f"DIN{i}" for i in range(DATA_W))
    dinb_ports = " ".join(f"DINB{i}" for i in range(DATA_W))
    dout_ports = " ".join(f"DOUT{i}" for i in range(DATA_W))
    ra_ports = " ".join(f"RA{i}" for i in range(RA_BITS))
    ca_ports = " ".join(f"CA{i}" for i in range(CA_BITS))

    f.write(f"// ============================================================\n")
    f.write(f"// pi_subarray: 64×128 Pi-Model Subarray with 8-bit I/O\n")
    f.write(f"// ============================================================\n")
    f.write(f"subckt pi_subarray VDD VSS CLK_GATED WEN "
            f"{din_ports} {dinb_ports} {dout_ports} {ra_ports} {ca_ports}\n\n")

    # --- A. Self-Timing Control ---
    f.write("// --- Self-Timing Control ---\n")
    f.write("Xctrl (VDD VSS CLK_GATED DBL PRE_B WL_EN SA_EN) sram_ctrl\n")
    f.write("Xdummy (VDD VSS WL_EN DBL) dummy_cell\n")
    f.write(f"C_DBL (DBL 0) capacitor c={C_DBL:.6e}\n\n")

    # --- B. Row Decoder (6-to-64) ---
    f.write("// --- Row Decoder (6-to-64 hierarchical) ---\n")
    f.write("Xdec_hi (VDD VSS WL_EN RA5 RA4 RA3 "
            "GRP7 GRP6 GRP5 GRP4 GRP3 GRP2 GRP1 GRP0) decoder_3to8\n")
    f.write("Xdec_lo (VDD VSS VDD RA2 RA1 RA0 "
            "SUB7 SUB6 SUB5 SUB4 SUB3 SUB2 SUB1 SUB0) decoder_3to8\n")
    for r in range(ROWS):
        grp = r // 8
        sub = r % 8
        f.write(f"Xwl_and{r} (VDD VSS GRP{grp} SUB{sub} WL{r}) and2\n")
    f.write("\n")

    # --- C. Pi-Model Array Core ---
    f.write("// --- Pi-Model Array (4 corner cells + RC) ---\n")
    # WL: WL0 is "near" (first row decoded), last WL is "far"
    # For the pi-model, we pick WL0 as WL_near.
    # The corner cells connect to WL_near (active) and gnd (inactive far row).
    # WL_near is whichever WL line is selected by the decoder.
    # For simplicity, we model the selected WL's RC path:
    # WL_SEL -> pi-RC -> WL_far. The decoder output goes to WL_SEL.
    # We OR all 64 WLs into WL_SEL (only one is high at a time).
    # Simpler: just connect WL0 to WL_near for the corner cell model.
    # The energy of driving any WL through the decoder+RC is the same.
    f.write("// Selected WL drives through pi-RC to far end\n")
    f.write("// (all 64 decoded WLs feed the near corner; only one active)\n")
    # OR all WLs into WL_SEL — since only one is high, this is just a wired-OR
    # In practice, use the first WL for the corner cell model
    # The other 63 WLs contribute loading (already in WL pi-RC caps)
    f.write("// WL_SEL = any active WL (model with WL0 for corner cells)\n")
    f.write("Xbit_TL (VDD VSS WL0 BL_n BLB_n Q_TL QB_TL) sram6t\n")
    f.write("Xbit_TR (VDD VSS WL0_far BL_f BLB_f Q_TR QB_TR) sram6t\n")
    f.write("Xbit_BL (VDD VSS VSS BL_n_bot BLB_n_bot Q_BL QB_BL) sram6t\n")
    f.write("Xbit_BR (VDD VSS VSS BL_f_bot BLB_f_bot Q_BR QB_BR) sram6t\n\n")

    # WL pi-RC
    f.write(f"C_wl_L (WL0 0) capacitor c={C_WL_HALF:.6e}\n")
    f.write(f"R_wl (WL0 WL0_far) resistor r={R_WL:.6e}\n")
    f.write(f"C_wl_R (WL0_far 0) capacitor c={C_WL_HALF:.6e}\n\n")

    # BL pi-RC (near and far columns)
    f.write("// BL pi-RC (62 intermediate rows)\n")
    for pfx, bl, blb, bl_b, blb_b in [
        ("n", "BL_n", "BLB_n", "BL_n_bot", "BLB_n_bot"),
        ("f", "BL_f", "BLB_f", "BL_f_bot", "BLB_f_bot"),
    ]:
        f.write(f"C_bl_{pfx}T ({bl} 0) capacitor c={C_BL_HALF:.6e}\n")
        f.write(f"R_bl_{pfx} ({bl} {bl_b}) resistor r={R_BL:.6e}\n")
        f.write(f"C_bl_{pfx}B ({bl_b} 0) capacitor c={C_BL_HALF:.6e}\n")
        f.write(f"C_blb_{pfx}T ({blb} 0) capacitor c={C_BL_HALF:.6e}\n")
        f.write(f"R_blb_{pfx} ({blb} {blb_b}) resistor r={R_BL:.6e}\n")
        f.write(f"C_blb_{pfx}B ({blb_b} 0) capacitor c={C_BL_HALF:.6e}\n")
    f.write("\n")

    # --- D. Intermediate Column Loading ---
    c_mid = C_BL_PER_COL * N_MID_COLS
    c_q_mid = C_CELL_Q * N_MID_COLS
    r_restore = 3e-9 / c_q_mid
    f.write(f"// --- Intermediate Columns ({N_MID_COLS} cols) ---\n")
    f.write(f"C_bl_mid (BL_mid 0) capacitor c={c_mid:.6e}\n")
    f.write(f"C_blb_mid (BLB_mid 0) capacitor c={c_mid:.6e}\n")
    f.write(f"Xpre_mid (VDD PRE_B BL_mid BLB_mid) precharge m={N_MID_COLS}\n")
    f.write(f"M_mid_acc (BL_mid WL0 mid_Q VSS) NMOS_VTL w=135n l=50n "
            f"m={N_MID_COLS}\n")
    f.write(f"C_mid_Q (mid_Q 0) capacitor c={c_q_mid:.6e}\n")
    f.write(f"R_mid_rst (mid_Q 0) resistor r={r_restore:.6e}\n\n")

    # --- E. Column Address Decoder (CA[2:0] → one-hot CS[7:0]) ---
    f.write("// --- Column Address Decoder ---\n")
    f.write("Xcol_dec (VDD VSS VDD CA2 CA1 CA0 "
            "CS0 CS1 CS2 CS3 CS4 CS5 CS6 CS7) decoder_3to8\n\n")

    # --- F. Column Mux (16:1 = col_mux8 + col_mux2) per bit ---
    f.write("// --- Column Mux: 16:1 per bit ---\n")
    f.write("// In pi-model, all 8 col_mux8 inputs tie to same BL node\n")
    f.write("// (models transistor loading without 128 real columns)\n")
    for bit in range(DATA_W):
        # Choose BL node: bit 0 → near, bit 7 → far, others → mid
        if bit == 0:
            bl, blb = "BL_n", "BLB_n"
        elif bit == 7:
            bl, blb = "BL_f", "BLB_f"
        else:
            bl, blb = "BL_mid", "BLB_mid"

        # col_mux8: 8 BL pairs → 1 pair, selected by one-hot CS[7:0]
        bl8_pairs = " ".join(f"{bl} {blb}" for _ in range(8))
        f.write(f"Xmux8_{bit} (VDD VSS CS0 CS1 CS2 CS3 CS4 CS5 CS6 CS7 "
                f"{bl8_pairs} BL_m8_{bit} BLB_m8_{bit}) col_mux8\n")

        # col_mux2: CA[3] selects upper/lower half
        f.write(f"Xmux2_{bit} (VDD VSS CA3 "
                f"BL_m8_{bit} BLB_m8_{bit} "
                f"BL_m8_{bit} BLB_m8_{bit} "
                f"BL_sel{bit} BLB_sel{bit}) col_mux2\n")
    f.write("\n")

    # --- G. Precharge, Write Driver, Sense Amp per bit ---
    f.write("// --- Precharge + Write Driver + Sense Amp (8 bits) ---\n")
    for bit in range(DATA_W):
        if bit == 0:
            bl, blb = "BL_n", "BLB_n"
        elif bit == 7:
            bl, blb = "BL_f", "BLB_f"
        else:
            bl, blb = "BL_mid", "BLB_mid"
        f.write(f"Xpre_{bit} (VDD PRE_B {bl} {blb}) precharge\n")
        f.write(f"Xwr_{bit} (VSS WEN DIN{bit} DINB{bit} "
                f"BL_sel{bit} BLB_sel{bit}) write_driver\n")
        f.write(f"Xsa_{bit} (VDD VSS SA_EN "
                f"BL_sel{bit} BLB_sel{bit}) sense_amp\n")
    f.write("\n")

    # --- H. Output Capture (falling-edge DFF) ---
    f.write("// --- Output DFFs (capture on falling CLK edge) ---\n")
    f.write("Xinv_clkg (VDD VSS CLK_GATED CLK_FALL) inv\n")
    for bit in range(DATA_W):
        f.write(f"Xdff_out{bit} (VDD VSS CLK_FALL "
                f"BL_sel{bit} DOUT{bit}) dff\n")
    f.write("\n")

    f.write("ends pi_subarray\n\n")


def write_top_level(f, wire_params):
    """Write the full sram_64kb top-level netlist."""

    f.write("// ============================================================\n")
    f.write("// 64KB SRAM Macro — Pi-Model Implementation\n")
    f.write(f"// {N_SUB} subarrays × {ROWS} rows × {COLS} cols, "
            f"{DATA_W}-bit word\n")
    f.write(f"// Interface: CLK CEN WEN OEN ADDR[{ADDR_W-1}:0] "
            f"DIN[{DATA_W-1}:0] DOUT[{DATA_W-1}:0]\n")
    f.write("// ============================================================\n\n")

    # Includes
    f.write(f'include "{NMOS_INC}"\n')
    f.write(f'include "{PMOS_INC}"\n')
    f.write('include "sram_lib.inc"\n\n')

    # Power
    f.write("V0 (VDD 0) vsource dc=1.1\n")
    f.write("V1 (VSS 0) vsource dc=0\n\n")

    # Pi-subarray subcircuit definition
    write_pi_subarray(f)

    # === Top-Level Begins ===
    f.write("// ============================================================\n")
    f.write("// TOP LEVEL\n")
    f.write("// ============================================================\n\n")

    # --- A. Global Input Registers ---
    f.write("// --- Global Input Registers (25 DFFs on raw CLK) ---\n")
    for i in range(ADDR_W):
        f.write(f"Xdff_addr{i} (VDD VSS CLK ADDR{i} ADDR_R{i}) dff\n")
    for i in range(DATA_W):
        f.write(f"Xdff_din{i} (VDD VSS CLK DIN{i} DIN_R{i}) dff\n")
        f.write(f"Xinv_din{i} (VDD VSS DIN_R{i} DINB_R{i}) inv\n")
    f.write("Xdff_wen (VDD VSS CLK WEN WEN_R) dff\n")
    # Invert WEN_R for write driver (write_driver expects active-high W_EN)
    # Our WEN is active-low, so WEN_R=0 means write.
    # write_driver port: (VSS W_EN DATA DATAB BL BLB) — W_EN active high
    # So: W_EN_INT = NOT WEN_R
    f.write("Xinv_wen (VDD VSS WEN_R W_EN_INT) inv\n\n")

    # --- B. CEN Gating ---
    f.write("// --- CEN Clock Gating ---\n")
    f.write("// CEN active-low: when CEN=0, SRAM active; CEN=1, idle\n")
    f.write("Xinv_cen (VDD VSS CEN CEN_B) inv\n")
    f.write("Xand_clk (VDD VSS CLK CEN_B CLK_EN) and2\n\n")

    # --- C. Subarray Decoder (6-to-64) ---
    f.write("// --- Subarray Decoder (SA[5:0] = ADDR_R[15:10]) ---\n")
    f.write("Xsa_dec_hi (VDD VSS VDD ADDR_R15 ADDR_R14 ADDR_R13 "
            "SA_GRP7 SA_GRP6 SA_GRP5 SA_GRP4 "
            "SA_GRP3 SA_GRP2 SA_GRP1 SA_GRP0) decoder_3to8\n")
    f.write("Xsa_dec_lo (VDD VSS VDD ADDR_R12 ADDR_R11 ADDR_R10 "
            "SA_SUB7 SA_SUB6 SA_SUB5 SA_SUB4 "
            "SA_SUB3 SA_SUB2 SA_SUB1 SA_SUB0) decoder_3to8\n")
    for i in range(N_SUB):
        grp = i // 8
        sub = i % 8
        f.write(f"Xsa_and{i} (VDD VSS SA_GRP{grp} SA_SUB{sub} "
                f"SA_EN{i}) and2\n")
    f.write("\n")

    # --- D. Per-Subarray Clock Gating ---
    f.write("// --- Per-Subarray Clock Gating ---\n")
    f.write("// CLK_GATED[i] = CLK_EN AND SA_EN[i]\n")
    for i in range(N_SUB):
        f.write(f"Xclk_g{i} (VDD VSS CLK_EN SA_EN{i} CLK_G{i}) and2\n")
    f.write("\n")

    # --- E. 64 Subarray Instances ---
    f.write("// --- 64 Pi-Model Subarray Instances ---\n")
    din_r = " ".join(f"DIN_R{i}" for i in range(DATA_W))
    dinb_r = " ".join(f"DINB_R{i}" for i in range(DATA_W))
    ra_r = " ".join(f"ADDR_R{i}" for i in range(4, 10))  # RA = ADDR[9:4]
    ca_r = " ".join(f"ADDR_R{i}" for i in range(4))       # CA = ADDR[3:0]

    for i in range(N_SUB):
        sdout = " ".join(f"SDOUT{i}_{b}" for b in range(DATA_W))
        f.write(f"Xsub{i} (VDD VSS CLK_G{i} W_EN_INT "
                f"{din_r} {dinb_r} {sdout} {ra_r} {ca_r}) pi_subarray\n")
    f.write("\n")

    # --- F. Global 6-Level Mux Tree (8-bit data bus) ---
    f.write(f"// --- Global Mux Tree ({N_MUX_LEVELS} levels) ---\n")
    f.write("// Routes selected subarray's DOUT to global output\n")
    f.write("// Select: ADDR_R[15:10] (SA address bits)\n\n")

    # For each data bit, build a 64:1 mux tree from 6 levels of 2:1 muxes.
    # Level 0: pairs subs 0&1, 2&3, ... → 32 outputs
    # Level 1: pairs those → 16 outputs
    # ...
    # Level 5: final 1 output
    #
    # Select signal at level k: ADDR_R[10+k]
    #
    # To keep element count manageable, we model 3 bit groups:
    # bit 0 (from BL_near), bit 7 (from BL_far), bits 1-6 (lumped from BL_mid)

    for bit_group, bit_label, m_val in [
        (0, "b0", 1), (7, "b7", 1), (1, "bm", 6)
    ]:
        f.write(f"// Bit {'0' if bit_group==0 else '7' if bit_group==7 else '1-6'}"
                f" mux chain{' (m=6 lumped)' if m_val > 1 else ''}\n")

        # Level 0: 32 muxes pairing adjacent subarrays
        prev_nodes = []
        for s in range(0, N_SUB, 2):
            node_out = f"GM{bit_label}_L0_{s//2}"
            node_outb = f"GMB{bit_label}_L0_{s//2}"
            in0 = f"SDOUT{s}_{bit_group}"
            in0b = f"SDOUT{s}_{bit_group}"  # same node (SA resolves BL)
            in1 = f"SDOUT{s+1}_{bit_group}"
            in1b = f"SDOUT{s+1}_{bit_group}"
            m_str = f" m={m_val}" if m_val > 1 else ""
            f.write(f"Xgm{bit_label}_L0_{s//2} (VDD VSS ADDR_R10 "
                    f"{in0} {in0b} {in1} {in1b} "
                    f"{node_out} {node_outb}) col_mux2{m_str}\n")
            prev_nodes.append((node_out, node_outb))

        # Levels 1-5
        for level in range(1, N_MUX_LEVELS):
            wp = wire_params[level - 1]  # wire RC from previous level
            new_nodes = []
            for j in range(0, len(prev_nodes), 2):
                n0, n0b = prev_nodes[j]
                n1, n1b = prev_nodes[j + 1]

                # Wire RC on inputs (from previous level output)
                w0 = f"GW{bit_label}_L{level}_{j//2}_0"
                w0b = f"GWB{bit_label}_L{level}_{j//2}_0"
                w1 = f"GW{bit_label}_L{level}_{j//2}_1"
                w1b = f"GWB{bit_label}_L{level}_{j//2}_1"
                ch = wp['C_half']
                if m_val > 1:
                    ch *= m_val
                r_w = wp['R'] / m_val if m_val > 1 else wp['R']

                f.write(f"C_{bit_label}_L{level}_{j//2}_0a "
                        f"({n0} 0) capacitor c={ch:.6e}\n")
                f.write(f"R_{bit_label}_L{level}_{j//2}_0 "
                        f"({n0} {w0}) resistor r={r_w:.6e}\n")
                f.write(f"C_{bit_label}_L{level}_{j//2}_0b "
                        f"({w0} 0) capacitor c={ch:.6e}\n")

                f.write(f"C_{bit_label}_L{level}_{j//2}_1a "
                        f"({n1} 0) capacitor c={ch:.6e}\n")
                f.write(f"R_{bit_label}_L{level}_{j//2}_1 "
                        f"({n1} {w1}) resistor r={r_w:.6e}\n")
                f.write(f"C_{bit_label}_L{level}_{j//2}_1b "
                        f"({w1} 0) capacitor c={ch:.6e}\n")

                # Mux
                node_out = f"GM{bit_label}_L{level}_{j//2}"
                node_outb = f"GMB{bit_label}_L{level}_{j//2}"
                sel = f"ADDR_R{10 + level}"
                m_str = f" m={m_val}" if m_val > 1 else ""
                f.write(f"Xgm{bit_label}_L{level}_{j//2} (VDD VSS {sel} "
                        f"{w0} {w0b} {w1} {w1b} "
                        f"{node_out} {node_outb}) col_mux2{m_str}\n")
                new_nodes.append((node_out, node_outb))
            prev_nodes = new_nodes
            f.write("\n")

        # Final output node for this bit group
        final_node = prev_nodes[0][0]
        if bit_group == 0:
            f.write(f"// Bit 0 global output: {final_node}\n")
        elif bit_group == 7:
            f.write(f"// Bit 7 global output: {final_node}\n")
        else:
            f.write(f"// Bits 1-6 global output: {final_node}\n")
        f.write("\n")

    # --- G. Output DFFs + OEN Gating ---
    f.write("// --- Output Stage ---\n")
    f.write("Xinv_clk_out (VDD VSS CLK CLK_FALLING) inv\n")

    # Map bit groups to output DFFs
    # Bit 0: from GMb0_L5_0
    # Bit 7: from GMb7_L5_0
    # Bits 1-6: from GMbm_L5_0 (all same lumped node)
    final_b0 = f"GMb0_L{N_MUX_LEVELS-1}_0"
    final_b7 = f"GMb7_L{N_MUX_LEVELS-1}_0"
    final_bm = f"GMbm_L{N_MUX_LEVELS-1}_0"

    for bit in range(DATA_W):
        if bit == 0:
            src = final_b0
        elif bit == 7:
            src = final_b7
        else:
            src = final_bm
        f.write(f"Xdff_gout{bit} (VDD VSS CLK_FALLING "
                f"{src} DOUT_PRE{bit}) dff\n")

    f.write("\n// OEN gating (active-low): OEN=0 drives output, OEN=1 high-Z\n")
    f.write("Xinv_oen (VDD VSS OEN OEN_B) inv\n")
    for bit in range(DATA_W):
        f.write(f"Xtg_oen{bit} (VDD VSS OEN_B "
                f"DOUT_PRE{bit} DOUT_PRE{bit} "
                f"DOUT{bit} DOUT{bit}) tg_pair\n")
    f.write("\n")

    # --- H. Initial Conditions ---
    f.write("// --- Initial Conditions ---\n")
    for i in range(N_SUB):
        f.write(f"ic Xsub{i}.Q_TL=0 Xsub{i}.QB_TL=1.1 "
                f"Xsub{i}.Q_TR=0 Xsub{i}.QB_TR=1.1 "
                f"Xsub{i}.Q_BL=0 Xsub{i}.QB_BL=1.1 "
                f"Xsub{i}.Q_BR=0 Xsub{i}.QB_BR=1.1 "
                f"Xsub{i}.mid_Q=0\n")
    f.write("\n")


def write_stimuli(f):
    """Write test stimuli for multi-subarray verification."""

    f.write("// ============================================================\n")
    f.write("// TEST STIMULI — 6 cycles (24ns)\n")
    f.write("// Cycle 0: Settle | Cycle 1: Idle (CEN=1)\n")
    f.write("// Cycle 2: Write 0xA5 to sub0/row0/word0\n")
    f.write("// Cycle 3: Write 0x5A to sub63/row63/word15\n")
    f.write("// Cycle 4: Read sub0/row0/word0 (expect 0xA5)\n")
    f.write("// Cycle 5: Read sub63/row63/word15 (expect 0x5A)\n")
    f.write("// ============================================================\n\n")

    # Clock
    f.write("V_CLK (CLK 0) vsource type=pulse val0=0 val1=1.1 "
            "period=4n delay=2n rise=0.01n fall=0.01n width=1.9n\n\n")

    # CEN: HIGH for cycle 1 (idle), LOW for cycles 2-5 (active)
    # DFF captures on rising edges at 2,6,10,14,18,22ns
    # CEN goes LOW at 9.4ns (before 10ns edge for cycle 2)
    f.write("V_CEN (CEN 0) vsource type=pwl wave=["
            "0 1.1 9.4n 1.1 9.5n 0]\n\n")

    # WEN: LOW=write for cycles 2,3; HIGH=read for cycles 4,5
    # Cycle 2 (10-14ns): write. Cycle 3 (14-18ns): write.
    # Cycle 4 (18-22ns): read. Cycle 5 (22-26ns... but we stop at 24): read.
    # WEN goes LOW at 9.4n, stays LOW through cycle 3, goes HIGH at 17.4n
    f.write("V_WEN (WEN 0) vsource type=pwl wave=["
            "0 1.1 9.4n 1.1 9.5n 0 17.4n 0 17.5n 1.1]\n\n")

    # OEN: always LOW (output enabled)
    f.write("V_OEN (OEN 0) vsource dc=0\n\n")

    # Address bus: 16 bits
    # Cycle 2: ADDR = 0x0000 (sub0, row0, word0)
    # Cycle 3: ADDR = 0xFC0F (sub63=0x3F<<10, row63=0x3F<<4, word15=0xF)
    #   = 0b1111_1100_0011_1111_1111 ... let me compute:
    #   SA=63 (bits 15:10) = 111111
    #   RA=63 (bits 9:4) = 111111
    #   CA=15 (bits 3:0) = 1111
    #   Total: 1111 1111 1111 1111 = 0xFFFF
    # Cycle 4: ADDR = 0x0000 (read back sub0)
    # Cycle 5: ADDR = 0xFFFF (read back sub63)

    # For cycles 2-3: ADDR transitions from 0x0000 to 0xFFFF at 13.5n
    # For cycles 4-5: ADDR transitions from 0x0000 to 0xFFFF at 21.5n

    for i in range(ADDR_W):
        # Bits that are 0 for sub0/row0/word0 and 1 for sub63/row63/word15
        # All 16 bits: 0 in write1/read1, 1 in write2/read2
        f.write(f"V_A{i} (ADDR{i} 0) vsource type=pwl wave=["
                f"0 0 13.4n 0 13.5n 1.1 17.4n 1.1 17.5n 0 "
                f"21.4n 0 21.5n 1.1]\n")
    f.write("\n")

    # Data bus: 0xA5 = 10100101 for write1, 0x5A = 01011010 for write2
    a5_bits = [1, 0, 1, 0, 0, 1, 0, 1]  # LSB first: bit0=1,bit1=0,...
    x5a_bits = [0, 1, 0, 1, 1, 0, 1, 0]

    for i in range(DATA_W):
        v1 = 1.1 if a5_bits[i] else 0
        v2 = 1.1 if x5a_bits[i] else 0
        f.write(f"V_D{i} (DIN{i} 0) vsource type=pwl wave=["
                f"0 0 9.4n 0 9.5n {v1} 13.4n {v1} 13.5n {v2}]\n")
    f.write("\n")


def write_ocean_script(filepath):
    """Generate Ocean verification script."""
    with open(filepath, 'w') as f:
        f.write(";; 64KB SRAM Macro Verification\n\n")
        f.write("simulator( 'spectre )\n")
        f.write('design( "netlist" )\n')
        f.write('resultsDir( "./results" )\n\n')

        f.write("analysis( 'tran ?start 0 ?stop 24n ?step 0.01n )\n\n")

        f.write(';; Save key signals\n')
        f.write('save( \'i "V0:p" )\n')
        f.write('save( \'v "CLK" "CEN" "WEN" "CLK_EN" )\n')
        f.write('save( \'v "CLK_G0" "CLK_G63" "SA_EN0" "SA_EN63" )\n')
        f.write('save( \'v "W_EN_INT" )\n')
        for i in range(DATA_W):
            f.write(f'save( \'v "DOUT{i}" "DOUT_PRE{i}" )\n')
        f.write('save( \'v "Xsub0.WL0" "Xsub0.BL_n" "Xsub0.Q_TL" )\n')
        f.write('save( \'v "Xsub63.WL0" "Xsub63.BL_n" "Xsub63.Q_TL" )\n')
        f.write("run()\n\n")

        f.write("selectResults('tran)\n\n")

        # Energy
        f.write('i_vdd = abs(i("V0:p"))\n')
        f.write("p_vdd = 1.1 * i_vdd\n\n")
        f.write("E_idle = integ(clip(p_vdd 4n 8n))\n")
        f.write("E_write1 = integ(clip(p_vdd 8n 12n))\n")
        f.write("E_write2 = integ(clip(p_vdd 12n 16n))\n")
        f.write("E_read1 = integ(clip(p_vdd 16n 20n))\n")
        f.write("E_read2 = integ(clip(p_vdd 20n 24n))\n\n")

        # Functional check: bit 0 of 0xA5 = 1
        f.write(';; Functional check: read1 should return 0xA5\n')
        f.write('r1_b0 = value(v("DOUT0") 19.5n)\n')
        f.write('r1_b7 = value(v("DOUT7") 19.5n)\n')
        f.write(';; 0xA5 bit0=1, bit7=1\n')
        f.write('if( r1_b0 > 0.9 && r1_b7 > 0.9 then\n')
        f.write('    func_ok = 1\n')
        f.write('else\n')
        f.write('    func_ok = 0\n')
        f.write(')\n\n')

        f.write('printf("###E_IDLE=%g\\n" E_idle)\n')
        f.write('printf("###E_WRITE1=%g\\n" E_write1)\n')
        f.write('printf("###E_WRITE2=%g\\n" E_write2)\n')
        f.write('printf("###E_READ1=%g\\n" E_read1)\n')
        f.write('printf("###E_READ2=%g\\n" E_read2)\n')
        f.write('printf("###FUNC_OK=%d\\n" func_ok)\n')
        f.write('printf("###DOUT0_READ1=%g\\n" r1_b0)\n')
        f.write('printf("###DOUT7_READ1=%g\\n" r1_b7)\n\n')
        f.write("exit()\n")


def main():
    out_dir = os.path.expanduser("~/test01/sram_64kb")
    os.makedirs(out_dir, exist_ok=True)

    wire_params = compute_wire_params()

    print("=" * 60)
    print("64KB SRAM Macro Generator")
    print(f"{N_SUB} subarrays × {ROWS}×{COLS}, {DATA_W}-bit word")
    print(f"Address: {ADDR_W} bits (SA={SA_BITS} RA={RA_BITS} CA={CA_BITS})")
    print(f"Global mux: {N_MUX_LEVELS} levels")
    print("=" * 60)

    # Generate netlist
    netlist_path = os.path.join(out_dir, "netlist")
    with open(netlist_path, 'w') as f:
        write_top_level(f, wire_params)
        write_stimuli(f)

    # Generate Ocean script
    write_ocean_script(os.path.join(out_dir, "sim.ocn"))

    # Create Ocean auxiliary files
    with open(os.path.join(out_dir, "netlistHeader"), 'w') as hf:
        hf.write("simulator lang=spectre\nglobal 0\n")
    for aux in ["netlistFooter", ".modelFiles", ".stimulusFile",
                ".designVariables", ".thermalNode",
                ".specialFilesInclude", ".definitionFiles"]:
        open(os.path.join(out_dir, aux), 'w').close()
    with open(os.path.join(out_dir, ".controlStatements"), 'w') as cf:
        cf.write("simulatorOptions options reltol=1e-3 vabstol=1e-6 "
                 "iabstol=1e-12 temp=27 tnom=27 gmin=1e-12 "
                 "maxnotes=5 maxwarns=5\n")
    os.makedirs(os.path.join(out_dir, "results"), exist_ok=True)

    # Symlink sram_lib.inc
    lib_src = os.path.abspath(os.path.expanduser("~/test01/sram_lib.inc"))
    lib_dst = os.path.join(out_dir, "sram_lib.inc")
    if os.path.islink(lib_dst):
        os.unlink(lib_dst)
    if not os.path.exists(lib_dst):
        os.symlink(lib_src, lib_dst)

    print(f"\nGenerated: {out_dir}/")
    print(f"  netlist: {os.path.getsize(netlist_path)} bytes")
    print(f"  sim.ocn: Ocean verification script")
    print(f"\nRun: source ~/localVLSIsource && cd {out_dir} && "
          f"ocean -nograph -log sim.log -replay sim.ocn")


if __name__ == "__main__":
    main()
