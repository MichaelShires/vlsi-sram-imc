#!/usr/bin/env python3
"""Transistor count for full 64KB IMC SRAM — 4 configurations."""

import matplotlib.pyplot as plt
import numpy as np
from matplotlib.ticker import FuncFormatter

configs = ['6T\nBit-Serial', '8T\nBit-Serial',
           '6T\nBit-Parallel', '8T\nBit-Parallel']

# Analytical model: 64 subarrays × 64 rows × 128 cols = 524,288 bits
cells_6t = 524288 * 6       # 3,145,728
cells_8t = 524288 * 8       # 4,194,304
base_periph_6t = 99794
base_periph_8t = 107986
imc_bs = 52928
imc_bp = 255168

transistor_cells = [cells_6t, cells_8t, cells_6t, cells_8t]
transistor_periph = [base_periph_6t, base_periph_8t,
                     base_periph_6t, base_periph_8t]
transistor_imc = [imc_bs, imc_bs, imc_bp, imc_bp]
transistor_totals = [c + p + m for c, p, m in
                     zip(transistor_cells, transistor_periph, transistor_imc)]

colors = ['#2196F3', '#4CAF50', '#FF9800', '#F44336']

fig, ax = plt.subplots(figsize=(7, 5))
x = np.arange(len(configs))
bar_width = 0.5

ax.bar(x, transistor_totals, bar_width, color=colors,
       edgecolor='black', linewidth=0.5)

ax.set_ylabel('Total Transistors', fontsize=11)
ax.set_title('64KB SRAM Transistor Count', fontsize=12)
ax.set_xticks(x)
ax.set_xticklabels(configs, fontsize=10)

for i, tot in enumerate(transistor_totals):
    ax.text(i, tot + 50000, f'{tot / 1e6:.2f}M', ha='center', va='bottom',
            fontsize=10, fontweight='bold')

ax.set_ylim(0, max(transistor_totals) * 1.12)
ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f'{v / 1e6:.1f}M'))
ax.grid(True, alpha=0.2, axis='y')

plt.tight_layout()
plt.savefig('transistor_count.png', dpi=200, bbox_inches='tight')
plt.savefig('transistor_count.pdf', bbox_inches='tight')
print("Saved: transistor_count.png/.pdf")
