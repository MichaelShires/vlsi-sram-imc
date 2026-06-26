#!/usr/bin/env python3
"""
plot_mc_3bit_adc.py — Monte Carlo separation for 3-bit ADC (7 comparators).

Shows BL/RBL voltage distributions for popcount levels 0-7 (PC=7 and PC=8 merged).
Plots the distribution spread and VREF midpoints to demonstrate ADC feasibility.
"""

import pandas as pd
import matplotlib.pyplot as plt
import numpy as np

# Load MC data
df6t = pd.read_csv('mc_results.csv')
df8t = pd.read_csv('mc_8t_results.csv')

# Merge PC=7 and PC=8 into PC=7 (3-bit ADC)
df6t_3bit = df6t.copy()
df6t_3bit.loc[df6t_3bit['popcount'] == 8, 'popcount'] = 7
df8t_3bit = df8t.copy()
df8t_3bit.loc[df8t_3bit['popcount'] == 8, 'popcount'] = 7

fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(14, 6))

# === 6T Panel ===
for pc in range(8):
    d = df6t_3bit[df6t_3bit['popcount'] == pc]['bl_voltage']
    jitter = np.random.normal(0, 0.08, len(d))
    ax1.scatter(pc + jitter, d, alpha=0.6, s=20, color=f'C{pc}', zorder=3)
    ax1.errorbar(pc, d.mean(), yerr=d.std(), fmt='_', color='black',
                 markersize=15, linewidth=2, capsize=5, zorder=4)

# Add VREF midpoints
for pc in range(7):
    d0 = df6t_3bit[df6t_3bit['popcount'] == pc]['bl_voltage'].mean()
    d1 = df6t_3bit[df6t_3bit['popcount'] == pc + 1]['bl_voltage'].mean()
    vref = (d0 + d1) / 2
    ax1.axhline(y=vref, color='red', linestyle='--', alpha=0.3, linewidth=0.8)

ax1.set_xlabel('Popcount Level', fontsize=11)
ax1.set_ylabel('BL Voltage (V)', fontsize=11)
ax1.set_title('6T BL Distribution (3-bit ADC)', fontsize=12)
ax1.set_xticks(range(8))
ax1.set_xticklabels(['PC=0', 'PC=1', 'PC=2', 'PC=3', 'PC=4', 'PC=5', 'PC=6', 'PC=7/8'])
ax1.grid(True, alpha=0.2)

# === 8T Panel ===
for pc in range(8):
    d = df8t_3bit[df8t_3bit['popcount'] == pc]['rbl_voltage']
    jitter = np.random.normal(0, 0.08, len(d))
    ax2.scatter(pc + jitter, d, alpha=0.6, s=20, color=f'C{pc}', zorder=3)
    ax2.errorbar(pc, d.mean(), yerr=d.std(), fmt='_', color='black',
                 markersize=15, linewidth=2, capsize=5, zorder=4)

for pc in range(7):
    d0 = df8t_3bit[df8t_3bit['popcount'] == pc]['rbl_voltage'].mean()
    d1 = df8t_3bit[df8t_3bit['popcount'] == pc + 1]['rbl_voltage'].mean()
    vref = (d0 + d1) / 2
    ax2.axhline(y=vref, color='red', linestyle='--', alpha=0.3, linewidth=0.8)

ax2.set_xlabel('Popcount Level', fontsize=11)
ax2.set_ylabel('RBL Voltage (V)', fontsize=11)
ax2.set_title('8T RBL Distribution (3-bit ADC)', fontsize=12)
ax2.set_xticks(range(8))
ax2.set_xticklabels(['PC=0', 'PC=1', 'PC=2', 'PC=3', 'PC=4', 'PC=5', 'PC=6', 'PC=7/8'])
ax2.grid(True, alpha=0.2)

plt.tight_layout()
plt.savefig('mc_3bit_adc.png', dpi=200, bbox_inches='tight')
plt.savefig('mc_3bit_adc.pdf', bbox_inches='tight')
print("Saved: mc_3bit_adc.png/.pdf")

# Print separation table
print("\n" + "="*70)
print("3-BIT ADC SEPARATION (PC=7 and PC=8 merged)")
print("="*70)

print(f"\n{'Levels':>8} {'6T Gap (mV)':>12} {'6T Sep (σ)':>12} "
      f"{'8T Gap (mV)':>12} {'8T Sep (σ)':>12}")
print("-"*60)
for pc in range(7):
    # 6T
    d0 = df6t_3bit[df6t_3bit['popcount'] == pc]['bl_voltage']
    d1 = df6t_3bit[df6t_3bit['popcount'] == pc + 1]['bl_voltage']
    gap_6 = (d0.mean() - d1.mean()) * 1e3
    sig_6 = np.sqrt(d0.std()**2 + d1.std()**2) * 1e3
    sep_6 = gap_6 / sig_6 if sig_6 > 0 else float('inf')

    # 8T
    d0_8 = df8t_3bit[df8t_3bit['popcount'] == pc]['rbl_voltage']
    d1_8 = df8t_3bit[df8t_3bit['popcount'] == pc + 1]['rbl_voltage']
    gap_8 = (d0_8.mean() - d1_8.mean()) * 1e3
    sig_8 = np.sqrt(d0_8.std()**2 + d1_8.std()**2) * 1e3
    sep_8 = gap_8 / sig_8 if sig_8 > 0 else float('inf')

    print(f"{pc}→{pc+1:>5} {gap_6:>12.2f} {sep_6:>12.1f} "
          f"{gap_8:>12.2f} {sep_8:>12.1f}")

# Min gap
gaps_6 = []
gaps_8 = []
for pc in range(7):
    d0 = df6t_3bit[df6t_3bit['popcount'] == pc]['bl_voltage'].mean()
    d1 = df6t_3bit[df6t_3bit['popcount'] == pc + 1]['bl_voltage'].mean()
    gaps_6.append((d0 - d1) * 1e3)
    d0_8 = df8t_3bit[df8t_3bit['popcount'] == pc]['rbl_voltage'].mean()
    d1_8 = df8t_3bit[df8t_3bit['popcount'] == pc + 1]['rbl_voltage'].mean()
    gaps_8.append((d0_8 - d1_8) * 1e3)

print(f"\nMinimum gap: 6T = {min(gaps_6):.2f} mV "
      f"(PC {gaps_6.index(min(gaps_6))}→{gaps_6.index(min(gaps_6))+1})")
print(f"             8T = {min(gaps_8):.2f} mV "
      f"(PC {gaps_8.index(min(gaps_8))}→{gaps_8.index(min(gaps_8))+1})")
print(f"\nImprovement from 4-bit→3-bit ADC:")
print(f"  6T min gap: 0.78 mV (4-bit, PC 7→8) → {min(gaps_6):.2f} mV (3-bit)")
print(f"  8T min gap: 0.14 mV (4-bit, PC 7→8) → {min(gaps_8):.2f} mV (3-bit)")
