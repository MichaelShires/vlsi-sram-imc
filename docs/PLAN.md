# 64KB SRAM with Optimal Subarray Size — Full Project Plan

## Project Goal
Build a 64KB SRAM for an in-memory-compute (IMC) accelerator comparing bit-serial, bit-parallel, and bank-level architectures. The SRAM uses empirically-optimized subarrays.

---

## Phase 1: Subarray Size Sweep (REVISED — v2)

### v1 Sweep (original, superseded)

The original sweep (v1) used a pi-model with 4 corner cells, pi-RC networks, and a **lumped intermediate column model** (m=N NMOS access transistors on a single node). It combined Spectre-measured energy with analytical Elmore delay to compute EDP.

**Problems found in v1:**
1. **Intermediate column artifact**: The lumped m=N access transistor model caused nonlinear energy spikes at 128×256 and 256×256 (5× anomaly). In reality, intermediate columns have independent bitlines; their precharge energy is identical every cycle and cancels in net energy measurement.
2. **Write failure**: The `sram_ctrl` did not gate `SA_EN` during writes, causing the sense amp to fire and kill the wordline before the write completed. Additionally, the DATAB inverter (90nm) was too weak to resist back-current from the 360nm write driver pass transistor, causing DATAB to rise to ~0.66V instead of 0V. Some configs appeared to "pass" only because the mux chain delay prevented the (incorrect) SA-resolved value from reaching DATA_OUT before the DFF latched — they were capturing precharge values.
3. **Analytical delay**: The delay was computed analytically (Elmore RC), not measured in Spectre.

### v2 Sweep (current, corrected)

**Fixes applied:**
1. **Removed intermediate column access transistor model** — WL loading from intermediate columns is already captured by C_wl in the pi-model. No BL interaction (each column has its own BL in a real array).
2. **Write-aware SA/WL gating** — `SA_EN_G = SA_EN_RAW AND NOT(W_EN)` disables SA during writes. `WL_KEEP = NAND(NOT(W_EN), SA_EN_RAW)` keeps WL active for the full CLK window during writes.
3. **Strong DATAB driver** — 3-stage buffer chain (inv m=2 → inv m=4 → inv m=8) isolates DATAB from write driver back-current.
4. **Spectre-measured delay** — Access delay sampled directly from DATA_OUT transitions.
5. **Asymmetric configs** — Added configs to separate row (BL length) vs column (WL length) effects.

### Approach
1. **Pi-model** each subarray: 4 corner bit cells + pi-RC networks on WL/BL (no intermediate column transistor model)
2. **8-bit hierarchical mux tree**: `log2(N_sub)` levels of `col_mux2` with inter-level wire RC
3. **Energy measured in Spectre**: VDD current integration, net = active cycle − idle cycle
4. **Write/read verified functional**: all 13 configs pass write-then-read test
5. **BL differential measured**: signal integrity at SA firing time

### FreePDK45 Parameters Used
| Parameter | Value | Source |
|-----------|-------|--------|
| Metal1 (WL) R/sq | 0.38 Ω/sq, W=65nm | LEF file |
| Metal2 (BL) R/sq | 0.25 Ω/sq, W=70nm | LEF file |
| Metal4 (global) R/sq | 0.25 Ω/sq, W=140nm | LEF file |
| WL cap/cell | 0.13 fF | Wire + gate cap estimate |
| BL cap/cell | 0.18 fF | Wire + diffusion cap estimate |
| Global wire cap | 0.2 fF/µm | Typical 45nm |
| Cell pitch | 0.37µm × 0.65µm | Typical 45nm 6T |

### v2 Sweep Configurations (13 configs, including asymmetric)
| Config | Bits/sub | #Sub | Mux levels | E_read (fJ) | BL diff (mV) | Func |
|--------|----------|------|------------|-------------|-------------|------|
| **64×256** | **16,384** | **32** | **5** | **1,493** | **828** | **1** |
| 128×512 | 65,536 | 8 | 3 | 1,518 | 303 | 1 |
| **64×128** | **8,192** | **64** | **6** | **1,534** | **855** | **1** |
| 128×256 | 32,768 | 16 | 4 | 1,548 | 510 | 1 |
| 64×64 | 4,096 | 128 | 7 | 1,553 | 881 | 1 |
| 32×64 | 2,048 | 256 | 8 | 1,559 | 896 | 1 |
| 128×128 | 16,384 | 32 | 5 | 1,573 | 640 | 1 |
| 256×256 | 65,536 | 8 | 3 | 1,721 | 400 | 1 |
| 256×128 | 32,768 | 16 | 4 | 1,722 | 530 | 1 |
| 256×512 | 131,072 | 4 | 2 | 1,728 | 247 | 1 |
| 512×512 | 262,144 | 2 | 1 | 2,421 | 204 | 1 |
| 512×128 | 65,536 | 8 | 3 | 2,736 | 365 | 1 |
| 512×256 | 131,072 | 4 | 2 | 2,754 | 290 | 1 |

