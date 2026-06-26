#!/usr/bin/env python3
"""
build_subarray_sweep_v2.py — Revised subarray size sweep.

Changes from v1 (build_pi_sweep.py):
  1. REMOVED intermediate column access transistor model — the lumped m=N
     transistor + single-node storage cap caused nonlinear energy artifacts
     (128x256 and 256x256 showed 5x anomalous spikes). Intermediate columns
     only affect the accessed column through WL loading (already in C_wl).
  2. Added asymmetric configs to separate row vs column effects.
  3. Measures access DELAY in Spectre (CLK rise → DATA_OUT crossing VDD/2)
     instead of relying on analytical Elmore delay.
  4. Computes EDP from Spectre-measured energy × Spectre-measured delay.
"""

import os
import math

# ============================================================
# FreePDK45 Parameters
# ============================================================

VDD = 1.1
CELL_WIDTH  = 0.37e-6   # along wordline (µm)
CELL_HEIGHT = 0.65e-6   # along bitline (µm)

R_WL_PER_CELL = 0.38 * (CELL_WIDTH / 65e-9)   # Ω per cell pitch
R_BL_PER_CELL = 0.25 * (CELL_HEIGHT / 70e-9)   # Ω per cell pitch
C_WL_PER_CELL = 0.13e-15   # F per cell (wire + gate cap)
C_BL_PER_CELL = 0.18e-15   # F per cell (wire + diffusion cap)
C_DBL_PER_ROW = 85e-15 / 64  # dummy bitline cap scales with rows

# Metal4 for global mux routing
R_GLOBAL_PER_UM = 0.25 / 0.14   # Ω/µm
C_GLOBAL_PER_UM = 0.2e-15       # F/µm
PERIPHERAL_OVERHEAD = 1.3        # area overhead factor for peripherals

NMOS_INC = '/net/hawksbill.ece.Virginia.EDU/hawkdata1/scratch/plato/app/lib/freepdk45/trunk/ncsu_basekit/models/hspice/tran_models/models_nom/NMOS_VTL.inc'
PMOS_INC = '/net/hawksbill.ece.Virginia.EDU/hawkdata1/scratch/plato/app/lib/freepdk45/trunk/ncsu_basekit/models/hspice/tran_models/models_nom/PMOS_VTL.inc'

TOTAL_BITS = 64 * 1024 * 8   # 64KB = 524,288 bits
DATA_WIDTH = 8

# Focus on large-subarray regime + asymmetric configs
CONFIGS = [
    # (rows, cols) — must divide evenly into TOTAL_BITS
    (512, 512),    #   2 subs, 1 mux level
    (256, 512),    #   4 subs, 2 mux levels — halve WL vs 512x512
    (512, 256),    #   4 subs, 2 mux levels — halve BL vs 512x512
    (256, 256),    #   8 subs, 3 mux levels
    (128, 512),    #   8 subs, 3 mux levels — short WL, long BL
    (512, 128),    #   8 subs, 3 mux levels — long BL, short WL
    (128, 256),    #  16 subs, 4 mux levels
    (256, 128),    #  16 subs, 4 mux levels — swapped aspect
    (128, 128),    #  32 subs, 5 mux levels
    (64,  256),    #  32 subs, 5 mux levels — very short BL
    (64,  128),    #  64 subs, 6 mux levels — old "optimal"
    (64,   64),    # 128 subs, 7 mux levels
    (32,   64),    # 256 subs, 8 mux levels
]


