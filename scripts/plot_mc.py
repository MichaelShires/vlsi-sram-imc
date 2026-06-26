#!/usr/bin/env python3
"""
plot_mc.py — Plot Monte Carlo BL voltage distributions.
Shows that BL levels for different popcounts remain distinguishable
under 30mV Vth mismatch (typical for 45nm).
"""

import csv
import sys
import numpy as np

try:
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    from matplotlib.patches import FancyArrowPatch
except ImportError:
    print("ERROR: matplotlib required"); sys.exit(1)

VDD = 1.1


def main():
    csv_path = sys.argv[1] if len(sys.argv) > 1 else "mc_results.csv"
    print(f"Loading: {csv_path}")

    # Parse results
    data = {}  # popcount → list of BL voltages
    with open(csv_path) as f:
        reader = csv.DictReader(f)
        for row in reader:
            pc = int(row['popcount'])
            bl = float(row['bl_voltage'])
            data.setdefault(pc, []).append(bl)

    if not data:
        print("ERROR: No data"); sys.exit(1)

    popcounts = sorted(data.keys())
    print(f"Popcounts: {popcounts}")
    for pc in popcounts:
        vals = data[pc]
        print(f"  PC={pc}: n={len(vals)}, "
              f"mean={np.mean(vals)*1e3:.1f}mV, "
              f"std={np.std(vals)*1e3:.2f}mV, "
              f"range=[{np.min(vals)*1e3:.1f}, {np.max(vals)*1e3:.1f}]mV")

    # ============================================================
    # Plot 1: Box plot + scatter of BL voltage distributions
    # ============================================================
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(14, 6))

    colors = plt.cm.viridis(np.linspace(0.1, 0.9, len(popcounts)))

    # Box plot
    bp_data = [np.array(data[pc]) * 1e3 for pc in popcounts]  # mV
    bp = ax1.boxplot(bp_data, positions=popcounts, widths=0.6,
                     patch_artist=True, showfliers=True)
    for patch, color in zip(bp['boxes'], colors):
        patch.set_facecolor(color)
        patch.set_alpha(0.7)

    # Scatter overlay
    for i, pc in enumerate(popcounts):
        vals_mv = np.array(data[pc]) * 1e3
        jitter = np.random.normal(0, 0.08, len(vals_mv))
        ax1.scatter(pc + jitter, vals_mv, c=[colors[i]], alpha=0.5,
                    s=20, zorder=5, edgecolors='none')

    # Mark nominal (no-mismatch) levels
    nominal_dv = VDD * 1e-15 / (1e-15 + 64 * 0.18e-15)  # ΔV per cell
    for pc in popcounts:
        nominal = (VDD - pc * nominal_dv) * 1e3
        ax1.axhline(y=nominal, color='red', alpha=0.2, linewidth=0.5,
                     linestyle='--')

    ax1.set_xlabel('Popcount (number of active cells storing 1)', fontsize=12)
    ax1.set_ylabel('BL Voltage (mV)', fontsize=12)
    ax1.set_title('BL Voltage Distribution Under Vth Mismatch\n'
                   '(σ_Vth = 30mV, 20 MC samples per popcount)',
                   fontsize=13)
    ax1.grid(True, alpha=0.3, axis='y')
    ax1.set_xticks(popcounts)

    # ============================================================
    # Plot 2: Separation analysis (min gap between adjacent levels)
    # ============================================================
    means = [np.mean(data[pc]) for pc in popcounts]
    stds = [np.std(data[pc]) for pc in popcounts]

    # For adjacent popcounts, compute separation in sigma
    gaps = []
    gap_labels = []
    for i in range(len(popcounts) - 1):
        pc_lo = popcounts[i]
        pc_hi = popcounts[i + 1]
        mean_lo = means[i]
        mean_hi = means[i + 1]
        std_avg = (stds[i] + stds[i + 1]) / 2.0
        gap_mv = abs(mean_lo - mean_hi) * 1e3
        if std_avg > 0:
            separation_sigma = abs(mean_lo - mean_hi) / std_avg
        else:
            separation_sigma = float('inf')
        gaps.append(separation_sigma)
        gap_labels.append(f"{pc_lo}→{pc_hi}")
        print(f"  Gap {pc_lo}→{pc_hi}: "
              f"ΔV={gap_mv:.1f}mV, σ_avg={std_avg*1e3:.2f}mV, "
              f"separation={separation_sigma:.1f}σ")

    x = np.arange(len(gaps))
    bar_colors = ['green' if g >= 3 else 'orange' if g >= 2 else 'red'
                  for g in gaps]
    ax2.bar(x, gaps, 0.6, color=bar_colors, edgecolor='black', linewidth=0.5)
    for i, g in enumerate(gaps):
        ax2.text(i, g + 0.3, f'{g:.1f}σ', ha='center', fontsize=10,
                 fontweight='bold')

    ax2.axhline(y=3, color='green', linestyle='--', alpha=0.5,
                label='3σ (99.7% yield)')
    ax2.axhline(y=6, color='blue', linestyle='--', alpha=0.5,
                label='6σ (99.9999% yield)')

    ax2.set_xticks(x)
    ax2.set_xticklabels(gap_labels, fontsize=10)
    ax2.set_xlabel('Adjacent Popcount Pair', fontsize=12)
    ax2.set_ylabel('Separation (σ)', fontsize=12)
    ax2.set_title('ADC Level Separation Under Process Variation\n'
                   '(≥3σ needed for robust discrimination)',
                   fontsize=13)
    ax2.legend(fontsize=9)
    ax2.grid(True, alpha=0.3, axis='y')

    plt.suptitle('Monte Carlo Analysis: Bit-Serial MAC BL Robustness\n'
                  'FreePDK45, Vth σ=30mV, 64-row subarray',
                  fontsize=14, y=1.03)
    plt.tight_layout()
    plt.savefig('mc_bl_robustness.png', dpi=300, bbox_inches='tight')
    plt.savefig('mc_bl_robustness.pdf', dpi=300, bbox_inches='tight')
    print("\nSaved: mc_bl_robustness.png / .pdf")

    # Summary
    min_gap = min(gaps)
    min_pair = gap_labels[gaps.index(min_gap)]
    print(f"\nMinimum separation: {min_gap:.1f}σ at {min_pair}")
    if min_gap >= 3:
        print("PASS: All adjacent levels separated by ≥3σ")
    else:
        print(f"WARNING: Minimum gap is {min_gap:.1f}σ < 3σ")
        print("Consider: reduce MAC rows, increase BL cap, or use")
        print("redundant sensing (multiple reads + averaging)")


if __name__ == "__main__":
    main()
