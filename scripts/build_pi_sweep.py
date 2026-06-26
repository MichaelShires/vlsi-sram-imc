#!/usr/bin/env python3
"""
build_pi_sweep.py v3 - Pi-model SRAM subarray sweep with 8-bit mux tree.

Models:
  - Subarray: 4 corner cells + pi-RC on WL/BL + intermediate column loading
  - Global overhead: log2(N_sub) levels of col_mux2 × 8 data bits + wire RC
  - 8-bit data bus: bit 0 real path + bits 1-7 lumped parallel chain
  - Extended sim (16ns) for settled idle baseline
"""

import os
import math

# ============================================================
# FreePDK45 Parameters
# ============================================================

VDD = 1.1
CELL_WIDTH  = 0.37e-6   # along wordline
CELL_HEIGHT = 0.65e-6   # along bitline

R_WL_PER_CELL = 0.38 * (CELL_WIDTH / 65e-9)
R_BL_PER_CELL = 0.25 * (CELL_HEIGHT / 70e-9)
C_WL_PER_CELL = 0.13e-15
C_BL_PER_CELL = 0.18e-15
C_DBL_PER_ROW = 85e-15 / 64

# Metal4 for global routing
R_GLOBAL_PER_UM = 0.25 / 0.14
C_GLOBAL_PER_UM = 0.2e-15
PERIPHERAL_OVERHEAD = 1.3

NMOS_INC = '/net/hawksbill.ece.Virginia.EDU/hawkdata1/scratch/plato/app/lib/freepdk45/trunk/ncsu_basekit/models/hspice/tran_models/models_nom/NMOS_VTL.inc'
PMOS_INC = '/net/hawksbill.ece.Virginia.EDU/hawkdata1/scratch/plato/app/lib/freepdk45/trunk/ncsu_basekit/models/hspice/tran_models/models_nom/PMOS_VTL.inc'

TOTAL_BITS = 64 * 1024 * 8
DATA_WIDTH = 8  # byte-wide access

CONFIGS = [
    (32,   32),
    (32,   64),
    (64,   64),
    (64,  128),
    (128, 128),
    (128, 256),
    (256, 256),
    (256, 512),
    (512, 512),
]


def compute_pi_params(rows, cols):
    n_wl_inter = max(cols - 2, 0)
    R_wl = R_WL_PER_CELL * n_wl_inter
    C_wl_half = C_WL_PER_CELL * n_wl_inter / 2.0

    n_bl_inter = max(rows - 2, 0)
    R_bl = R_BL_PER_CELL * n_bl_inter
    C_bl_half = C_BL_PER_CELL * n_bl_inter / 2.0

    C_bl_per_col = C_BL_PER_CELL * rows
    C_dbl = C_DBL_PER_ROW * rows
    n_mid_cols = max(cols - 2, 0)

    n_sub = TOTAL_BITS // (rows * cols)
    n_levels = int(math.log2(n_sub)) if n_sub > 1 else 0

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
            'len_um': wl_um,
        })
    for k in range(n_ly):
        wl = 2**k * sub_h
        wl_um = wl * 1e6
        wire_params.append({
            'R': R_GLOBAL_PER_UM * wl_um,
            'C_half': C_GLOBAL_PER_UM * wl_um / 2.0,
            'len_um': wl_um,
        })

    return {
        'R_wl': R_wl, 'C_wl_half': C_wl_half,
        'R_bl': R_bl, 'C_bl_half': C_bl_half,
        'C_bl_per_col': C_bl_per_col,
        'C_dbl': C_dbl, 'n_mid_cols': n_mid_cols,
        'n_sub': n_sub, 'n_mux_levels': n_levels,
        'wire_params': wire_params,
    }