def compute_pi_params(rows, cols):
    """Compute pi-model RC parameters for a subarray."""
    # WL pi-model: distributed RC across (cols-2) intermediate cells
    n_wl_inter = max(cols - 2, 0)
    R_wl = R_WL_PER_CELL * n_wl_inter
    C_wl_half = C_WL_PER_CELL * n_wl_inter / 2.0

    # BL pi-model: distributed RC across (rows-2) intermediate cells
    n_bl_inter = max(rows - 2, 0)
    R_bl = R_BL_PER_CELL * n_bl_inter
    C_bl_half = C_BL_PER_CELL * n_bl_inter / 2.0

    # BL total cap for one column (used for extra-bit paths)
    C_bl_per_col = C_BL_PER_CELL * rows

    # Dummy bitline cap (scales with rows for self-timing)
    C_dbl = C_DBL_PER_ROW * rows

    # Number of subarrays and mux levels
    n_sub = TOTAL_BITS // (rows * cols)
    n_levels = int(math.log2(n_sub)) if n_sub > 1 else 0

    # Global mux tree wire lengths (alternating X and Y directions)
    n_lx = (n_levels + 1) // 2
    n_ly = n_levels // 2
    sub_w = cols * CELL_WIDTH * PERIPHERAL_OVERHEAD
    sub_h = rows * CELL_HEIGHT * PERIPHERAL_OVERHEAD

    wire_params = []
    for k in range(n_lx):
        wl = 2**k * sub_w
        wl_um = wl * 1e6
        wire_params.append({
            'R': R_GLOBAL_PER_UM * wl_um,
            'C_half': C_GLOBAL_PER_UM * wl_um / 2.0,
        })
    for k in range(n_ly):
        wl = 2**k * sub_h
        wl_um = wl * 1e6
        wire_params.append({
            'R': R_GLOBAL_PER_UM * wl_um,
            'C_half': C_GLOBAL_PER_UM * wl_um / 2.0,
        })

    return {
        'R_wl': R_wl, 'C_wl_half': C_wl_half,
        'R_bl': R_bl, 'C_bl_half': C_bl_half,
        'C_bl_per_col': C_bl_per_col,
        'C_dbl': C_dbl,
        'n_sub': n_sub, 'n_mux_levels': n_levels,
        'wire_params': wire_params,
    }


