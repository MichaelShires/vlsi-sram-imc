#!/usr/bin/env python3
"""
plot_results.py - Plot energy AND energy-delay product vs. subarray size.
The EDP metric naturally penalizes both extremes:
  - Small subarrays: high energy (deep mux tree)
  - Large subarrays: high delay (long WL/BL RC)
Producing a U-curve with a clear optimal subarray size.
"""

import csv
import sys
import math
import numpy as np

try:
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
except ImportError:
    print("ERROR: matplotlib required. pip3 install matplotlib")
    sys.exit(1)

# FreePDK45 parameters (must match build_pi_sweep.py)
CELL_WIDTH = 0.37e-6
CELL_HEIGHT = 0.65e-6
R_WL_PER_CELL = 0.38 * (CELL_WIDTH / 65e-9)
R_BL_PER_CELL = 0.25 * (CELL_HEIGHT / 70e-9)
C_WL_PER_CELL = 0.13e-15
C_BL_PER_CELL = 0.18e-15
R_GLOBAL_PER_UM = 0.25 / 0.14
C_GLOBAL_PER_UM = 0.2e-15
PERIPHERAL_OVERHEAD = 1.3
TOTAL_BITS = 64 * 1024 * 8
# SA resolution time depends on input differential ΔV.
# ΔV = VDD × C_cell / (C_cell + C_BL). Smaller ΔV → slower SA.
# t_SA ∝ 1/ΔV (logarithmic in practice: t_SA = t0 × ln(VDD/ΔV))
C_CELL = 1.0e-15  # 1 fF storage node
T_SA_BASE = 50e-12  # base SA time at large ΔV
VDD = 1.1


def compute_access_delay(rows, cols, n_sub):
    """Compute Elmore delay for one access: WL + BL + SA + mux chain."""
    # Wordline Elmore delay: 0.35 * R_total * C_total
    R_wl_total = cols * R_WL_PER_CELL
    C_wl_total = cols * C_WL_PER_CELL
    t_wl = 0.35 * R_wl_total * C_wl_total

    # Bitline Elmore delay
    R_bl_total = rows * R_BL_PER_CELL
    C_bl_total = rows * C_BL_PER_CELL
    t_bl = 0.35 * R_bl_total * C_bl_total

    # Sense amp resolution time: depends on BL differential ΔV
    # ΔV = VDD × C_cell / (C_cell + C_BL_total)
    # SA latch resolves as t_SA = t0 × ln(VDD / ΔV)
    C_bl_col = rows * C_BL_PER_CELL
    delta_v = VDD * C_CELL / (C_CELL + C_bl_col)
    t_sa = T_SA_BASE * math.log(VDD / delta_v)

    # Mux chain delay (sum of per-level wire RC + TG delay)
    n_levels = int(math.log2(n_sub)) if n_sub > 1 else 0
    n_lx = (n_levels + 1) // 2
    n_ly = n_levels // 2
    sub_w = cols * CELL_WIDTH * PERIPHERAL_OVERHEAD
    sub_h = rows * CELL_HEIGHT * PERIPHERAL_OVERHEAD

    t_mux = 0.0
    for k in range(n_lx):
        wl_um = 2**k * sub_w * 1e6
        R_w = R_GLOBAL_PER_UM * wl_um
        C_w = C_GLOBAL_PER_UM * wl_um
        t_mux += 0.35 * R_w * C_w
    for k in range(n_ly):
        wl_um = 2**k * sub_h * 1e6
        R_w = R_GLOBAL_PER_UM * wl_um
        C_w = C_GLOBAL_PER_UM * wl_um
        t_mux += 0.35 * R_w * C_w

    # TG on-resistance per mux level (~500 ohm driving ~5fF)
    t_mux += n_levels * 500e-12 * 5e-15 * 0.35

    t_access = t_wl + t_bl + t_sa + t_mux
    return t_access, t_wl, t_bl, t_mux, t_sa


