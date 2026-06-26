#!/usr/bin/env python3
"""
plot_final_comparison.py — Two-panel figure for the report:
  1. Energy comparison (array + ADC) for 4 configurations
  2. Transistor count for full 64KB IMC SRAM (analytical model)
"""

import matplotlib.pyplot as plt
import numpy as np

# ============================================================
# Energy Data (from Spectre measurements)
# ============================================================

configs = ['6T\nBit-Serial', '8T\nBit-Serial',
           '6T\nBit-Parallel', '8T\nBit-Parallel']

# Array energy (fJ) — measured in Spectre
array_energy = [6766, 5231, 530, 571]

# ADC energy (fJ) — 3-bit flash for BS, 8-bit flash for BP
# 3-bit: 7 comparators × 151 fJ × 8 cycles = 8,456 fJ
# 8-bit flash: 255 comparators × 151 fJ × 1 cycle = 38,505 fJ
adc_energy = [8456, 8456, 38505, 38505]

total_energy = [a + d for a, d in zip(array_energy, adc_energy)]

# ============================================================
# Transistor Count Model (full 64KB SRAM)
# ============================================================
# 64KB = 64 subarrays × 64 rows × 128 cols = 524,288 bits

SUBARRAYS = 64
ROWS = 64
COLS = 128
TOTAL_BITS = SUBARRAYS * ROWS * COLS  # 524,288

# --- Subcircuit transistor counts (hierarchical) ---
T_SRAM6T = 6
T_SRAM8T = 8
T_PRECHARGE = 3        # 3 PMOS (2 pull-up + 1 equalizer)
T_PRECHARGE_SE = 1     # 1 PMOS
T_WRITE_DRIVER = 2     # 2 NMOS
T_SENSE_AMP = 5        # 5 transistors
T_INV = 2
T_AND2 = 6             # nand2(4) + inv(2)
T_AND3 = 8             # nand3(6) + inv(2)
T_DFF = 20             # 8 TG MOSFETs + 4 inv(8) + 4 from clock inv
T_COL_MUX2 = 10        # inv(2) + 8 TG MOSFETs
T_TG_PAIR = 6          # inv(2) + 4 MOSFETs
T_COL_MUX8 = 8 * T_TG_PAIR  # 48
T_DECODER_3TO8 = 3*T_INV + 8*T_AND3 + 8*T_AND2  # 6+64+48 = 118
T_LS_COMP = 13         # 9 MOSFETs + 2 inv(4)
T_WL_DAC = 59          # inv(2) + 8×and2(48) + 1 PMOS + 8 NMOS
T_FULL_ADDER = 42      # 2×xor2(24) + 2×and2(12) + nor2(4) + inv(2)

# --- Cell arrays ---
cells_6t = TOTAL_BITS * T_SRAM6T        # 3,145,728
cells_8t = TOTAL_BITS * T_SRAM8T        # 4,194,304

# --- Base SRAM peripherals (per subarray, ×64) ---
per_sub_precharge_6t = COLS * T_PRECHARGE                    # 384
per_sub_precharge_8t = COLS * T_PRECHARGE + COLS * T_PRECHARGE_SE  # 512
per_sub_row_dec = 2 * T_DECODER_3TO8 + ROWS * T_AND2        # 620
per_sub_col_mux = 8 * (T_COL_MUX8 + T_COL_MUX2)            # 464
per_sub_sa = 8 * T_SENSE_AMP                                 # 40
per_sub_wr = 8 * T_WRITE_DRIVER                              # 16
per_sub_ctrl = 22  # sram_ctrl (~20) + dummy_cell (2)

base_periph_6t = (per_sub_precharge_6t + per_sub_row_dec + per_sub_col_mux
                  + per_sub_sa + per_sub_wr + per_sub_ctrl) * SUBARRAYS
base_periph_8t = (per_sub_precharge_8t + per_sub_row_dec + per_sub_col_mux
                  + per_sub_sa + per_sub_wr + per_sub_ctrl) * SUBARRAYS