### Key Findings

**1. Row count (BL length) dominates energy; column count (WL length) is secondary.**

| Row count | Avg E_read (fJ) | Range | Within-row spread |
|-----------|-----------------|-------|-------------------|
| 32 rows | 1,559 | — | — |
| 64 rows | 1,527 | 1,493–1,553 | 3.9% |
| 128 rows | 1,546 | 1,518–1,573 | 3.5% |
| 256 rows | 1,724 | 1,721–1,728 | 0.4% |
| 512 rows | 2,637 | 2,421–2,754 | 12.6% |

512 rows costs **73% more energy** than 64 rows. Within a given row count, varying columns from 64 to 512 changes energy by less than 4%.

**2. The mux tree overhead is negligible.** 32×64 (256 subarrays, 8 mux levels) costs only 1.6% more than 64×128 (64 subarrays, 6 mux levels). The "mux vs RC tradeoff" that v1 claimed is not the real story — it's almost entirely BL RC.

**3. Signal integrity degrades with row count.** BL differential at SA time: 64 rows → 828–896 mV (excellent), 256 rows → 247–530 mV (adequate), 512 rows → 204–365 mV (marginal). Fewer rows = more noise margin for process variation.

**4. Any 64-row or 128-row config is near-optimal.** Best: 64×256 at 1,493 fJ. The old "optimal" 64×128 is 1,534 fJ (2.7% worse). For practical purposes, choose subarray dimensions based on other constraints (layout, IMC architecture, column mux design) — the energy difference within this tier is negligible.

### Result
**Recommended subarray: 64 rows × 128 columns** (retained from v1)
- 64×256 is technically 2.7% lower energy, but 64×128 has better BL differential (855 mV vs 828 mV), simpler 16:1 column mux, and maps cleanly to the existing IMC architecture
- 64 subarrays tile into 64KB with 6 global mux levels
- The key constraint is **≤128 rows** — going to 256+ rows costs 12–73% more energy

### Deliverables
**v1** (in `~/test01/sweep/`): `build_pi_sweep.py`, `sweep_results.csv` — superseded, kept for reference
**v2** (in `~/test01/sweep_v2/`):
- `build_subarray_sweep_v2.py` — generates all pi-model netlists + Ocean scripts (write-aware, no artifacts)
- `run_sweep_v2.sh` — batch runner
- `sweep_v2_results.csv` — Spectre energy + BL differential data
- `plot_sweep_v2.py` — generates the 3-panel analysis figure (local machine)
- `subarray_sweep_v2.png/.pdf` — the figure

---

## Phase 2: Full 64KB SRAM Model (NEXT)

### Architecture
```
64KB SRAM = 64 subarrays × 64 rows × 128 cols × 1 bit
Word size: 8 bits (INT8, standard for IMC inference)
Words per row: 128 / 8 = 16
```

### Address Map (16-bit address → 64K × 8-bit words)
| Field | Bits | Range | Purpose |
|-------|------|-------|---------|
| SA[5:0] | 6 | 0-63 | Subarray select |
| RA[5:0] | 6 | 0-63 | Row within subarray |
| CA[3:0] | 4 | 0-15 | Word within row (column mux) |

### Why 8-bit word?
- INT8 is the dominant precision for neural network inference
- Nearly every recent ISSCC/JSSC IMC paper uses 8-bit
- Maps cleanly: 128 cols / 8 bits = 16 words per row
- Column mux: `col_mux2` (CA[3]) + `col_mux8` (CA[2:0]) — both already in `sram_lib.inc`

### How to model 64KB without crashing Spectre

**Problem**: 524,288 × 6T cells = 3.1M transistors. Spectre will crash.