def generate_netlist(rows, cols, params, filepath):
    n_levels = params['n_mux_levels']
    n_sub = params['n_sub']
    extra_bits = DATA_WIDTH - 1  # 7 extra bits

    with open(filepath, 'w') as f:
        f.write(f"// Pi-Model SRAM: {rows}x{cols}, {n_sub} subs, "
                f"{n_levels} mux levels, {DATA_WIDTH}-bit bus\n\n")

        f.write(f'include "{NMOS_INC}"\n')
        f.write(f'include "{PMOS_INC}"\n')
        f.write('include "sram_lib.inc"\n\n')

        f.write("V0 (vdd! 0) vsource dc=1.1\n")
        f.write("V1 (gnd! 0) vsource dc=0\n\n")

        # === Self-Timing ===
        f.write("// --- Self-Timing ---\n")
        f.write("Xctrl (vdd! gnd! CLK DBL PRE_B WL_EN SA_EN) sram_ctrl\n")
        f.write("Xdummy (vdd! gnd! WL_EN DBL) dummy_cell\n")
        f.write(f"C_DBL (DBL 0) capacitor c={params['C_dbl']:.6e}\n\n")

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

        # === BL Pi-Models ===
        if params['R_bl'] > 0:
            for pfx, bl, blb, blb2, blbb2 in [
                ("n", "BL_near", "BLB_near", "BL_near_bot", "BLB_near_bot"),
                ("f", "BL_far", "BLB_far", "BL_far_bot", "BLB_far_bot"),
            ]:
                f.write(f"C_bl_{pfx}T ({bl} 0) capacitor c={params['C_bl_half']:.6e}\n")
                f.write(f"R_bl_{pfx} ({bl} {blb2}) resistor r={params['R_bl']:.6e}\n")
                f.write(f"C_bl_{pfx}B ({blb2} 0) capacitor c={params['C_bl_half']:.6e}\n")
                f.write(f"C_blb_{pfx}T ({blb} 0) capacitor c={params['C_bl_half']:.6e}\n")
                f.write(f"R_blb_{pfx} ({blb} {blbb2}) resistor r={params['R_bl']:.6e}\n")
                f.write(f"C_blb_{pfx}B ({blbb2} 0) capacitor c={params['C_bl_half']:.6e}\n")
            f.write("\n")
        else:
            f.write("V_bl_n_s (BL_near_bot BL_near) vsource dc=0\n")
            f.write("V_blb_n_s (BLB_near_bot BLB_near) vsource dc=0\n")
            f.write("V_bl_f_s (BL_far_bot BL_far) vsource dc=0\n")
            f.write("V_blb_f_s (BLB_far_bot BLB_far) vsource dc=0\n\n")

        # === Intermediate Columns ===
        # When WL fires, ALL cells in the row activate — including the
        # (cols-2) intermediate columns. Each cell's access transistor
        # connects BL to the stored value, causing charge sharing.
        # Model: NMOS access transistor + storage node cap (no full 6T).
        # Cells store 0: BL discharges toward stored Q=0.
        C_CELL_Q = 1.0e-15  # ~1 fF internal storage node cap per cell
        n_mid = params['n_mid_cols']
        if n_mid > 0:
            c_mid = params['C_bl_per_col'] * n_mid
            c_q_mid = C_CELL_Q * n_mid
            f.write(f"// {n_mid} intermediate columns: BL cap + "
                    f"access transistor discharge model\n")
            f.write(f"C_bl_mid (BL_mid 0) capacitor c={c_mid:.6e}\n")
            f.write(f"C_blb_mid (BLB_mid 0) capacitor c={c_mid:.6e}\n")
            f.write(f"Xpre_mid (vdd! PRE_B BL_mid BLB_mid) precharge "
                    f"m={n_mid}\n")
            # Access transistor: WL gates NMOS connecting BL to stored Q=0
            f.write(f"M_mid_acc (BL_mid WL_near mid_Q gnd!) "
                    f"NMOS_VTL w=135n l=50n m={n_mid}\n")
            f.write(f"C_mid_Q (mid_Q 0) capacitor c={c_q_mid:.6e}\n")
            # Resistive restore: models cross-coupled inverter pulling
            # Q back to 0 between WL pulses. R chosen so tau = 3ns
            # (restores before next 4ns clock, but doesn't short during WL)
            r_restore = 3e-9 / c_q_mid  # tau = R * C = 3ns
            f.write(f"R_mid_rst (mid_Q 0) resistor r={r_restore:.6e}\n\n")

        # === Subarray Peripherals (bit 0) ===
        f.write("// --- Subarray Peripherals (bit 0: real data path) ---\n")
        f.write("Xpre_near (vdd! PRE_B BL_near BLB_near) precharge\n")
        f.write("Xpre_far (vdd! PRE_B BL_far BLB_far) precharge\n")
        f.write("Xwr (gnd! W_EN DATA DATAB BL_near BLB_near) write_driver\n")
        f.write("Xsa (vdd! gnd! SA_EN BL_near BLB_near) sense_amp\n\n")

        # === Subarray Peripherals (bits 1-7: lumped) ===
        f.write(f"// --- Subarray Peripherals (bits 1-{DATA_WIDTH-1}: "
                f"lumped {extra_bits} parallel paths) ---\n")
        cbl = params['C_bl_per_col']
        f.write(f"C_bl_ex (BL_ex 0) capacitor c={cbl:.6e}\n")
        f.write(f"C_blb_ex (BLB_ex 0) capacitor c={cbl:.6e}\n")
        if params['R_bl'] > 0:
            f.write(f"C_bl_exT (BL_ex 0) capacitor c={params['C_bl_half']:.6e}\n")
            f.write(f"R_bl_ex (BL_ex BL_ex_bot) resistor "
                    f"r={params['R_bl']:.6e}\n")
            f.write(f"C_bl_exB (BL_ex_bot 0) capacitor c={params['C_bl_half']:.6e}\n")
            f.write(f"C_blb_exT (BLB_ex 0) capacitor c={params['C_bl_half']:.6e}\n")
            f.write(f"R_blb_ex (BLB_ex BLB_ex_bot) resistor "
                    f"r={params['R_bl']:.6e}\n")
            f.write(f"C_blb_exB (BLB_ex_bot 0) capacitor "
                    f"c={params['C_bl_half']:.6e}\n")
        f.write(f"Xpre_ex (vdd! PRE_B BL_ex BLB_ex) precharge m={extra_bits}\n")
        f.write(f"Xsa_ex (vdd! gnd! SA_EN BL_ex BLB_ex) sense_amp "
                f"m={extra_bits}\n")
        f.write(f"Xwr_ex (gnd! W_EN DATA DATAB BL_ex BLB_ex) "
                f"write_driver m={extra_bits}\n")
        # Access transistor model for bits 1-7 (1 cell per bit)
        c_q_ex = C_CELL_Q * extra_bits
        f.write(f"M_ex_acc (BL_ex WL_near ex_Q gnd!) "
                f"NMOS_VTL w=135n l=50n m={extra_bits}\n")
        f.write(f"C_ex_Q (ex_Q 0) capacitor c={c_q_ex:.6e}\n")
        r_rst_ex = 3e-9 / c_q_ex
        f.write(f"R_ex_rst (ex_Q 0) resistor r={r_rst_ex:.6e}\n\n")

        # === Input Registers ===
        f.write("Xdff_wen (vdd! gnd! CLK EXT_W_EN W_EN) dff\n")
        f.write("Xdff_data (vdd! gnd! CLK EXT_DATA DATA) dff\n")
        f.write("Xinv_datab (vdd! gnd! DATA DATAB) inv\n\n")

        # === Global Mux Tree ===
        if n_levels > 0:
            f.write(f"// --- Global Mux Tree: {n_levels} levels x "
                    f"{DATA_WIDTH} bits ---\n\n")

            # Address DFFs
            for i in range(n_levels):
                f.write(f"Xdff_ga{i} (vdd! gnd! CLK gnd! GA{i}) dff\n")
            f.write("\n")

            # === Bit 0 mux chain (real data) ===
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

                nxt = f"BL_w{k}" if k < n_levels-1 else "BL_global"
                nxtb = f"BLB_w{k}" if k < n_levels-1 else "BLB_global"

                f.write(f"C_w{k}a ({g} 0) capacitor c={wp['C_half']:.6e}\n")
                f.write(f"R_w{k} ({g} {nxt}) resistor r={wp['R']:.6e}\n")
                f.write(f"C_w{k}b ({nxt} 0) capacitor c={wp['C_half']:.6e}\n")
                f.write(f"C_wb{k}a ({gb} 0) capacitor c={wp['C_half']:.6e}\n")
                f.write(f"R_wb{k} ({gb} {nxtb}) resistor r={wp['R']:.6e}\n")
                f.write(f"C_wb{k}b ({nxtb} 0) capacitor c={wp['C_half']:.6e}\n\n")

                prev0, prevb0 = nxt, nxtb

            # === Bits 1-7 mux chain (lumped parallel) ===
            f.write(f"// Bits 1-{DATA_WIDTH-1} mux chain "
                    f"({extra_bits} parallel, separate nodes)\n")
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

                nxt = f"BL_ew{k}" if k < n_levels-1 else "BL_ex_global"
                nxtb = f"BLB_ew{k}" if k < n_levels-1 else "BLB_ex_global"

                # 7 parallel wires: C_total = 7*C, R_eff = R/7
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
        ic_parts = ["Q_TL=0 QB_TL=1.1 Q_TR=0 QB_TR=1.1 "
                     "Q_BL=0 QB_BL=1.1 Q_BR=0 QB_BR=1.1"]
        if n_mid > 0:
            ic_parts.append("mid_Q=0")
        ic_parts.append("ex_Q=0")
        f.write(f"ic {' '.join(ic_parts)}\n\n")

        # === Stimuli (16ns: settle, idle, write, read) ===
        f.write("// --- Stimuli (16ns: 4 cycles) ---\n")
        f.write("// Cycle 0 (0-4ns):  Settle\n")
        f.write("// Cycle 1 (4-8ns):  Idle (baseline)\n")
        f.write("// Cycle 2 (8-12ns): Write '1'\n")
        f.write("// Cycle 3 (12-16ns): Read back\n")
        f.write("V_CLK (CLK 0) vsource type=pulse val0=0 val1=1.1 "
                "period=4n delay=2n rise=0.01n fall=0.01n width=1.9n\n\n")

        # W_EN: high during cycle 2 only
        # DFF captures on rising edges at 2,6,10,14ns
        # EXT_W_EN goes high at 9.5ns (before 10ns edge), low at 13.5ns (before 14ns)
        f.write("V_WEN (EXT_W_EN 0) vsource type=pwl wave=["
                "0 0 9.4n 0 9.5n 1.1 13.4n 1.1 13.5n 0]\n")
        f.write("V_DATA (EXT_DATA 0) vsource type=pwl wave=["
                "0 0 9.4n 0 9.5n 1.1]\n")


