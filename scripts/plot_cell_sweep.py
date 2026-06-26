#!/usr/bin/env python3
"""
plot_cell_sweep.py — Analyze and plot 6T cell sizing sweep results.

Reads VTC trip points and write margin from Ocean output.
Computes approximate Read SNM, plots heatmaps and butterfly curves.
"""

import sys
import re
import numpy as np

try:
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    from matplotlib.colors import Normalize
    from matplotlib import cm
except ImportError:
    print("ERROR: matplotlib required"); sys.exit(1)

VDD = 1.1
SNM_MIN = 0.100   # 100mV minimum acceptable SNM
WM_MIN = 0.200    # 200mV minimum acceptable write margin


def parse_results(logfile):
    """Parse Ocean log for VTC and WM data."""
    vtc_data = {}  # (beta, gamma) → {qb_0, qb_vdd, q_0, q_vdd, trip_r, trip_l}
    wm_data = {}   # (beta, gamma) → wm_bl

    with open(logfile) as f:
        log = f.read()

    for m in re.finditer(r'\\o ###VTC,([\d.]+),([\d.]+),([\d.]+),([\d.]+),'
                         r'([\d.e+-]+),([\d.e+-]+),([\d.e+-]+),([\d.e+-]+),'
                         r'([\d.e+-]+),([\d.e+-]+)', log):
        beta = float(m.group(1))
        gamma = float(m.group(2))
        vtc_data[(beta, gamma)] = {
            'w_pd': float(m.group(3)),
            'w_pu': float(m.group(4)),
            'qb_0': float(m.group(5)),
            'qb_vdd': float(m.group(6)),
            'q_0': float(m.group(7)),
            'q_vdd': float(m.group(8)),
            'trip_r': float(m.group(9)),
            'trip_l': float(m.group(10)),
        }

    for m in re.finditer(r'\\o ###WM,([\d.]+),([\d.]+),([\d.]+),([\d.]+),'
                         r'([\d.e+-]+)', log):
        beta = float(m.group(1))
        gamma = float(m.group(2))
        wm_data[(beta, gamma)] = float(m.group(5))

    return vtc_data, wm_data


def compute_snm_approx(vtc):
    """Approximate Read SNM from VTC data.

    In read mode (WL=VDD, BL=BLB=VDD), the access transistor pulls
    the LOW storage node up to V_disturb = qb_vdd (the inverter's
    low output with access loading).

    Read SNM ≈ trip_point - V_disturb
    (how much additional noise the low node can tolerate before flipping)
    """
    trip = vtc['trip_r']       # inverter trip point (with access loading)
    v_disturb = vtc['qb_vdd']  # read-disturbed low voltage

    snm = trip - v_disturb
    return max(snm, 0)


def compute_write_margin(beta, gamma):
    """Analytical write margin approximation.

    WM ≈ VDD × (1 - (μp/μn) × (1/γ))
    where μp/μn ≈ 0.5 for NMOS/PMOS mobility ratio.

    This is the maximum BL voltage (above 0) at which the write
    driver can still flip the cell through the access transistor
    against the pull-up PMOS.
    """
    mu_ratio = 0.5  # PMOS/NMOS mobility ratio
    wm = VDD * (1.0 - mu_ratio / gamma)
    return max(wm, 0)


def parse_vtc_csv(filepath):
    """Parse exported VTC CSV for butterfly plot."""
    v_sweep = []
    qb_out = []
    q_out = []
    with open(filepath) as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith(';') or line.startswith('#'):
                continue
            parts = line.split()
            if len(parts) >= 3:
                try:
                    v_sweep.append(float(parts[0]))
                    qb_out.append(float(parts[1]))
                    q_out.append(float(parts[2]))
                except ValueError:
                    continue
    return np.array(v_sweep), np.array(qb_out), np.array(q_out)