# Global: mux tree + address DFFs + clock
global_periph = (6 * 8 * T_COL_MUX2    # 6-level mux × 8 bits
                 + 16 * T_DFF           # 16-bit address
                 + 50)                  # clock buffers

# --- IMC-specific additions (per subarray, ×64) ---

# Bit-Serial: 8 AND gates + 3-bit flash ADC + shift-accumulate register
bs_wl_mask = 8 * T_AND2                             # 48
bs_adc_3bit = 7 * T_LS_COMP + 82                    # 91 + 82 (7-in therm2bin) = 173
bs_shift_acc = (8 * T_FULL_ADDER                     # 8-bit adder for accumulate
                + 11 * T_DFF                         # 11-bit accumulator register
                + 50)                                # shift mux logic
# = 336 + 220 + 50 = 606
bs_imc_per_sub = bs_wl_mask + bs_adc_3bit + bs_shift_acc  # 827

# Bit-Parallel: 8 DACs + 8-bit flash ADC (255 comparators)
bp_dacs = 8 * T_WL_DAC                              # 472
bp_adc_8bit = 255 * T_LS_COMP + 200                 # 3,315 + 200 (encoder) = 3,515
bp_imc_per_sub = bp_dacs + bp_adc_8bit              # 3,987

# Total IMC additions
imc_bs_total = bs_imc_per_sub * SUBARRAYS            # 52,928
imc_bp_total = bp_imc_per_sub * SUBARRAYS            # 255,168

# --- Grand totals ---
total_6t_bs = cells_6t + base_periph_6t + global_periph + imc_bs_total
total_8t_bs = cells_8t + base_periph_8t + global_periph + imc_bs_total
total_6t_bp = cells_6t + base_periph_6t + global_periph + imc_bp_total
total_8t_bp = cells_8t + base_periph_8t + global_periph + imc_bp_total

transistor_totals = [total_6t_bs, total_8t_bs, total_6t_bp, total_8t_bp]
transistor_cells = [cells_6t, cells_8t, cells_6t, cells_8t]
transistor_periph = [base_periph_6t + global_periph,
                     base_periph_8t + global_periph,
                     base_periph_6t + global_periph,
                     base_periph_8t + global_periph]
transistor_imc = [imc_bs_total, imc_bs_total, imc_bp_total, imc_bp_total]

# ============================================================
# Plotting
# ============================================================

fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(13, 5.5))

colors_array = ['#2196F3', '#4CAF50', '#FF9800', '#F44336']
colors_adc = ['#90CAF9', '#A5D6A7', '#FFE0B2', '#FFCDD2']

x = np.arange(len(configs))
bar_width = 0.5

# === Panel 1: Energy ===
bars_array = ax1.bar(x, array_energy, bar_width, label='Array Energy',
                     color=colors_array, edgecolor='black', linewidth=0.5)
bars_adc = ax1.bar(x, adc_energy, bar_width, bottom=array_energy,
                   label='ADC Energy', color=colors_adc,
                   edgecolor='black', linewidth=0.5, hatch='//')

ax1.set_ylabel('Energy per MAC (fJ)', fontsize=11)
ax1.set_title('Total Energy: Array + ADC', fontsize=12)
ax1.set_xticks(x)
ax1.set_xticklabels(configs, fontsize=9)
ax1.legend(fontsize=9, loc='upper left')

# Value labels on top
for i, (arr, adc, tot) in enumerate(zip(array_energy, adc_energy, total_energy)):
    ax1.text(i, tot + 500, f'{tot:,.0f}', ha='center', va='bottom',
             fontsize=9, fontweight='bold')
    # Array portion label
    ax1.text(i, arr/2, f'{arr:,.0f}', ha='center', va='center',
             fontsize=7, color='white', fontweight='bold')
    # ADC portion label
    ax1.text(i, arr + adc/2, f'{adc:,.0f}', ha='center', va='center',
             fontsize=7)