def generate_netlist(rows, cols, params, filepath):
    """Generate Spectre netlist for one subarray configuration."""
    n_levels = params['n_mux_levels']
    extra_bits = DATA_WIDTH - 1

    with open(filepath, 'w') as f:
        f.write(f"// Pi-Model SRAM v2: {rows}x{cols}, {params['n_sub']} subs, "
                f"{n_levels} mux levels, {DATA_WIDTH}-bit bus\n")
        f.write(f"// No intermediate column access transistors (artifact fix)\n\n")

        f.write(f'include "{NMOS_INC}"\n')
        f.write(f'include "{PMOS_INC}"\n')
        f.write('include "sram_lib.inc"\n\n')

        f.write("V0 (vdd! 0) vsource dc=1.1\n")
        f.write("V1 (gnd! 0) vsource dc=0\n\n")

        # === Self-Timing (write-aware) ===
        # sram_ctrl outputs raw SA_EN and WL_EN. We gate them:
        #   - SA disabled during write: SA_EN_G = SA_EN_RAW AND NOT(W_EN)
        #   - WL stays active during write: WL_EN_G = CLK AND NAND(NOT(W_EN), SA_EN_RAW)
        f.write("// --- Self-Timing (write-aware gating) ---\n")
        f.write("Xctrl (vdd! gnd! CLK DBL PRE_B WL_EN_RAW SA_EN_RAW) sram_ctrl\n")
        f.write("Xdummy (vdd! gnd! WL_EN_RAW DBL) dummy_cell\n")
        f.write(f"C_DBL (DBL 0) capacitor c={params['C_dbl']:.6e}\n\n")

        # Write-aware gating: disable SA during write, keep WL active
        f.write("// Write-aware control gating\n")
        f.write("Xinv_wen_g (vdd! gnd! W_EN W_EN_B_G) inv\n")
        f.write("// SA gated off during write\n")
        f.write("Xand_sa_g (vdd! gnd! SA_EN_RAW W_EN_B_G SA_EN) and2\n")
        f.write("// WL stays active during write: NAND(NOT(W_EN), SA_EN_RAW)\n")
        f.write("// When W_EN=1: output=1 (keep WL). When W_EN=0: output=NOT(SA_EN_RAW)\n")
        f.write("Xnand_wl_k (vdd! gnd! W_EN_B_G SA_EN_RAW WL_KEEP) nand2\n")
        f.write("Xand_wl_g (vdd! gnd! CLK WL_KEEP WL_EN) and2\n\n")

        # === WL Driver ===
        f.write("Xwl_buf1 (vdd! gnd! WL_EN WL_EN_B) inv\n")
        f.write("Xwl_buf2 (vdd! gnd! WL_EN_B WL_near) inv\n\n")

        # === 4 Corner Cells ===
        f.write("// --- 4 Corner Bit Cells ---\n")
        f.write("Xbit_TL (vdd! gnd! WL_near BL_near BLB_near Q_TL QB_TL) sram6t\n")
        f.write("Xbit_TR (vdd! gnd! WL_far BL_far BLB_far Q_TR QB_TR) sram6t\n")
        f.write("Xbit_BL (vdd! gnd! gnd! BL_near_bot BLB_near_bot Q_BL QB_BL) sram6t\n")
        f.write("Xbit_BR (vdd! gnd! gnd! BL_far_bot BLB_far_bot Q_BR QB_BR) sram6t\n\n")

        # === WL Pi-Model ===
        if params['R_wl'] > 0:
            f.write(f"C_wl_L (WL_near 0) capacitor c={params['C_wl_half']:.6e}\n")
            f.write(f"R_wl (WL_near WL_far) resistor r={params['R_wl']:.6e}\n")
            f.write(f"C_wl_R (WL_far 0) capacitor c={params['C_wl_half']:.6e}\n\n")
        else:
            f.write("V_wl_short (WL_far WL_near) vsource dc=0\n\n")

        # === BL Pi-Models (near and far columns) ===
        if params['R_bl'] > 0:
            for pfx, bl, blb, bl2, blb2 in [
                ("n", "BL_near", "BLB_near", "BL_near_bot", "BLB_near_bot"),
                ("f", "BL_far",  "BLB_far",  "BL_far_bot",  "BLB_far_bot"),
            ]:
                f.write(f"C_bl_{pfx}T ({bl} 0) capacitor c={params['C_bl_half']:.6e}\n")
                f.write(f"R_bl_{pfx} ({bl} {bl2}) resistor r={params['R_bl']:.6e}\n")
                f.write(f"C_bl_{pfx}B ({bl2} 0) capacitor c={params['C_bl_half']:.6e}\n")
                f.write(f"C_blb_{pfx}T ({blb} 0) capacitor c={params['C_bl_half']:.6e}\n")
                f.write(f"R_blb_{pfx} ({blb} {blb2}) resistor r={params['R_bl']:.6e}\n")
                f.write(f"C_blb_{pfx}B ({blb2} 0) capacitor c={params['C_bl_half']:.6e}\n")
            f.write("\n")
        else:
            f.write("V_bl_n_s (BL_near_bot BL_near) vsource dc=0\n")
            f.write("V_blb_n_s (BLB_near_bot BLB_near) vsource dc=0\n")
            f.write("V_bl_f_s (BL_far_bot BL_far) vsource dc=0\n")
            f.write("V_blb_f_s (BLB_far_bot BLB_far) vsource dc=0\n\n")

        # === NO intermediate column access transistor model ===
        # v1 had lumped m=N access transistors on a single BL_mid node, which
        # caused nonlinear energy artifacts. In reality, intermediate columns
        # have independent BLs; their precharge energy is identical every cycle
        # and cancels in net energy. Their WL loading is already in C_wl.
        f.write(f"// Intermediate columns: WL loading in C_wl, no BL model (v2 fix)\n\n")

        # === Subarray Peripherals (bit 0: real data path) ===
        f.write("// --- Subarray Peripherals (bit 0: real data path) ---\n")
        f.write("Xpre_near (vdd! PRE_B BL_near BLB_near) precharge\n")
        f.write("Xpre_far (vdd! PRE_B BL_far BLB_far) precharge\n")
        f.write("Xwr (gnd! W_EN DATA DATAB BL_near BLB_near) write_driver\n")
        f.write("Xsa (vdd! gnd! SA_EN BL_near BLB_near) sense_amp\n\n")

        # === Subarray Peripherals (bits 1-7: lumped parallel paths) ===
        f.write(f"// --- Subarray Peripherals (bits 1-{DATA_WIDTH-1}: "
                f"lumped {extra_bits} parallel paths) ---\n")
        cbl = params['C_bl_per_col']
        f.write(f"C_bl_ex (BL_ex 0) capacitor c={cbl:.6e}\n")
        f.write(f"C_blb_ex (BLB_ex 0) capacitor c={cbl:.6e}\n")
        if params['R_bl'] > 0:
            f.write(f"C_bl_exT (BL_ex 0) capacitor c={params['C_bl_half']:.6e}\n")
            f.write(f"R_bl_ex (BL_ex BL_ex_bot) resistor r={params['R_bl']:.6e}\n")
            f.write(f"C_bl_exB (BL_ex_bot 0) capacitor c={params['C_bl_half']:.6e}\n")
            f.write(f"C_blb_exT (BLB_ex 0) capacitor c={params['C_bl_half']:.6e}\n")
            f.write(f"R_blb_ex (BLB_ex BLB_ex_bot) resistor r={params['R_bl']:.6e}\n")
            f.write(f"C_blb_exB (BLB_ex_bot 0) capacitor c={params['C_bl_half']:.6e}\n")
        f.write(f"Xpre_ex (vdd! PRE_B BL_ex BLB_ex) precharge m={extra_bits}\n")
        f.write(f"Xsa_ex (vdd! gnd! SA_EN BL_ex BLB_ex) sense_amp m={extra_bits}\n")
        f.write(f"Xwr_ex (gnd! W_EN DATA DATAB BL_ex BLB_ex) write_driver m={extra_bits}\n\n")

        # === Input Registers ===
        f.write("Xdff_wen (vdd! gnd! CLK EXT_W_EN W_EN) dff\n")
        f.write("Xdff_data (vdd! gnd! CLK EXT_DATA DATA) dff\n")
        # Strong DATAB driver: buffer chain isolates DATAB from write driver
        # back-current (BLB→M2→DATAB). Final stage m=8 overwhelms 360nm pass.
        f.write("Xinv_datab1 (vdd! gnd! DATA DATAB_PRE) inv m=2\n")
        f.write("Xinv_datab2 (vdd! gnd! DATAB_PRE DATA_BUF) inv m=4\n")
        f.write("Xinv_datab3 (vdd! gnd! DATA_BUF DATAB) inv m=8\n\n")

        # === Global Mux Tree ===
        if n_levels > 0:
            f.write(f"// --- Global Mux Tree: {n_levels} levels x {DATA_WIDTH} bits ---\n\n")

            # Address DFFs
            for i in range(n_levels):
                f.write(f"Xdff_ga{i} (vdd! gnd! CLK gnd! GA{i}) dff\n")
            f.write("\n")

            # Bit 0 mux chain
            f.write("// Bit 0 mux chain (real data from SA)\n")
            prev0 = "BL_near"
            prevb0 = "BLB_near"

            for k in range(n_levels):
                wp = params['wire_params'][k]
                g = f"BL_g{k}"; gb = f"BLB_g{k}"
                d = f"BL_d{k}"; db = f"BLB_d{k}"

                f.write(f"C_d{k} ({d} 0) capacitor c=1e-15\n")
                f.write(f"C_db{k} ({db} 0) capacitor c=1e-15\n")
                f.write(f"Xgm{k} (vdd! gnd! gnd! {prev0} {prevb0} "
                        f"{d} {db} {g} {gb}) col_mux2\n")

                nxt = f"BL_w{k}" if k < n_levels - 1 else "BL_global"
                nxtb = f"BLB_w{k}" if k < n_levels - 1 else "BLB_global"

                f.write(f"C_w{k}a ({g} 0) capacitor c={wp['C_half']:.6e}\n")
                f.write(f"R_w{k} ({g} {nxt}) resistor r={wp['R']:.6e}\n")
                f.write(f"C_w{k}b ({nxt} 0) capacitor c={wp['C_half']:.6e}\n")
                f.write(f"C_wb{k}a ({gb} 0) capacitor c={wp['C_half']:.6e}\n")
                f.write(f"R_wb{k} ({gb} {nxtb}) resistor r={wp['R']:.6e}\n")
                f.write(f"C_wb{k}b ({nxtb} 0) capacitor c={wp['C_half']:.6e}\n\n")

                prev0, prevb0 = nxt, nxtb

            # Bits 1-7 mux chain
            f.write(f"// Bits 1-{DATA_WIDTH-1} mux chain "
                    f"({extra_bits} parallel)\n")
            prev_e = "BL_ex"
            prevb_e = "BLB_ex"

            for k in range(n_levels):
                wp = params['wire_params'][k]
                g = f"BL_eg{k}"; gb = f"BLB_eg{k}"
                d = f"BL_ed{k}"; db = f"BLB_ed{k}"

                f.write(f"C_ed{k} ({d} 0) capacitor c=1e-15\n")
                f.write(f"C_edb{k} ({db} 0) capacitor c=1e-15\n")
                f.write(f"Xegm{k} (vdd! gnd! gnd! {prev_e} {prevb_e} "
                        f"{d} {db} {g} {gb}) col_mux2 m={extra_bits}\n")

                nxt = f"BL_ew{k}" if k < n_levels - 1 else "BL_ex_global"
                nxtb = f"BLB_ew{k}" if k < n_levels - 1 else "BLB_ex_global"

                c7 = wp['C_half'] * extra_bits
                r7 = wp['R'] / extra_bits
                f.write(f"C_ew{k}a ({g} 0) capacitor c={c7:.6e}\n")
                f.write(f"R_ew{k} ({g} {nxt}) resistor r={r7:.6e}\n")
                f.write(f"C_ew{k}b ({nxt} 0) capacitor c={c7:.6e}\n")
                f.write(f"C_ewb{k}a ({gb} 0) capacitor c={c7:.6e}\n")
                f.write(f"R_ewb{k} ({gb} {nxtb}) resistor r={r7:.6e}\n")
                f.write(f"C_ewb{k}b ({nxtb} 0) capacitor c={c7:.6e}\n\n")

                prev_e, prevb_e = nxt, nxtb

            data_out = "BL_global"
        else:
            data_out = "BL_near"

        # === Output Register ===
        f.write("Xinv_clk_out (vdd! gnd! CLK CLK_FALLING) inv\n")
        f.write(f"Xdff_out (vdd! gnd! CLK_FALLING {data_out} DATA_OUT) dff\n\n")

        # === Initial Conditions ===
        f.write("ic Q_TL=0 QB_TL=1.1 Q_TR=0 QB_TR=1.1 "
                "Q_BL=0 QB_BL=1.1 Q_BR=0 QB_BR=1.1\n\n")

        # === Stimuli (16ns: settle, idle, write, read) ===
        f.write("// --- Stimuli (16ns: 4 cycles @ 4ns) ---\n")
        f.write("// Cycle 0 (0-4ns):  Settle\n")
        f.write("// Cycle 1 (4-8ns):  Idle (baseline)\n")
        f.write("// Cycle 2 (8-12ns): Write '1'\n")
        f.write("// Cycle 3 (12-16ns): Read back\n")
        f.write("V_CLK (CLK 0) vsource type=pulse val0=0 val1=1.1 "
                "period=4n delay=2n rise=0.01n fall=0.01n width=1.9n\n\n")
        f.write("V_WEN (EXT_W_EN 0) vsource type=pwl wave=["
                "0 0 9.4n 0 9.5n 1.1 13.4n 1.1 13.5n 0]\n")
        f.write("V_DATA (EXT_DATA 0) vsource type=pwl wave=["
                "0 0 9.4n 0 9.5n 1.1]\n")


