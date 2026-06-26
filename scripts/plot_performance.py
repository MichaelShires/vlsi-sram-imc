#!/usr/bin/env python3
"""
plot_performance.py — Clock cycles and GOPS for each IMC configuration.

One MAC = 1 multiply-accumulate = 2 operations (multiply + add).
8-element dot product = 16 operations.
Clock period = 4ns (250 MHz).
GOPS = giga-operations per second.
"""

import matplotlib.pyplot as plt
import numpy as np

configs = [
    '6T\nBit-Serial\n(4ns)',
    '8T Optimized\nBit-Serial\n(3ns)',
    '6T\nBit-Parallel\nFlash (4ns)',
    '6T\nBit-Parallel\nSAR (4ns)',
]

cycles = [8, 8, 2, 9]
clk_ns_each = [4, 3, 4, 4]  # per-config optimized clocks
ops_per_mac = 16  # 8-element dot product = 16 ops

latency_ns = [c * clk for c, clk in zip(cycles, clk_ns_each)]
gops = [ops_per_mac / (lat * 1e-9) / 1e9 for lat in latency_ns]

colors = ['#2196F3', '#4CAF50', '#FF9800', '#F44336']

fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(12, 5))

x = np.arange(len(configs))
w = 0.5

# === Panel 1: Clock Cycles ===
bars1 = ax1.bar(x, cycles, w, color=colors, edgecolor='black', linewidth=0.5)
ax1.set_ylabel('Clock Cycles per MAC', fontsize=11)
ax1.set_title('Latency (Clock Cycles)', fontsize=12)
ax1.set_xticks(x)
ax1.set_xticklabels(configs, fontsize=9)
ax1.grid(True, alpha=0.2, axis='y')

for i, (c, clk) in enumerate(zip(cycles, clk_ns_each)):
    ax1.text(i, c + 0.2, f'{c}×{clk}ns\n={latency_ns[i]}ns',
             ha='center', fontsize=9, fontweight='bold')

ax1.set_ylim(0, max(cycles) * 1.2)

# === Panel 2: GOPS ===
bars2 = ax2.bar(x, gops, w, color=colors, edgecolor='black', linewidth=0.5)
ax2.set_ylabel('GOPS (Giga-Ops/s)', fontsize=11)
ax2.set_title('Throughput (GOPS @ 250 MHz)', fontsize=12)
ax2.set_xticks(x)
ax2.set_xticklabels(configs, fontsize=9)
ax2.grid(True, alpha=0.2, axis='y')

for i, g in enumerate(gops):
    ax2.text(i, g + 0.02, f'{g:.2f}', ha='center', fontsize=10, fontweight='bold')

ax2.set_ylim(0, max(gops) * 1.2)

plt.tight_layout()
plt.savefig('performance_comparison.png', dpi=200, bbox_inches='tight')
plt.savefig('performance_comparison.pdf', bbox_inches='tight')
print("Saved: performance_comparison.png/.pdf")

print(f"\n{'Config':<25} {'Cycles':>7} {'Latency':>10} {'GOPS':>8}")
print("-" * 55)
for i, cfg in enumerate(['6T Bit-Serial', '8T Bit-Serial',
                          'BP Flash ADC', 'BP SAR ADC']):
    print(f"{cfg:<25} {cycles[i]:>7} {latency_ns[i]:>8}ns {gops[i]:>8.2f}")