def load_results(csv_path):
    data = []
    with open(csv_path, 'r') as f:
        reader = csv.DictReader(f)
        for row in reader:
            data.append({
                'rows': int(row['rows']), 'cols': int(row['cols']),
                'bits': int(row['bits']), 'n_sub': int(row['n_sub']),
                'E_write_raw': float(row['E_write_raw']),
                'E_read_raw': float(row['E_read_raw']),
                'func_ok': int(row['func_ok']),
                'label': f"{row['rows']}x{row['cols']}",
            })
    return data


def main():
    csv_path = sys.argv[1] if len(sys.argv) > 1 else "sweep_results.csv"
    print(f"Loading: {csv_path}")
    data = load_results(csv_path)
    if not data:
        print("ERROR: No data"); sys.exit(1)

    data.sort(key=lambda d: d['bits'])

    labels = [d['label'] for d in data]
    bits = np.array([d['bits'] for d in data])
    n_sub = np.array([d['n_sub'] for d in data])
    n_levels = np.array([int(np.log2(ns)) if ns > 1 else 0 for ns in n_sub])
    e_write = np.array([d['E_write_raw'] for d in data])
    e_read = np.array([d['E_read_raw'] for d in data])
    e_avg = (e_write + e_read) / 2.0
    func_ok = np.array([d['func_ok'] for d in data])

    # Compute access delays
    delays = []
    t_wls, t_bls, t_muxs, t_sas = [], [], [], []
    for d in data:
        t_acc, t_wl, t_bl, t_mux, t_sa = compute_access_delay(
            d['rows'], d['cols'], d['n_sub'])
        delays.append(t_acc)
        t_wls.append(t_wl)
        t_bls.append(t_bl)
        t_muxs.append(t_mux)
        t_sas.append(t_sa)
    delays = np.array(delays)
    t_wls = np.array(t_wls)
    t_bls = np.array(t_bls)
    t_muxs = np.array(t_muxs)
    t_sas = np.array(t_sas)

    # Energy-Delay Product
    edp = e_avg * delays

    scale_fj = 1e15
    scale_ps = 1e12
    scale_edp = 1e27  # fJ·ps

    e_avg_fj = e_avg * scale_fj
    delays_ps = delays * scale_ps
    edp_fjps = edp * scale_edp

    # Find EDP minimum among functional configs
    func_mask = func_ok == 1
    if func_mask.any():
        fi = np.where(func_mask)[0]
        min_edp_idx = fi[np.argmin(edp_fjps[func_mask])]
    else:
        min_edp_idx = np.argmin(edp_fjps)

    # ============================================================
    # Figure: 3 subplots
    # ============================================================
    fig, (ax1, ax2, ax3) = plt.subplots(3, 1, figsize=(13, 14))
    x = np.arange(len(labels))

    # --- Top: Energy per access ---
    ax1.plot(x, e_avg_fj, 'k-^', linewidth=2.5, markersize=8,
             label='Avg Energy per Access')
    for i in range(len(labels)):
        if not func_ok[i]:
            ax1.plot(i, e_avg_fj[i], 'x', color='red', markersize=12,
                     markeredgewidth=2.5)
    ax1.set_xticks(x)
    ax1.set_xticklabels(labels, rotation=45, ha='right', fontsize=10)
    ax1.set_ylabel('Energy per Access (fJ)', fontsize=13)
    ax1.set_title('Energy per Access (Spectre simulation)', fontsize=14)
    ax1.legend(fontsize=10)
    ax1.grid(True, alpha=0.3)
    ax1.set_xlim(-0.5, len(labels) - 0.5)

    # --- Middle: Access delay breakdown ---
    ax2.bar(x, t_muxs * scale_ps, 0.6, label='Mux Tree Delay',
            color='coral', edgecolor='darkred', linewidth=0.5)
    ax2.bar(x, (t_wls + t_bls) * scale_ps, 0.6,
            bottom=t_muxs * scale_ps,
            label='WL + BL RC Delay', color='steelblue',
            edgecolor='navy', linewidth=0.5)
    ax2.bar(x, t_sas * scale_ps, 0.6,
            bottom=(t_wls + t_bls + t_muxs) * scale_ps,
            label='SA Resolution', color='lightgreen',
            edgecolor='darkgreen', linewidth=0.5)
    for i in range(len(labels)):
        ax2.text(i, delays_ps[i] + 5,
                 f'{delays_ps[i]:.0f}', ha='center', fontsize=7,
                 fontweight='bold')
    ax2.set_xticks(x)
    ax2.set_xticklabels(labels, rotation=45, ha='right', fontsize=10)
    ax2.set_ylabel('Access Delay (ps)', fontsize=13)
    ax2.set_title('Access Delay Breakdown (Elmore RC model)', fontsize=14)
    ax2.legend(fontsize=9)
    ax2.grid(True, alpha=0.3, axis='y')
    ax2.set_xlim(-0.5, len(labels) - 0.5)

    # --- Bottom: Energy-Delay Product (THE U-CURVE) ---
    ax3.plot(x, edp_fjps, 'k-^', linewidth=2.5, markersize=8,
             label='Energy × Delay Product', zorder=5)
    ax3.fill_between(x, edp_fjps, alpha=0.15, color='purple')

    # Optimal
    ax3.axvline(x=min_edp_idx, color='green', linestyle=':', alpha=0.6, lw=2)
    ax3.plot(min_edp_idx, edp_fjps[min_edp_idx], '*', color='green',
             markersize=22, zorder=10,
             label=f'Optimal: {labels[min_edp_idx]}')

    for i in range(len(labels)):
        if not func_ok[i]:
            ax3.plot(i, edp_fjps[i], 'x', color='red', markersize=12,
                     markeredgewidth=2.5, zorder=7)
        ax3.text(i, edp_fjps[i] + edp_fjps.max() * 0.02,
                 f'{edp_fjps[i]:.0f}', ha='center', fontsize=8,
                 fontweight='bold')

    ax3.set_xticks(x)
    ax3.set_xticklabels(labels, rotation=45, ha='right', fontsize=10)
    ax3.set_xlabel('Subarray Configuration (Rows × Cols)', fontsize=13)
    ax3.set_ylabel('Energy-Delay Product (fJ·ps)', fontsize=13)
    ax3.set_title('Energy-Delay Product: Optimal Subarray Size\n'
                   'Left penalty: mux overhead energy | '
                   'Right penalty: WL/BL RC delay',
                   fontsize=14)
    ax3.legend(fontsize=11, loc='upper right')
    ax3.grid(True, alpha=0.3)
    ax3.set_xlim(-0.5, len(labels) - 0.5)

    plt.tight_layout()
    plt.savefig('energy_vs_subarray_size.png', dpi=300, bbox_inches='tight')
    plt.savefig('energy_vs_subarray_size.pdf', dpi=300, bbox_inches='tight')
    print("Saved: energy_vs_subarray_size.png / .pdf")
    plt.close()

    # ============================================================
    # Summary
    # ============================================================
    print("\n" + "=" * 105)
    print(f"{'Config':<10} {'Bits':<8} {'#Sub':<6} {'Mux':<5} "
          f"{'E_avg(fJ)':<11} {'Delay(ps)':<11} {'EDP(fJ·ps)':<13} {'OK?'}")
    print("-" * 105)
    for i in range(len(labels)):
        tag = " <-- OPTIMAL" if i == min_edp_idx else ""
        ok = "PASS" if func_ok[i] else "FAIL"
        print(f"{labels[i]:<10} {bits[i]:<8} {n_sub[i]:<6} {n_levels[i]:<5} "
              f"{e_avg_fj[i]:<11.1f} {delays_ps[i]:<11.1f} "
              f"{edp_fjps[i]:<13.0f} {ok}{tag}")
    print("=" * 105)
    print(f"\nOptimal (min EDP): {labels[min_edp_idx]} "
          f"({bits[min_edp_idx]} bits, {n_sub[min_edp_idx]} subarrays)")
    print(f"  Energy: {e_avg_fj[min_edp_idx]:.1f} fJ, "
          f"Delay: {delays_ps[min_edp_idx]:.1f} ps, "
          f"EDP: {edp_fjps[min_edp_idx]:.0f} fJ·ps")


if __name__ == "__main__":
    main()
