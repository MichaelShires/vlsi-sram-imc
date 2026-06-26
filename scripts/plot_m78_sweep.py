#!/usr/bin/env python3
"""
plot_m78_sweep.py — Analyze M7/M8 width sweep results.

Shows RBL voltage vs popcount for each width, demonstrating
how smaller transistors spread the levels for multi-level sensing.
"""

import pandas as pd
import matplotlib.pyplot as plt
import numpy as np

df = pd.read_csv('m78_results.csv')
widths = sorted(df['width'].unique())

fig, axes = plt.subplots(1, len(widths), figsize=(4 * len(widths), 5),
                         sharey=True)
if len(widths) == 1:
    axes = [axes]

colors = plt.cm.tab10(np.linspace(0, 1, 9))

for idx, width in enumerate(widths):
    ax = axes[idx]
    dw = df[df['width'] == width]

    for pc in range(9):
        d = dw[dw['popcount'] == pc]['rbl_voltage']
        if len(d) == 0:
            continue
        jitter = np.random.normal(0, 0.1, len(d))
        ax.scatter(pc + jitter, d, alpha=0.5, s=15, color=colors[pc], zorder=3)
        ax.errorbar(pc, d.mean(), yerr=d.std(), fmt='_', color='black',
                    markersize=12, linewidth=2, capsize=4, zorder=4)

    ax.set_xlabel('Popcount', fontsize=10)
    ax.set_title(f'M7/M8 = {width}nm', fontsize=11)
    ax.set_xticks(range(9))
    ax.grid(True, alpha=0.2)
    ax.set_ylim(-0.05, 1.15)

axes[0].set_ylabel('RBL Voltage (V)', fontsize=11)
fig.suptitle('8T Read Buffer Sizing: RBL vs Popcount', fontsize=13)

plt.tight_layout()
plt.savefig('m78_sweep_levels.png', dpi=200, bbox_inches='tight')
plt.savefig('m78_sweep_levels.pdf', bbox_inches='tight')
print("Saved: m78_sweep_levels.png/.pdf")

# Summary table
print("\n" + "="*70)
print("M7/M8 WIDTH SWEEP — RBL LEVELS (mean ± std)")
print("="*70)

for width in widths:
    dw = df[df['width'] == width]
    print(f"\nM7/M8 = {width}nm:")
    print(f"  {'PC':>3}  {'Mean (V)':>10}  {'Std (mV)':>10}  {'Gap (mV)':>10}")

    means = []
    for pc in range(9):
        d = dw[dw['popcount'] == pc]['rbl_voltage']
        m = d.mean()
        s = d.std() * 1e3
        means.append(m)
        gap = (means[-2] - m) * 1e3 if pc > 0 else 0
        print(f"  {pc:>3}  {m:>10.5f}  {s:>10.3f}  {gap:>10.2f}")

    # Min gap
    gaps = [(means[i] - means[i+1]) * 1e3 for i in range(8)]
    print(f"  Min gap: {min(gaps):.2f} mV (PC {gaps.index(min(gaps))}→{gaps.index(min(gaps))+1})")
    print(f"  Total range: {(means[0] - means[8])*1e3:.1f} mV")
