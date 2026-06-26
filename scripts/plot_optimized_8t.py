#!/usr/bin/env python3
"""
plot_optimized_8t.py — Comparison: original vs optimized 8T popcount levels.
"""

import matplotlib.pyplot as plt
import numpy as np

# Original 8T (180nm M7/M8, no added cap) — from MC data
orig_levels = [1.103, 0.025, 0.006, 0.003, 0.002, 0.001, 0.001, 0.001, 0.001]

# Optimized 8T (65nm M7/M8 + 500fF RBL cap)
opt_levels = [1.101, 1.069, 1.038, 1.006, 0.974, 0.942, 0.911, 0.880, 0.849]

# 6T BL (from MC data, for reference)
bl_levels = [1.100, 1.034, 0.979, 0.966, 0.961, 0.959, 0.957, 0.956, 0.956]

pcs = list(range(9))

fig, ax1 = plt.subplots(figsize=(7, 5))

ax1.plot(pcs, orig_levels, 'rs--', markersize=8, linewidth=1.5,
         label='8T Original')
ax1.plot(pcs, opt_levels, 'go-', markersize=8, linewidth=2,
         label='8T Optimized')
ax1.plot(pcs, bl_levels, 'b^:', markersize=7, linewidth=1.5,
         label='6T BL (reference)')

ax1.set_xlabel('Popcount', fontsize=11)
ax1.set_ylabel('Voltage (V)', fontsize=11)
ax1.set_title('Popcount Voltage Levels', fontsize=12)
ax1.legend(fontsize=9)
ax1.grid(True, alpha=0.3)
ax1.set_xticks(pcs)
ax1.set_ylim(-0.05, 1.15)

plt.tight_layout()
plt.savefig('optimized_8t_levels.png', dpi=200, bbox_inches='tight')
plt.savefig('optimized_8t_levels.pdf', bbox_inches='tight')
print("Saved: optimized_8t_levels.png/.pdf")

# Summary
print("\n" + "="*60)
print("OPTIMIZED 8T: 65nm M7/M8 + 500fF RBL cap")
print("="*60)
print(f"{'PC':>3} {'RBL (V)':>10} {'Gap (mV)':>10}")
for i in range(9):
    gap = f"{opt_gaps[i-1]:.1f}" if i > 0 else "—"
    print(f"{i:>3} {opt_levels[i]:>10.3f} {gap:>10}")
print(f"\nMin gap: {min(opt_gaps):.1f} mV")
print(f"Max gap: {max(opt_gaps):.1f} mV")
print(f"Uniformity: {min(opt_gaps)/max(opt_gaps)*100:.1f}%")
print(f"Total range: {(opt_levels[0]-opt_levels[8])*1e3:.1f} mV")