def generate_ocean_script(rows, cols, params, filepath):
    """Generate Ocean script with energy AND delay measurement."""
    n_sub = params['n_sub']
    n_levels = params['n_mux_levels']
    bits = rows * cols

    with open(filepath, 'w') as f:
        f.write(f";; Pi-Model v2: {rows}x{cols}, {n_sub} subs, "
                f"{n_levels} mux x {DATA_WIDTH} bits\n\n")

        f.write('simulator( \'spectre )\n')
        f.write('design( "netlist" )\n')
        f.write('resultsDir( "./results" )\n\n')

        f.write("analysis( 'tran ?start 0 ?stop 16n ?step 0.01n )\n\n")

        f.write('save( \'i "V0:p" )\n')
        f.write('save( \'v "CLK" "PRE_B" "WL_near" "SA_EN" "W_EN" )\n')
        f.write('save( \'v "BL_near" "BLB_near" "Q_TL" "QB_TL" '
                '"DATA_OUT" "DBL" )\n')
        if n_levels > 0:
            f.write('save( \'v "BL_global" )\n')
        f.write("run()\n\n")

        f.write("selectResults('tran)\n\n")

        # --- Energy measurements ---
        f.write('i_vdd = abs(i("V0:p"))\n')
        f.write("p_vdd = 1.1 * i_vdd\n\n")

        f.write("E_idle = integ(clip(p_vdd 4n 8n))\n")
        f.write("E_write_raw = integ(clip(p_vdd 8n 12n))\n")
        f.write("E_read_raw = integ(clip(p_vdd 12n 16n))\n\n")

        f.write("E_write_net = E_write_raw - E_idle\n")
        f.write("E_read_net = E_read_raw - E_idle\n\n")

        # --- Delay measurement ---
        # CLK rises at exactly 14.0ns. Sample DATA_OUT at fine intervals
        # to find when it crosses 0.55V (binary search via sampling).
        f.write(";; Access delay: sample DATA_OUT to find VDD/2 crossing\n")
        f.write("t_access = -1\n")
        f.write('d_14_0 = value(v("DATA_OUT") 14.0n)\n')
        f.write('d_14_2 = value(v("DATA_OUT") 14.2n)\n')
        f.write('d_14_4 = value(v("DATA_OUT") 14.4n)\n')
        f.write('d_14_6 = value(v("DATA_OUT") 14.6n)\n')
        f.write('d_14_8 = value(v("DATA_OUT") 14.8n)\n')
        f.write('d_15_0 = value(v("DATA_OUT") 15.0n)\n')
        f.write('d_15_2 = value(v("DATA_OUT") 15.2n)\n')
        f.write('d_15_4 = value(v("DATA_OUT") 15.4n)\n')
        f.write(';; Find first sample > 0.55V, interpolate\n')
        f.write('if( d_14_2 > 0.55 then t_access = (14.2 - 14.0) * 1000\n')
        f.write('else if( d_14_4 > 0.55 then t_access = (14.4 - 14.0) * 1000\n')
        f.write('else if( d_14_6 > 0.55 then t_access = (14.6 - 14.0) * 1000\n')
        f.write('else if( d_14_8 > 0.55 then t_access = (14.8 - 14.0) * 1000\n')
        f.write('else if( d_15_0 > 0.55 then t_access = (15.0 - 14.0) * 1000\n')
        f.write('else if( d_15_2 > 0.55 then t_access = (15.2 - 14.0) * 1000\n')
        f.write('else if( d_15_4 > 0.55 then t_access = (15.4 - 14.0) * 1000\n')
        f.write('else t_access = -1\n')
        f.write(')))))))\n\n')

        # --- Functional check ---
        f.write('read_val = value(v("DATA_OUT") 15.5n)\n')
        f.write("if( read_val > 0.9 then\n")
        f.write("    func_ok = 1\n")
        f.write("else\n")
        f.write("    func_ok = 0\n")
        f.write(")\n\n")

        # --- BL differential at ~14.5ns (approx SA time) ---
        f.write(';; BL differential at 14.5ns (approximate SA fire time)\n')
        f.write('bl_at_sa = value(v("BL_near") 14.5n)\n')
        f.write('blb_at_sa = value(v("BLB_near") 14.5n)\n')
        f.write('bl_diff = (bl_at_sa - blb_at_sa) * 1e3\n\n')

        # --- Debug: Q_TL after write (should be 1.1V if write succeeded) ---
        f.write('q_after_write = value(v("Q_TL") 13.0n)\n')
        f.write('bl_at_15 = value(v("BL_near") 15.0n)\n')
        f.write('blb_at_15 = value(v("BLB_near") 15.0n)\n\n')

        # --- Output ---
        f.write('printf("###ENERGY_IDLE=%g\\n" E_idle)\n')
        f.write('printf("###ENERGY_WRITE_RAW=%g\\n" E_write_raw)\n')
        f.write('printf("###ENERGY_READ_RAW=%g\\n" E_read_raw)\n')
        f.write('printf("###ENERGY_WRITE_NET=%g\\n" E_write_net)\n')
        f.write('printf("###ENERGY_READ_NET=%g\\n" E_read_net)\n')
        f.write('printf("###ACCESS_DELAY_PS=%g\\n" t_access)\n')
        f.write('printf("###BL_DIFF_MV=%g\\n" bl_diff)\n')
        f.write('printf("###READ_VAL=%g\\n" read_val)\n')
        f.write('printf("###Q_AFTER_WRITE=%g\\n" q_after_write)\n')
        f.write('printf("###BL_AT_15NS=%g\\n" bl_at_15)\n')
        f.write('printf("###BLB_AT_15NS=%g\\n" blb_at_15)\n')
        f.write('printf("###FUNC_OK=%d\\n" func_ok)\n')
        f.write(f'printf("###CONFIG={rows},{cols},{bits},{n_sub}\\n")\n\n')
        f.write("exit()\n")


