#!/usr/bin/env python3
"""
plot_sweep_v2.py — Analyze subarray sweep v2 results.

Three-panel figure:
  1. Read energy vs config (grouped by row count, colored)
  2. Read energy vs rows (shows dominant row-count effect)
  3. BL differential vs rows (signal integrity)
"""

import pandas as pd
import matplotlib.pyplot as plt
import numpy as np

# Load results (skip last empty row)
df = pd.read_csv('sweep_v2_results.csv')
df = df.dropna(subset=['rows'])
df['rows'] = df['rows'].astype(int)
df['cols'] = df['cols'].astype(int)
df['E_read_fJ'] = df['E_read_net'] * 1e15  # convert J to fJ
df['E_write_fJ'] = df['E_write_net'] * 1e15
df['label'] = df.apply(lambda r: f"{r['rows']}×{r['cols']}", axis=1)
df['n_sub'] = df['n_sub'].astype(int)

# Sort by E_read
df = df.sort_values('E_read_fJ')

# Color map by row count
row_colors = {32: '#2196F3', 64: '#4CAF50', 128: '#FF9800', 256: '#F44336', 512: '#9C27B0'}

fig, ax = plt.subplots(1, 1, figsize=(7, 5))

from matplotlib.patches import Patch

for _, row in df.iterrows():
    ax.scatter(row['rows'], row['E_read_fJ'],
               c=row_colors[row['rows']], s=100 + row['cols']/2,
               edgecolors='black', linewidth=0.5, zorder=3)
    ax.annotate(f"{row['cols']}c", (row['rows'], row['E_read_fJ']),
                textcoords="offset points", xytext=(5, 5), fontsize=7)

# Add trend line (average per row count)
row_means = df.groupby('rows')['E_read_fJ'].mean()
ax.plot(row_means.index, row_means.values, 'k--', linewidth=1.5, alpha=0.5, label='Mean per row count')
ax.set_xlabel('Number of Rows (BL length)', fontsize=11)
ax.set_ylabel('Read Energy (fJ)', fontsize=11)
ax.set_title('Read Energy vs Subarray Size', fontsize=12)
ax.set_xscale('log', base=2)
ax.set_xticks([32, 64, 128, 256, 512])
ax.set_xticklabels(['32', '64', '128', '256', '512'])

legend_elements = [Patch(facecolor=row_colors[r], label=f'{r} rows') for r in sorted(row_colors.keys())]
legend_elements.append(plt.Line2D([0], [0], color='k', linestyle='--', alpha=0.5, label='Mean per row count'))
ax.legend(handles=legend_elements, fontsize=8)
ax.grid(True, alpha=0.3)

plt.tight_layout()
plt.savefig('subarray_sweep_v2.png', dpi=200, bbox_inches='tight')
plt.savefig('subarray_sweep_v2.pdf', bbox_inches='tight')
print("Saved: subarray_sweep_v2.png/.pdf")

# Print summary table
print("\n" + "="*80)
print("SUBARRAY SWEEP v2 — SUMMARY (sorted by read energy)")
print("="*80)
print(f"{'Config':>10} {'Rows':>5} {'Cols':>5} {'#Sub':>5} {'Mux':>4} "
      f"{'E_read(fJ)':>11} {'BL_diff(mV)':>12} {'Func':>5}")
print("-"*80)
for _, r in df.iterrows():
    mux = int(np.log2(r['n_sub'])) if r['n_sub'] > 1 else 0
    print(f"{r['label']:>10} {r['rows']:>5} {r['cols']:>5} {r['n_sub']:>5} {mux:>4} "
          f"{r['E_read_fJ']:>11.0f} {r['bl_diff_mv']:>12.1f} {r['func_ok']:>5.0f}")

# Key findings
print("\n" + "="*80)
print("KEY FINDINGS")
print("="*80)
e_by_rows = df.groupby('rows')['E_read_fJ'].agg(['mean', 'std', 'min', 'max'])
print("\nEnergy by row count (BL length):")
for rows, stats in e_by_rows.iterrows():
    print(f"  {rows:>4} rows: {stats['mean']:>7.0f} fJ avg "
          f"(range {stats['min']:.0f}-{stats['max']:.0f}, "
          f"spread {(stats['max']-stats['min'])/stats['mean']*100:.1f}%)")

print(f"\nBest config:  {df.iloc[0]['label']} at {df.iloc[0]['E_read_fJ']:.0f} fJ")
print(f"Worst config: {df.iloc[-1]['label']} at {df.iloc[-1]['E_read_fJ']:.0f} fJ")
print(f"Range: {df.iloc[-1]['E_read_fJ']/df.iloc[0]['E_read_fJ']:.2f}x")

print(f"\nRow count is {(e_by_rows.loc[512,'mean']-e_by_rows.loc[64,'mean'])/e_by_rows.loc[64,'mean']*100:.0f}% "
      "more expensive at 512 rows vs 64 rows (BL length effect)")

# Within-row variation
for rows in [64, 128, 256, 512]:
    subset = df[df['rows'] == rows]
    if len(subset) > 1:
        spread = (subset['E_read_fJ'].max() - subset['E_read_fJ'].min()) / subset['E_read_fJ'].mean() * 100
        print(f"  {rows}-row configs: column variation = {spread:.1f}%")