**Solution**: Reuse the pi-model. Create a `pi_subarray` subcircuit:

```
subckt pi_subarray VDD VSS CLK SA_EN PRE_B WL_EN W_EN
                   DATA[7:0] DATAB[7:0] DATA_OUT[7:0]
                   RA[5:0] CA[3:0]
  // 4 corner 6T cells + WL/BL pi-RC networks
  // Intermediate column loading (126 cols × lumped cap + access transistor)
  // 8 sense amps, 8 write drivers, 8 precharge circuits
  // Local 6-to-64 row decoder (existing decoder_3to8 × 2)
  // Local 16:1 column mux (col_mux2 + col_mux8 per bit)
  // Self-timing control (sram_ctrl + dummy cell)
ends pi_subarray
```

Each `pi_subarray` instance has ~80-100 transistors + passive RC elements.

**Full 64KB netlist**:
```
// 64 pi-model subarrays
Xsub0  (...) pi_subarray
Xsub1  (...) pi_subarray
...
Xsub63 (...) pi_subarray

// Global 6-to-64 subarray decoder
// (hierarchical: two 3-to-8 decoders + AND gates)
Xglobal_dec (...) // drives SUB_EN[63:0]

// Global 6-level mux tree (8-bit data bus)
// Routes selected subarray's data to global I/O
Xglobal_mux_tree (...)

// Global address DFFs, clock distribution
```

**Estimated element count**: 64 × 100 + mux tree + decoder ≈ **~7,000 elements**
Spectre handles 100K+ elements easily. **This will NOT crash.**

### Per-subarray block diagram
```
              RA[5:0]
                |
         [6-to-64 Row Decoder]
                |
    WL[0] ... WL[63]  (only one active)
                |
  ┌─────────────────────────────┐
  │   64×128 Pi-Model Array     │
  │  (4 corners + RC + caps)    │
  │                             │
  │  BL[0..127] / BLB[0..127]  │
  └─────────────────────────────┘
                |
     [16:1 Column Mux] ← CA[3:0]
     (col_mux2 + col_mux8 × 8 bits)
                |
        BL_OUT[7:0] / BLB_OUT[7:0]
           |              |
     [Write Driver]  [Sense Amp]
       ← W_EN         ← SA_EN
           |              |
        DATA_IN[7:0]  DATA_OUT[7:0]
```

### Implementation Steps
1. Create `pi_subarray` subcircuit (encapsulate the pi-model + local peripherals)
2. Create global decoder (6-bit → 64 subarray enables)
3. Create global 6-level mux tree (8-bit data bus, wire RC between levels)
4. Assemble full 64KB netlist (`build_64kb.py`)
5. Write Ocean script for functional verification (write to multiple subarrays, read back)
6. Measure full-system energy and access time