def generate_ocean_script(rows, cols, params, filepath):
    n_sub = params['n_sub']
    n_levels = params['n_mux_levels']
    bits = rows * cols

    with open(filepath, 'w') as f:
        f.write(f";; Pi-Model: {rows}x{cols}, {n_sub} subs, "
                f"{n_levels} mux x {DATA_WIDTH} bits\n\n")

        f.write('simulator( \'spectre )\n')
        f.write('design( "netlist" )\n')
        f.write('resultsDir( "./results" )\n\n')

        f.write(";; 16ns: settle(0-4) + idle(4-8) + write(8-12) + read(12-16)\n")
        f.write("analysis( 'tran ?start 0 ?stop 16n ?step 0.01n )\n\n")

        f.write('save( \'i "V0:p" )\n')
        f.write('save( \'v "CLK" "PRE_B" "WL_near" "SA_EN" "W_EN" )\n')
        f.write('save( \'v "BL_near" "BLB_near" "Q_TL" "QB_TL" '
                '"DATA_OUT" "DBL" )\n')
        if n_levels > 0:
            f.write('save( \'v "BL_global" )\n')
        f.write("run()\n\n")

        f.write("selectResults('tran)\n\n")

        f.write('i_vdd = abs(i("V0:p"))\n')
        f.write("p_vdd = 1.1 * i_vdd\n\n")

        f.write(";; Idle baseline (cycle 1: 4-8ns, after settling)\n")
        f.write("E_idle = integ(clip(p_vdd 4n 8n))\n\n")

        f.write(";; Write energy (cycle 2: 8-12ns)\n")
        f.write("E_write_raw = integ(clip(p_vdd 8n 12n))\n\n")

        f.write(";; Read energy (cycle 3: 12-16ns)\n")
        f.write("E_read_raw = integ(clip(p_vdd 12n 16n))\n\n")

        f.write("E_write_net = E_write_raw - E_idle\n")
        f.write("E_read_net = E_read_raw - E_idle\n\n")

        # Functional: check DATA_OUT at 15.5ns (during read cycle)
        f.write('read_val = value(v("DATA_OUT") 15.5n)\n')
        f.write("if( read_val > 0.9 then\n")
        f.write("    func_ok = 1\n")
        f.write("else\n")
        f.write("    func_ok = 0\n")
        f.write(")\n\n")

        f.write('printf("###ENERGY_IDLE=%g\\n" E_idle)\n')
        f.write('printf("###ENERGY_WRITE_RAW=%g\\n" E_write_raw)\n')
        f.write('printf("###ENERGY_READ_RAW=%g\\n" E_read_raw)\n')
        f.write('printf("###ENERGY_WRITE_NET=%g\\n" E_write_net)\n')
        f.write('printf("###ENERGY_READ_NET=%g\\n" E_read_net)\n')
        f.write('printf("###FUNC_OK=%d\\n" func_ok)\n')
        f.write(f'printf("###CONFIG={rows},{cols},{bits},{n_sub}\\n")\n\n')
        f.write("exit()\n")


