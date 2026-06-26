#!/usr/bin/env python3
"""Energy comparison: Array + ADC for 4 IMC configurations."""

import matplotlib.pyplot as plt
import numpy as np

configs = ['6T\nBit-Serial', '8T\nBit-Serial',
           '6T\nBit-Parallel', '8T\nBit-Parallel']

array_energy = [6766, 5231, 530, 571]
adc_energy = [8456, 8456, 38505, 38505]
total_energy = [a + d for a, d in zip(array_energy, adc_energy)]

colors_array = ['#2196F3', '#4CAF50', '#FF9800', '#F44336']
colors_adc = ['#90CAF9', '#A5D6A7', '#FFE0B2', '#FFCDD2']

fig, ax = plt.subplots(figsize=(7, 5))
x = np.arange(len(configs))
bar_width = 0.5

bars_array = ax.bar(x, array_energy, bar_width, label='Array Energy',
                    color=colors_array, edgecolor='black', linewidth=0.5)
bars_adc = ax.bar(x, adc_energy, bar_width, bottom=array_energy,
                  label='ADC Energy', color=colors_adc,
                  edgecolor='black', linewidth=0.5, hatch='//')

ax.set_ylabel('Energy per MAC (fJ)', fontsize=11)
ax.set_title('Total Energy: Array + ADC', fontsize=12)
ax.set_xticks(x)
ax.set_xticklabels(configs, fontsize=10)
ax.legend(fontsize=9, loc='upper left')

for i, (arr, adc, tot) in enumerate(zip(array_energy, adc_energy, total_energy)):
    ax.text(i, tot + 500, f'{tot:,.0f}', ha='center', va='bottom',
            fontsize=10, fontweight='bold')
    ax.text(i, arr / 2, f'{arr:,.0f}', ha='center', va='center',
            fontsize=8, color='white', fontweight='bold')
    ax.text(i, arr + adc / 2, f'{adc:,.0f}', ha='center', va='center',
            fontsize=8)

ax.set_ylim(0, max(total_energy) * 1.15)
ax.grid(True, alpha=0.2, axis='y')

plt.tight_layout()
plt.savefig('energy_comparison.png', dpi=200, bbox_inches='tight')
plt.savefig('energy_comparison.pdf', bbox_inches='tight')
print("Saved: energy_comparison.png/.pdf")