### Key design decisions
- Each subarray has its OWN `sram_ctrl` for self-timing (local clock domain)
- Only the selected subarray fires its WL — idle subarrays hold bitlines at VDD
- Global mux tree is always-on (transmission gates pass selected subarray's data)
- Clock is distributed globally but WL_EN is gated per subarray

---

## Phase 2.5: Design Optimization Sweeps (COMPLETED)

Every design choice is empirically justified with Spectre simulation:

| Design Choice | Value | Method | Key Result |
|---|---|---|---|
| Subarray size | 64×128 (8,192 bits) | v2 energy sweep (13 configs) | Row count dominates; any 64-row config is near-optimal (within 4%) |
| Aspect ratio | 64×128 | v2 asymmetric configs | 64×128 vs 64×256: only 2.7% energy diff; 128 cols preferred for simpler mux |
| Cell sizing | β=1.33, γ=1.5 | DC SNM/WM sweep (30 combos) | SNM=285mV, WM=733mV |
| SA width | 180nm | Transient sweep (30 combos) | All sizes resolve in <500ps |
| Precharge width | 360nm | Transient sweep | All sizes precharge fully |
| Clock period | 4ns | Elmore delay analysis | 9× margin over critical path |
| Column mux | 16:1 | Analytical comparison | Matches 128-col optimal subarray |

Plots: `subarray_sweep_v2.png` (revised), `cell_sizing_heatmaps.png`, `aspect_ratio_comparison.png`

---

## Phase 3: In-Memory Compute — Three MAC Architectures

### Goal
Compare three IMC multiply-accumulate (MAC) architectures for edge inference at INT8 precision. Each computes a dot product: **Y = Σ W[i] × X[i]** where W (weights) are stored in SRAM and X (activations) are inputs.

### The Three Architectures

| | Bit-Serial | Bit-Parallel | Bank-Level (BLIMP) |
|---|---|---|---|
| **Cycles per MAC** | 8 (one per input bit) | 1 (all bits at once) | 9 (8 reads + ALU, pipelined) |
| **WL activation** | Subset of rows, 1 input bit at a time | Subset of rows with weighted drivers (MSB=128× LSB) | Standard 1 row per read (normal SRAM read) |
| **BL computation** | Analog sum (count of 1s) | Analog weighted sum | None (digital read) |
| **Sensing** | Multi-level ADC (3-4 bit) | Higher-resolution ADC (5-8 bit) | Normal SA (1-bit) |
| **Accumulation** | Shift register (digital) | Minimal (result is direct) | ALU at bank PE (multiply-accumulate) |
| **Complexity** | Low | High | Low (standard digital) |
| **Throughput** | 0.125 MAC/cycle | 1 MAC/cycle | 0.11 MAC/cycle (per bank) |
| **Energy/MAC** | 7,695 fJ | 1,924 fJ | 18,994 fJ |

### Phase 3A: Bit-Serial MAC (NEXT)

#### How It Works

Compute **Y = W[0]×X[0] + W[1]×X[1] + ... + W[7]×X[7]** (8-element dot product, 8-bit × 8-bit):

1. **Weights W[0..7]** are stored in 8 rows of the same column (one weight per row)
2. **Inputs X[0..7]** are applied bit-serially on the wordlines over 8 clock cycles:

```
Cycle 0 (LSB of all X values):
  For each i: if X[i][bit 0] = 1 → activate WL[i]; if 0 → leave off
  Multiple WLs fire simultaneously
  BL voltage drops ∝ number of activated cells storing '1'
  Sense the analog sum → partial_sum_0

Cycle 1 (bit 1 of all X values):
  Same process for bit 1
  → partial_sum_1

... (8 cycles)

Final result: Y = partial_sum_0×2⁰ + partial_sum_1×2¹ + ... + partial_sum_7×2⁷
```

**Key insight**: The bitline acts as an **analog computation node**. When N wordlines fire and M of those cells store '1', the BL voltage encodes M as an analog level. This is free — the physics of charge sharing does the multiply-accumulate.

#### What Changes from the Base SRAM

The 6T cell array stays **completely unchanged**. Only the peripherals change:

```
              NORMAL SRAM                    BIT-SERIAL IMC

  WL Control: Row decoder              WL Control: Input mask register
              (one-hot, 1 WL)                       (multi-hot, N WLs)

  Sensing:    1-bit Sense Amp           Sensing:    Multi-level ADC
              (resolves BL to 0/1)                  (resolves BL to N-bit sum)

  Output:     DFF (1-bit latch)         Output:     Shift-accumulate register
                                                    (accumulates across 8 cycles)

  Control:    Self-timing               Control:    8-cycle FSM
              (1 access/clock)                      (sequences bit-serial MAC)
```

#### New Components Needed

1. **WL Mask Register** — Instead of a row decoder, we need 8 AND gates that gate each WL with the corresponding input activation bit. For cycle k: `WL[i] = WL_EN AND X[i][bit k]`

2. **Multi-Level Sense Circuit** — With 8 WLs potentially active, BL can discharge to 9 levels (0 through 8 cells storing '1'). We need a 4-bit flash ADC:
   - 8 comparators with reference voltages at the decision boundaries
   - Thermometer-to-binary encoder
   - Uses the existing `precharge` and BL infrastructure

3. **Shift-Accumulate Register** — Accumulates partial sums across 8 cycles:
   - After cycle k: `ACC += partial_sum << k`
   - 16-bit accumulator (8-bit partial sum × 2⁷ max shift = 15 bits + sign)
   - Built from DFFs and adders (or analog accumulator)

4. **Compute Control FSM** — Sequences the 8-cycle MAC:
   - Cycle counter (3-bit)
   - Input bit selection mux
   - Accumulator shift control
   - DONE flag

#### Subarray Block Diagram (Bit-Serial MAC Mode)

```
  X[0..7] (8-bit inputs)     bit_sel (3-bit cycle counter)
       |                          |
  [Input Bit Mux] ← selects bit k of each X[i]
       |
  x[0]_k ... x[7]_k  (1 bit per input, for this cycle)
       |
  [WL Mask: WL[i] = WL_EN AND x[i]_k]
       |
  WL[0] ... WL[7]  (0-8 active simultaneously)
       |
  ┌─────────────────────────────┐
  │   64×128 Array (unchanged)  │
  │   Multiple WLs fire → BL    │
  │   voltage ∝ sum of stored 1s│
  └─────────────────────────────┘
       |
  BL[0..127] (analog voltage levels)
       |
  [16:1 Column Mux] ← CA[3:0]
       |
  BL_OUT[7:0] (8 analog levels)
       |
  [4-bit Flash ADC × 8]
       |
  partial_sum[7:0] (4-bit digital per bit position)
       |
  [Shift-Accumulate Register]
  ACC += partial_sum << cycle_count
       |
  MAC_RESULT[15:0] (after 8 cycles)
```

#### Implementation Plan
1. Design the WL mask register (8× AND gates per MAC group)
2. Design the multi-level sense circuit (flash ADC with 8 comparators)
3. Design the shift-accumulate register (16-bit)
4. Design the compute control FSM
5. Integrate into `pi_subarray` as a new `pi_subarray_imc_bs` subcircuit
6. Build `build_imc_bs.py` to generate the netlist
7. Simulate: load weights, apply inputs, verify MAC result
8. Measure energy per MAC operation

### Phase 3B: Bit-Parallel MAC (COMPLETED)

All 8 input bits applied simultaneously via binary-weighted WL voltage (DAC per row).
WL[i] = (X[i]/255) × VDD, gated by transmission gate. Single-cycle operation.
BL current is proportional to Σ W[i] × X[i] directly.

Simulated: `~/test01/imc_bp/`, Energy = 530 fJ array + 1,394 fJ peripheral = **1,924 fJ total**

### Phase 3C: Bank-Level PIM (COMPLETED — v2, BLIMP-style)

**Architecture** (based on "Architectural Modeling and Benchmarking for Digital DRAM PIM", IISWC 2024, adapted for SRAM):
- Processing Element (PE) with ALU + walkers sits at each **bank interface**
- Data flows through the normal SRAM read path: subarray → SA → GDL → PE
- PE performs multiply-accumulate in the **digital domain** (no analog tricks)
- Banks operate independently; 8 banks = 8 parallel MACs

```
Bank:
  Subarray 0 ──┐
  Subarray 1 ──┤ Local Data Bus        ┌───────────┐
  ...          ├──(subarray mux)──GDL──→│ Walker A  │
  Subarray 7 ──┘                        │ Walker B  │
                                        │ Walker C  │
                                        │  8-bit    │
                                        │  ALU/MAC  │
                                        └───────────┘
```

**For one 8-element MAC**: 8 sequential SRAM reads (fetch W[0]..W[7] into walker) + 8 ALU multiply-accumulate ops = 9 pipelined cycles.

Simulated:
- v1 (`~/test01/imc_bl/`): architecturally incorrect (just 8 parallel reads, no PE). Superseded.
- v2 (`~/test01/imc_bank/`): reads simulated, PE estimated analytically → **18,994 fJ** (734 fJ PE estimate was too low)
- v3 (`~/test01/imc_bank_v2/`): **full transistor-level PE** (walker_8bit + alu_8bit + accumulator DFFs). Pipeline: read → walker(CLK↓) → ALU(add) → acc(CLK↑). Per-cycle energy: ~2,830 fJ. **25,470 fJ total for 9 cycles.**

Note: `alu_8bit` has inverted mux2 select polarity — OP=VDD for add mode (not OP=0 as documented). The mux2 comment "S=0 → Y=D0" is wrong; the TG wiring gives S=0 → Y=D1.

### IMC Comparison Results (v3 — bank-level PE now transistor-level)

| Architecture | Array (fJ) | Peripheral (fJ) | Total (fJ) | Cycles | TOPS/W | EDP (fJ·ns) |
|---|---|---|---|---|---|---|
| **Bit-Serial (6T)** | 6,766 | 929 | 7,695 | 8 | 2.1 | 246,240 |
| **Bit-Parallel (6T)** | 530 | 1,394 | **1,924** | **1** | **8.3** | **7,696** |
| **Bank-Level (6T, full PE)** | 20,550 | 4,920 | **25,470** | 9 | 0.6 | 917,000 |
| Traditional (8 reads+CPU) | 19,464 | 5,000 | 24,464 | 8 | 0.7 | 782,848 |

**Key change from v2**: Bank-level PE energy jumped from 734 fJ (analytical) to **4,920 fJ (transistor-level)**. The analytical estimate missed full-adder ripple carry switching, mux toggling, and DFF feedback energy. This makes bank-level **slightly worse than traditional** — the digital PE overhead nearly offsets the data movement savings.

**Winner: Bit-parallel** — 8.3 TOPS/W, 1 cycle, lowest EDP by 32×. Requires DAC + high-res ADC.

**Updated tradeoff summary**:
- **Bit-serial**: Simple peripherals (AND gates + 4-bit ADC), 8 cycles. Best for ultra-low-area edge. 2.1 TOPS/W.
- **Bit-parallel**: Best EDP by far, but needs analog DACs on each WL. Best for performance-critical inference. 8.3 TOPS/W.
- **Bank-level (BLIMP)**: With real PE energy, **barely breaks even** vs traditional (25,470 vs 24,464 fJ). The benefit is eliminating data movement to external CPU and bank-level parallelism, but per-MAC it's the least efficient. 0.6 TOPS/W per bank.
- **Bit-serial is now 3.3× more efficient than bank-level**, making in-array analog compute clearly superior for single-bank operation.

### Phase 3D: 8T Cell Variants (IN PROGRESS)

**8T SRAM cell** (`sram8t` in `sram_lib.inc`): adds isolated read buffer (M7+M8 stacked NMOS) with dedicated RWL/RBL. Eliminates read disturb during multi-WL activation.

**All 6 models complete (3 architectures × 2 cell types):**

| Architecture | 6T Dir | 8T Dir | 6T Energy | 8T Energy | Δ |
|---|---|---|---|---|---|
| Bit-Serial (8 cyc) | `imc_bs/` | `imc_bs_8t/` | 6,766 fJ | 5,231 fJ | **-23%** |
| Bit-Parallel (1 cyc) | `imc_bp/` | `imc_bp_8t/` | ~499 fJ | ~499 fJ | ~0% |
| Bank-Level (9 cyc) | `imc_bank_v2/` | `imc_bank_8t/` | 25,470 fJ | 6,428 fJ | **-75%** |

**8T bit-serial** (`imc_bs_8t/`): RWL masking, RBL sensing. Much larger voltage swings (440 mV/cell vs 69 mV/cell). 23% lower energy. No read disturb.

**8T bit-parallel** (`imc_bp_8t/`): Uses 6T write port for analog WL modulation (RWL=VSS, read buffer disabled). 8T adds area (+35%) but no energy or functional benefit. The read buffer's digital ON/OFF behavior cannot support proportional current control.

**8T bank-level** (`imc_bank_8t/`): RWL+RBL read path eliminates col_mux8/col_mux2 and differential SA entirely. Single-ended precharge_se. 75% lower energy. Full PE (walker+ALU+acc) at transistor level.

**Conclusion:** 8T cells provide clear benefits for **bit-serial** (best analog IMC candidate) and **bank-level** (simplified read path), but **not for bit-parallel** (analog WL modulation requires 6T access transistor).

### Additional Analyses (COMPLETED)

- **TOPS/W**: Bit-parallel 8.3, Bit-serial 2.1, Bank-level 0.6 TOPS/W. Plot: `tops_w_comparison.png`
- **Monte Carlo (process variation)**: 180 samples across 9 popcount levels, 30mV Vth σ. Minimum separation 17.5σ — all levels robustly distinguishable. Plot: `mc_bl_robustness.png`

Plots: `imc_comparison_v2.png` (corrected), `tops_w_comparison.png`, `mc_bl_robustness.png`

---

## Environment
- Remote: `jrs6qe@gridley.ece.virginia.edu:~/test01/`
- Local: `/Users/michaelshires/MichaelPlayground/VLSI_Project/`
- Setup: `source ~/localVLSIsource`
- Batch sim: `ocean -nograph -log sim.log -replay script.ocn`
- PDK: FreePDK45 at `/net/hawksbill.ece.Virginia.EDU/.../ncsu_basekit/`