def main():
    base_dir = os.path.expanduser("~/test01/sweep")
    os.makedirs(base_dir, exist_ok=True)
    lib_src = os.path.abspath(os.path.expanduser("~/test01/sram_lib.inc"))

    print("=" * 60)
    print("Pi-Model SRAM Sweep v3 (8-bit mux tree)")
    print(f"Target: {TOTAL_BITS//8//1024} KB, {DATA_WIDTH}-bit data bus")
    print("=" * 60)

    for rows, cols in CONFIGS:
        bits = rows * cols
        n_sub = TOTAL_BITS // bits
        print(f"\n--- {rows}x{cols} ({bits} bits, {n_sub} subs) ---")

        config_dir = os.path.join(base_dir, f"{rows}x{cols}")
        os.makedirs(config_dir, exist_ok=True)

        params = compute_pi_params(rows, cols)
        n = params['n_mux_levels']
        twc = sum(wp['C_half']*2 for wp in params['wire_params'])

        print(f"  Mux: {n} levels, wire cap: {twc*1e15:.1f} fF/bit "
              f"({twc*8*1e15:.0f} fF total for 8 bits)")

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

    print(f"\nAll {len(CONFIGS)} configs generated. Run: bash run_sweep.sh")


if __name__ == "__main__":
    main()