def plot_butterfly(v, qb, q, beta, gamma, ax):
    """Plot butterfly curve on given axes."""
    # Curve A: right inverter VTC → (Q=v, QB=qb)
    ax.plot(v, qb, 'b-', linewidth=1.5, label='Right inv: QB=f(Q)')
    # Curve B: left inverter VTC inverted → (Q=q, QB=v)
    ax.plot(q, v, 'r-', linewidth=1.5, label='Left inv: Q=g(QB)')
    # Diagonal
    ax.plot([0, VDD], [0, VDD], 'k--', alpha=0.3, linewidth=0.5)

    ax.set_xlabel('Q (V)')
    ax.set_ylabel('QB (V)')
    ax.set_title(f'β={beta:.2f}, γ={gamma:.2f}')
    ax.set_xlim(0, VDD)
    ax.set_ylim(0, VDD)
    ax.set_aspect('equal')
    ax.legend(fontsize=7)
    ax.grid(True, alpha=0.2)


def main():
    logfile = sys.argv[1] if len(sys.argv) > 1 else "cell_sweep_sim.log"

    print(f"Parsing: {logfile}")
    vtc_data, wm_data = parse_results(logfile)

    if not vtc_data:
        print("ERROR: No VTC data found"); sys.exit(1)

    betas = sorted(set(k[0] for k in vtc_data.keys()))
    gammas = sorted(set(k[1] for k in vtc_data.keys()))

    # Compute SNM and WM for each combination
    results = {}
    for (beta, gamma), vtc in vtc_data.items():
        snm = compute_snm_approx(vtc)
        wm = compute_write_margin(beta, gamma)
        w_total = vtc['w_pd'] * 2 + W_ACC_NM * 2 + vtc['w_pu'] * 2
        results[(beta, gamma)] = {
            'snm': snm, 'wm': wm, 'w_total': w_total,
            'w_pd': vtc['w_pd'], 'w_pu': vtc['w_pu'],
        }

    # ============================================================
    # Plot 1: Heatmaps (SNM, Write Margin, Feasibility)
    # ============================================================
    fig, axes = plt.subplots(1, 3, figsize=(18, 5.5))

    snm_grid = np.zeros((len(gammas), len(betas)))
    wm_grid = np.zeros((len(gammas), len(betas)))
    feasible_grid = np.zeros((len(gammas), len(betas)))

    for i, gamma in enumerate(gammas):
        for j, beta in enumerate(betas):
            r = results.get((beta, gamma))
            if r:
                snm_grid[i, j] = r['snm'] * 1000  # mV
                wm_grid[i, j] = r['wm'] * 1000     # mV
                feasible_grid[i, j] = 1 if (r['snm'] >= SNM_MIN and r['wm'] >= WM_MIN) else 0

    # SNM heatmap
    im1 = axes[0].imshow(snm_grid, cmap='RdYlGn', aspect='auto',
                          origin='lower', vmin=0, vmax=400)
    axes[0].set_xticks(range(len(betas)))
    axes[0].set_xticklabels([f'{b:.2f}' for b in betas])
    axes[0].set_yticks(range(len(gammas)))
    axes[0].set_yticklabels([f'{g:.2f}' for g in gammas])
    axes[0].set_xlabel('β (W_pd/W_acc)')
    axes[0].set_ylabel('γ (W_acc/W_pu)')
    axes[0].set_title('Read SNM (mV)')
    for i in range(len(gammas)):
        for j in range(len(betas)):
            axes[0].text(j, i, f'{snm_grid[i,j]:.0f}',
                        ha='center', va='center', fontsize=8,
                        color='black' if snm_grid[i,j] > 150 else 'white')
    plt.colorbar(im1, ax=axes[0])

    # Write margin heatmap
    im2 = axes[1].imshow(wm_grid, cmap='RdYlGn', aspect='auto',
                          origin='lower', vmin=0, vmax=600)
    axes[1].set_xticks(range(len(betas)))
    axes[1].set_xticklabels([f'{b:.2f}' for b in betas])
    axes[1].set_yticks(range(len(gammas)))
    axes[1].set_yticklabels([f'{g:.2f}' for g in gammas])
    axes[1].set_xlabel('β (W_pd/W_acc)')
    axes[1].set_ylabel('γ (W_acc/W_pu)')
    axes[1].set_title('Write Margin (mV)')
    for i in range(len(gammas)):
        for j in range(len(betas)):
            axes[1].text(j, i, f'{wm_grid[i,j]:.0f}',
                        ha='center', va='center', fontsize=8,
                        color='black' if wm_grid[i,j] > 200 else 'white')
    plt.colorbar(im2, ax=axes[1])

    # Feasibility + area optimization
    im3 = axes[2].imshow(feasible_grid, cmap='RdYlGn', aspect='auto',
                          origin='lower', vmin=0, vmax=1)
    axes[2].set_xticks(range(len(betas)))
    axes[2].set_xticklabels([f'{b:.2f}' for b in betas])
    axes[2].set_yticks(range(len(gammas)))
    axes[2].set_yticklabels([f'{g:.2f}' for g in gammas])
    axes[2].set_xlabel('β (W_pd/W_acc)')
    axes[2].set_ylabel('γ (W_acc/W_pu)')
    axes[2].set_title(f'Feasible Region\n(SNM≥{SNM_MIN*1e3:.0f}mV, WM≥{WM_MIN*1e3:.0f}mV)')

    # Mark optimal (smallest area in feasible region)
    best = None
    for (beta, gamma), r in results.items():
        if r['snm'] >= SNM_MIN and r['wm'] >= WM_MIN:
            if best is None or r['w_total'] < best[1]['w_total']:
                best = ((beta, gamma), r)

    if best:
        (ob, og), br = best
        bi = betas.index(ob)
        gi = gammas.index(og)
        axes[2].plot(bi, gi, '*', color='blue', markersize=20, zorder=10)
        axes[2].annotate(f'Optimal\nβ={ob:.2f},γ={og:.2f}',
                        (bi, gi), textcoords="offset points",
                        xytext=(15, -15), fontsize=9, color='blue',
                        fontweight='bold',
                        arrowprops=dict(arrowstyle='->', color='blue'))

    for i in range(len(gammas)):
        for j in range(len(betas)):
            label = 'OK' if feasible_grid[i, j] else 'X'
            axes[2].text(j, i, label, ha='center', va='center',
                        fontsize=10, fontweight='bold',
                        color='darkgreen' if feasible_grid[i, j] else 'red')
    plt.colorbar(im3, ax=axes[2])

    plt.suptitle('6T SRAM Cell Sizing Optimization (FreePDK45, W_acc=135nm)',
                 fontsize=15, y=1.02)
    plt.tight_layout()
    plt.savefig('cell_sizing_heatmaps.png', dpi=300, bbox_inches='tight')
    plt.savefig('cell_sizing_heatmaps.pdf', dpi=300, bbox_inches='tight')
    print("Saved: cell_sizing_heatmaps.png / .pdf")
    plt.close()

    # ============================================================
    # Summary table
    # ============================================================
    print("\n" + "=" * 85)
    print(f"{'β':<6} {'γ':<6} {'W_pd(nm)':<10} {'W_pu(nm)':<10} "
          f"{'SNM(mV)':<10} {'WM(mV)':<10} {'Feasible'}")
    print("-" * 85)
    for beta in betas:
        for gamma in gammas:
            r = results.get((beta, gamma))
            if r:
                ok = "YES" if (r['snm'] >= SNM_MIN and r['wm'] >= WM_MIN) else "no"
                tag = " <-- OPTIMAL" if best and (beta, gamma) == best[0] else ""
                print(f"{beta:<6.2f} {gamma:<6.2f} {r['w_pd']:<10.1f} "
                      f"{r['w_pu']:<10.1f} {r['snm']*1000:<10.1f} "
                      f"{r['wm']*1000:<10.1f} {ok}{tag}")
    print("=" * 85)

    if best:
        (ob, og), br = best
        print(f"\nOptimal sizing: β={ob:.2f}, γ={og:.2f}")
        print(f"  W_pd = {br['w_pd']:.1f}nm, W_acc = {W_ACC_NM:.1f}nm, "
              f"W_pu = {br['w_pu']:.1f}nm")
        print(f"  Read SNM = {br['snm']*1000:.1f} mV")
        print(f"  Write Margin = {br['wm']*1000:.1f} mV")
        print(f"  Total width = {br['w_total']:.1f}nm (area proxy)")


W_ACC_NM = 135.0  # for display

if __name__ == "__main__":
    main()
