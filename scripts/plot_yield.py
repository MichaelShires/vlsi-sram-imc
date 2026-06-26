#!/usr/bin/env python3
"""
plot_yield.py — Yield analysis: per-chip minimum gap vs 20mV threshold.
"""

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

df = pd.read_csv('yield_results.csv')

# Find complete chips (all 9 PCs)
complete = []
for mc in df['mc_idx'].unique():
    chip = df[df['mc_idx'] == mc]
    if len(chip) >= 9:
        complete.append(mc)

# Compute per-chip min gap and all gaps
chip_min_gaps = []
chip_all_gaps = []
for mc in complete:
    chip = df[df['mc_idx'] == mc].sort_values('popcount')
    levels = chip['rbl_voltage'].values[:8]  # PC 0-7 (3-bit ADC)
    gaps = [(levels[i] - levels[i+1]) * 1e3 for i in range(7)]
    chip_min_gaps.append(min(gaps))
    chip_all_gaps.append(gaps)

fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(13, 5))

# === Panel 1: Per-chip RBL levels ===
colors = plt.cm.tab10(np.linspace(0, 0.6, len(complete)))
for idx, mc in enumerate(complete):
    chip = df[df['mc_idx'] == mc].sort_values('popcount')
    pcs = chip['popcount'].values[:8]
    levels = chip['rbl_voltage'].values[:8]
    ax1.plot(pcs, levels, 'o-', color=colors[idx], markersize=5,
             linewidth=1.2, alpha=0.8, label=f'Chip {mc}')

ax1.set_xlabel('Popcount', fontsize=11)
ax1.set_ylabel('RBL Voltage (V)', fontsize=11)
ax1.set_title('Per-Chip RBL Levels Under Process Variation\n'
              '(Optimized 8T: 65nm M7/M8 + 500fF, 30mV Vth σ)', fontsize=11)
ax1.legend(fontsize=8, ncol=2)
ax1.set_xticks(range(8))
ax1.grid(True, alpha=0.3)

# === Panel 2: Min gap per chip vs threshold ===
x = np.arange(len(complete))
bar_colors = ['#4CAF50' if g >= 20 else '#F44336' for g in chip_min_gaps]

ax2.bar(x, chip_min_gaps, color=bar_colors, edgecolor='black', linewidth=0.5)
ax2.axhline(y=20, color='red', linestyle='--', linewidth=2,
            label='20mV practical minimum')
ax2.axhline(y=31, color='green', linestyle=':', linewidth=1, alpha=0.5,
            label='31mV nominal gap')

for i, g in enumerate(chip_min_gaps):
    ax2.text(i, g + 0.5, f'{g:.1f}', ha='center', fontsize=9, fontweight='bold')

ax2.set_xlabel('Chip (MC Sample)', fontsize=11)
ax2.set_ylabel('Minimum Adjacent Gap (mV)', fontsize=11)
ax2.set_title('Yield Analysis: Minimum Gap Per Chip\n'
              f'({len(complete)} chips, {sum(1 for g in chip_min_gaps if g>=20)}/{len(complete)} pass)',
              fontsize=11)
ax2.set_xticks(x)
ax2.set_xticklabels([f'Chip {mc}' for mc in complete], fontsize=9)
ax2.legend(fontsize=9)
ax2.set_ylim(0, max(chip_min_gaps) * 1.25)
ax2.grid(True, alpha=0.2, axis='y')

plt.tight_layout()
plt.savefig('yield_analysis.png', dpi=200, bbox_inches='tight')
plt.savefig('yield_analysis.pdf', bbox_inches='tight')
print("Saved: yield_analysis.png/.pdf")

# Summary
n_pass = sum(1 for g in chip_min_gaps if g >= 20)
print(f"\nYield: {n_pass}/{len(complete)} = {n_pass/len(complete)*100:.0f}%")
print(f"Worst min gap: {min(chip_min_gaps):.1f} mV")
print(f"Margin above 20mV: {min(chip_min_gaps)-20:.1f} mV")
