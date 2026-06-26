#!/usr/bin/env python3
"""
plot_mc_sigma.py — σ-separation between adjacent popcount levels.

Shows how many standard deviations separate each adjacent pair,
indicating the ADC's ability to differentiate under process variation.
"""

import pandas as pd
import matplotlib.pyplot as plt
import numpy as np

df6t = pd.read_csv('mc_results.csv')
df8t = pd.read_csv('mc_8t_results.csv')

# Merge PC=7 and PC=8 for 3-bit ADC
df6t.loc[df6t['popcount'] == 8, 'popcount'] = 7
df8t.loc[df8t['popcount'] == 8, 'popcount'] = 7

levels = list(range(7))  # 0→1, 1→2, ..., 6→7
labels = ['0→1', '1→2', '2→3', '3→4', '4→5', '5→6', '6→7/8']

sep_6t = []
sep_8t = []

for pc in levels:
    d0_6 = df6t[df6t['popcount'] == pc]['bl_voltage']
    d1_6 = df6t[df6t['popcount'] == pc + 1]['bl_voltage']
    sig = np.sqrt(d0_6.std()**2 + d1_6.std()**2)
    sep_6t.append(abs(d0_6.mean() - d1_6.mean()) / sig if sig > 0 else 0)

    d0_8 = df8t[df8t['popcount'] == pc]['rbl_voltage']
    d1_8 = df8t[df8t['popcount'] == pc + 1]['rbl_voltage']
    sig = np.sqrt(d0_8.std()**2 + d1_8.std()**2)
    sep_8t.append(abs(d0_8.mean() - d1_8.mean()) / sig if sig > 0 else 0)

fig, ax = plt.subplots(figsize=(8, 5))

x = np.arange(len(levels))
w = 0.35

bars1 = ax.bar(x - w/2, sep_6t, w, label='6T (BL)', color='#2196F3',
               edgecolor='black', linewidth=0.5)
bars2 = ax.bar(x + w/2, sep_8t, w, label='8T (RBL)', color='#4CAF50',
               edgecolor='black', linewidth=0.5)

# 3σ and 6σ reference lines
ax.axhline(y=3, color='orange', linestyle='--', alpha=0.7, label='3σ (99.7% yield)')
ax.axhline(y=6, color='red', linestyle='--', alpha=0.7, label='6σ (practical minimum)')

ax.set_xlabel('Adjacent Popcount Levels', fontsize=11)
ax.set_ylabel('Separation (σ)', fontsize=11)
ax.set_title('ADC Level Separation Under Process Variation\n(3-bit ADC, 30mV Vth σ, 20 MC samples)', fontsize=12)
ax.set_xticks(x)
ax.set_xticklabels(labels, fontsize=10)
ax.legend(fontsize=9)
ax.grid(True, alpha=0.2, axis='y')

# Cap y-axis for readability (0→1 separation for 8T is ~1635σ)
ax.set_ylim(0, min(max(max(sep_6t), max(sep_8t)), 120))

# Value labels
for i, (s6, s8) in enumerate(zip(sep_6t, sep_8t)):
    if s6 < 120:
        ax.text(i - w/2, s6 + 1, f'{s6:.1f}', ha='center', fontsize=7)
    else:
        ax.text(i - w/2, 115, f'{s6:.0f}', ha='center', fontsize=7)
    if s8 < 120:
        ax.text(i + w/2, s8 + 1, f'{s8:.1f}', ha='center', fontsize=7)
    else:
        ax.text(i + w/2, 115, f'{s8:.0f}', ha='center', fontsize=7)

plt.tight_layout()
plt.savefig('mc_sigma_separation.png', dpi=200, bbox_inches='tight')
plt.savefig('mc_sigma_separation.pdf', bbox_inches='tight')
print("Saved: mc_sigma_separation.png/.pdf")