def main():
    base_dir = os.path.expanduser("~/test01/sweep_v2")
    os.makedirs(base_dir, exist_ok=True)
    lib_src = os.path.abspath(os.path.expanduser("~/test01/sram_lib.inc"))

    print("=" * 60)
    print("Subarray Sweep v2 (no intermediate column artifacts)")
    print(f"Target: {TOTAL_BITS // 8 // 1024} KB, {DATA_WIDTH}-bit data bus")
    print(f"Configs: {len(CONFIGS)}")
    print("=" * 60)

    for rows, cols in CONFIGS:
        bits = rows * cols
        n_sub = TOTAL_BITS // bits
        tag = f"{rows}x{cols}"
        print(f"\n--- {tag} ({bits:,} bits, {n_sub} subs) ---")

        config_dir = os.path.join(base_dir, tag)
        os.makedirs(config_dir, exist_ok=True)

        params = compute_pi_params(rows, cols)
        n = params['n_mux_levels']
        twc = sum(wp['C_half'] * 2 for wp in params['wire_params'])

        print(f"  WL: R={params['R_wl']:.0f} Ω, C={params['C_wl_half']*2*1e15:.1f} fF")
        print(f"  BL: R={params['R_bl']:.0f} Ω, C={params['C_bl_half']*2*1e15:.1f} fF")
        print(f"  Mux: {n} levels, wire cap: {twc*1e15:.1f} fF/bit")

        # Symlink sram_lib.inc
        lib_dst = os.path.join(config_dir, "sram_lib.inc")
        if os.path.islink(lib_dst):
            os.unlink(lib_dst)
        if not os.path.exists(lib_dst):
            os.symlink(lib_src, lib_dst)

        # Ocean aux files
        with open(os.path.join(config_dir, "netlistHeader"), 'w') as hf:
            hf.write("simulator lang=spectre\nglobal 0\n")
        for aux in ["netlistFooter", ".modelFiles", ".stimulusFile",
                     ".designVariables", ".thermalNode",
                     ".specialFilesInclude", ".definitionFiles"]:
            open(os.path.join(config_dir, aux), 'w').close()
        with open(os.path.join(config_dir, ".controlStatements"), 'w') as cf:
            cf.write("simulatorOptions options reltol=1e-3 vabstol=1e-6 "
                     "iabstol=1e-12 temp=27 tnom=27 gmin=1e-12 "
                     "maxnotes=5 maxwarns=5\n")
        os.makedirs(os.path.join(config_dir, "results"), exist_ok=True)

        generate_netlist(rows, cols, params,
                         os.path.join(config_dir, "netlist"))
        generate_ocean_script(rows, cols, params,
                              os.path.join(config_dir, "sim.ocn"))
        print(f"  -> {config_dir}/")

    print(f"\nAll {len(CONFIGS)} configs generated.")
    print(f"Run: bash ~/test01/run_sweep_v2.sh")


if __name__ == "__main__":
    main()
