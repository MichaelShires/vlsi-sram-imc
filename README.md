# SRAM-Based In-Memory Computing: 6T vs 8T and Bit-Serial vs Bit-Parallel

Modeling and evaluation of SRAM in-memory computing (IMC) tradeoffs for edge-AI
multiply-accumulate (MAC) workloads. A 64 KB SRAM macro with hierarchical
subarrays, peripheral logic, and low-resolution flash ADCs is characterized
across two design axes:

- **Bitcell topology** — 6T (dense, shared read/write port) vs 8T (isolated RWL/RBL read path)
- **Compute style** — bit-serial vs bit-parallel multiply-accumulate, plus a bank-level (BLIMP-style) digital baseline

All circuits are simulated at the transistor level in **Cadence Spectre** using
the open **FreePDK45** process at 1.1 V, with a 4 ns (250 MHz) clock.

> Course project for **ECE 6332: VLSI Design**, University of Virginia.
> Authors: **William Colwell, Maiva Ndjiakou, Michael Shires**.

---

## Key Results

### Energy per MAC (8-element, 8-bit dot product)

| Architecture            | Array (fJ) | + ADC/Peripheral | Cycles | Notes |
|-------------------------|-----------:|-----------------:|:------:|-------|
| 6T Bit-Serial           | 6,766      | 16,438           | 8      | 4-bit flash ADC × 8 |
| **8T Bit-Serial**       | **5,231**  | **14,903**       | 8      | Best practical low-power point |
| 6T Bit-Parallel (flash) | 530        | 39,035           | 2      | 8-bit flash ADC dominates energy |
| 8T Bank-Level (BLIMP)   | 6,428      | 6,428            | 9      | Digital PE, no ADC |
| 6T Bank-Level (BLIMP)   | 25,470     | 25,470           | 9      | Full transistor-level PE |

**Takeaways**

- **Bitline length dominates subarray energy.** A row-count sweep (13 configs)
  showed 512 rows cost ~73% more than 64 rows, while column count changes energy
  by <4%. The macro uses **64×128 subarrays**.
- **8T is strongly preferred for IMC.** Its isolated read path eliminates
  read-disturb during multi-wordline activation and lowers bit-serial array
  energy by ~23% and bank-level by ~75%.
- **ADC energy dominates analog IMC.** The bit-parallel 8-bit flash ADC adds
  ~38,500 fJ (≈73× the array energy), making bit-serial with a small 4-bit ADC
  the better low-power choice.
- **ADC robustness.** Monte Carlo of the 3-bit flash ADC (180 samples, 30 mV Vth σ)
  shows a worst-case adjacent-code separation of ~17.5σ.

See [`docs/IMC_Review.md`](docs/IMC_Review.md) for the full six-configuration
comparison and [`docs/PLAN.md`](docs/PLAN.md) for the complete design plan and
sweep methodology.

---

## How It Works

The bitline acts as an analog accumulation node. When several wordlines are
activated at once, the bitline voltage encodes the popcount of the stored 1s —
the physics of charge sharing performs the multiply-accumulate "for free."

- **Bit-serial:** one input bit-slice per cycle; multiple WLs fire, a multi-level
  ADC reads the partial sum, and a shift-accumulate register combines 8 cycles.
- **Bit-parallel:** all input bits applied simultaneously via binary-weighted WL
  voltages (a DAC per row); a single high-resolution conversion yields the result.
- **Bank-level (BLIMP):** standard digital reads feed a transistor-level
  processing element (walker registers + 8-bit ALU + accumulator) at the bank
  interface; no analog tricks.

Because full transistor-level simulation of 64 KB (3M+ devices) is intractable,
subarrays are modeled with a **pi-model** (corner cells + WL/BL RC networks +
local peripherals), which scales to the full macro in Spectre.

---

## Repository Layout

```
vlsi-sram-imc/
├── README.md
├── docs/
│   ├── PLAN.md                     # Full design plan, sweeps, architectures
│   ├── IMC_Review.md               # 6-config (3 arch × 2 cell) comparison
│   ├── report.tex                  # IEEE-format final report (LaTeX)
│   ├── PIM_Architecture.txt        # Architecture notes
│   └── VLSI_FinalPresentation.pptx
├── scripts/
│   ├── build_*.py                  # Netlist + Ocean testbench generators
│   ├── plot_*.py                   # Result plotting
│   └── run_sweep*.sh               # Batch sweep runners
├── figures/                        # Final report figures (fig0–fig8)
│   └── supplementary/              # Intermediate analysis plots
└── results/                        # Spectre-extracted CSV data and logs
```

### Selected scripts

| Script | Purpose |
|--------|---------|
| `build_subarray_sweep_v2.py` | 13-config subarray energy/signal-integrity sweep |
| `build_imc_bs.py` / `build_imc_bs_8t.py` | Bit-serial MAC (6T / 8T) |
| `build_imc_bp.py` / `build_imc_bp_8t.py` | Bit-parallel MAC (6T / 8T) |
| `build_imc_bank_v2.py` / `build_imc_bank_8t.py` | Bank-level PE (6T / 8T) |
| `build_64kb.py` | Full 64 KB macro assembly (pi-model) |
| `build_mc.py` / `build_mc_8t.py` | ADC Monte Carlo robustness |
| `build_flash_adc_test.py` | Flash ADC characterization |

---

## Reproducing the Simulations

The build scripts are SPICE/Ocean **generators** — they emit netlists and
`ocean` replay scripts that run in Cadence Spectre against FreePDK45 device
models. They were developed and run on a UVA ECE compute server.

```bash
# 1. Generate a testbench
python3 scripts/build_imc_bs.py

# 2. Run in Cadence Spectre (server with FreePDK45 + Cadence tools)
ocean -nograph -log sim.log -replay <generated_script>.ocn

# 3. Plot extracted results locally
python3 scripts/plot_final_comparison.py
```

Plotting scripts require `matplotlib` and `numpy`. The Spectre/Ocean steps
require a Cadence installation and the FreePDK45 PDK and are not reproducible
without that environment; the extracted data in `results/` and the figures in
`figures/` capture the outcomes.

---

## References

1. K. Yoshioka et al., "A Review of SRAM-based Compute-in-Memory Circuits," arXiv:2411.06079, 2024.
2. D. Kushwaha et al., "SRAM-Based Analog Compute-In-Memory Architecture Using C-2C Ladder," ISQED, 2024.
3. "A Novel 8T SRAM-Based In-Memory Computing Architecture for Multi-Bit MAC and Logic Operations," arXiv:2512.00441, 2025.
4. H. Jiang et al., "ADC Design Exploration for Compute-in-Memory Accelerators," IEEE Design & Test, 2022.
5. B. Razavi, "The StrongARM Latch," IEEE Solid-State Circuits Magazine, 2015.

---

*Academic coursework, shared for reference and educational use.*