ax1.set_ylim(0, max(total_energy) * 1.15)
ax1.grid(True, alpha=0.2, axis='y')

# === Panel 2: Transistor Count ===
bars_cells = ax2.bar(x, transistor_cells, bar_width, label='Cell Array',
                     color=colors_array, edgecolor='black', linewidth=0.5)
bars_per = ax2.bar(x, transistor_periph, bar_width, bottom=transistor_cells,
                   label='Base Peripherals', color='#E0E0E0',
                   edgecolor='black', linewidth=0.5)
bars_imc = ax2.bar(x, transistor_imc, bar_width,
                   bottom=[c+p for c,p in zip(transistor_cells, transistor_periph)],
                   label='IMC Additions', color=colors_adc,
                   edgecolor='black', linewidth=0.5, hatch='//')

ax2.set_ylabel('Total Transistors', fontsize=11)
ax2.set_title('64KB SRAM Transistor Count', fontsize=12)
ax2.set_xticks(x)
ax2.set_xticklabels(configs, fontsize=9)
ax2.legend(fontsize=8, loc='upper left')

# Value labels
for i, (tot, cells, imc) in enumerate(zip(transistor_totals, transistor_cells, transistor_imc)):
    ax2.text(i, tot + 50000, f'{tot/1e6:.2f}M', ha='center', va='bottom',
             fontsize=9, fontweight='bold')

ax2.set_ylim(0, max(transistor_totals) * 1.12)
ax2.grid(True, alpha=0.2, axis='y')

# Format y-axis with M suffix
from matplotlib.ticker import FuncFormatter
ax2.yaxis.set_major_formatter(FuncFormatter(lambda x, _: f'{x/1e6:.1f}M'))

plt.tight_layout()
plt.savefig('imc_final_comparison.png', dpi=200, bbox_inches='tight')
plt.savefig('imc_final_comparison.pdf', bbox_inches='tight')
print("Saved: imc_final_comparison.png/.pdf")

# Print summary
print("\n" + "="*70)
print("FINAL 4-CONFIGURATION COMPARISON")
print("="*70)
print(f"\n{'Config':<20} {'Array(fJ)':>10} {'ADC(fJ)':>10} {'Total(fJ)':>10} "
      f"{'Transistors':>12}")
print("-"*70)
for i, cfg in enumerate(['6T Bit-Serial', '8T Bit-Serial',
                          '6T Bit-Parallel', '8T Bit-Parallel']):
    print(f"{cfg:<20} {array_energy[i]:>10,} {adc_energy[i]:>10,} "
          f"{total_energy[i]:>10,} {transistor_totals[i]:>12,}")

print(f"\n{'Component':<25} {'6T BS':>12} {'8T BS':>12} {'6T BP':>12} {'8T BP':>12}")
print("-"*70)
print(f"{'Cell array':<25} {cells_6t:>12,} {cells_8t:>12,} {cells_6t:>12,} {cells_8t:>12,}")
print(f"{'Base peripherals':<25} {transistor_periph[0]:>12,} {transistor_periph[1]:>12,} "
      f"{transistor_periph[2]:>12,} {transistor_periph[3]:>12,}")
print(f"{'IMC additions':<25} {imc_bs_total:>12,} {imc_bs_total:>12,} "
      f"{imc_bp_total:>12,} {imc_bp_total:>12,}")
print(f"{'  WL mask/DAC':<25} {bs_wl_mask*64:>12,} {bs_wl_mask*64:>12,} "
      f"{bp_dacs*64:>12,} {bp_dacs*64:>12,}")
print(f"{'  ADC':<25} {(bs_adc_3bit)*64:>12,} {(bs_adc_3bit)*64:>12,} "
      f"{bp_adc_8bit*64:>12,} {bp_adc_8bit*64:>12,}")
print(f"{'  Accumulator':<25} {bs_shift_acc*64:>12,} {bs_shift_acc*64:>12,} "
      f"{'—':>12} {'—':>12}")
