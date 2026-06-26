#!/usr/bin/env python3
"""Add all remaining peripheral subcircuits to sram_lib.inc."""

PERIPHERALS = r"""

// ============================================================
// SRAM MACRO PERIPHERAL COMPONENTS (Batch 2)
// ============================================================

// 28. Tri-State Output Buffer
// OEN=0: drives DOUT from DIN. OEN=1: high-Z.
subckt tristate_buf VDD VSS OEN DIN DOUT
 Xinv_oen (VDD VSS OEN OEN_B) inv
 Xnand_drv (VDD VSS DIN OEN_B DRV_N) nand2
 Xnor_drv (VDD VSS DIN OEN DRV_P) nor2
 M_pu (DOUT DRV_P VDD VDD) PMOS_VTL w=1440n l=50n m=1
 M_pd (DOUT DRV_N VSS VSS) NMOS_VTL w=720n l=50n m=1
ends tristate_buf

// 29. Input Buffer (double inverter, sized for signal restoration)
subckt input_buf VDD VSS DIN DOUT
 M1 (INT DIN VSS VSS) NMOS_VTL w=90n l=50n m=1
 M2 (INT DIN VDD VDD) PMOS_VTL w=180n l=50n m=1
 M3 (DOUT INT VSS VSS) NMOS_VTL w=180n l=50n m=1
 M4 (DOUT INT VDD VDD) PMOS_VTL w=360n l=50n m=1
ends input_buf

// 30. Clock Buffer (balanced rise/fall, for H-tree distribution)
subckt clk_buf VDD VSS CLK_IN CLK_OUT
 M1 (INT CLK_IN VSS VSS) NMOS_VTL w=180n l=50n m=1
 M2 (INT CLK_IN VDD VDD) PMOS_VTL w=360n l=50n m=1
 M3 (CLK_OUT INT VSS VSS) NMOS_VTL w=360n l=50n m=1
 M4 (CLK_OUT INT VDD VDD) PMOS_VTL w=720n l=50n m=1
ends clk_buf

// 31. Replica Bitline Column (improved self-timing)
// Uses 4 dummy cells + matched BL cap to track real array timing.
subckt replica_col VDD VSS WL_EN PRE_B SA_TRIG
 M_pre (RBL PRE_B VDD VDD) PMOS_VTL w=360n l=50n m=1
 Xdum0 (VDD VSS WL_EN RBL) dummy_cell
 Xdum1 (VDD VSS WL_EN RBL) dummy_cell
 Xdum2 (VDD VSS WL_EN RBL) dummy_cell
 Xdum3 (VDD VSS WL_EN RBL) dummy_cell
 C_rbl (RBL 0) capacitor c=1.152e-14
 M_det_p (sa_int RBL VDD VDD) PMOS_VTL w=720n l=50n m=1
 M_det_n (sa_int RBL VSS VSS) NMOS_VTL w=90n l=50n m=1
 Xbuf1 (VDD VSS sa_int sa_int2) inv
 Xbuf2 (VDD VSS sa_int2 SA_TRIG) inv
ends replica_col

// 32. Power Gate Header Switch (PMOS sleep transistor)
// SLEEP=1: VVDD floats (standby). SLEEP=0: VVDD=VDD (active).
subckt power_gate VDD VSS SLEEP VVDD
 M_hdr (VVDD SLEEP VDD VDD) PMOS_VTL w=3600n l=50n m=1
ends power_gate

// 33. Buffered Predecoder (decoder_3to8 + clock buffers on outputs)
subckt predec_3to8_buf VDD VSS A2 A1 A0 Y0 Y1 Y2 Y3 Y4 Y5 Y6 Y7
 Xdec (VDD VSS VDD A2 A1 A0 D0 D1 D2 D3 D4 D5 D6 D7) decoder_3to8
 Xbuf0 (VDD VSS D0 Y0) clk_buf
 Xbuf1 (VDD VSS D1 Y1) clk_buf
 Xbuf2 (VDD VSS D2 Y2) clk_buf
 Xbuf3 (VDD VSS D3 Y3) clk_buf
 Xbuf4 (VDD VSS D4 Y4) clk_buf
 Xbuf5 (VDD VSS D5 Y5) clk_buf
 Xbuf6 (VDD VSS D6 Y6) clk_buf
 Xbuf7 (VDD VSS D7 Y7) clk_buf
ends predec_3to8_buf

// 34. Redundancy Mux (per-row spare replacement)
// MATCH: routes WL_SPARE instead of WL_NORMAL
subckt redun_mux VDD VSS ADDR SPARE_ADDR WL_NORMAL WL_SPARE WL_OUT
 Xxnr (VDD VSS ADDR SPARE_ADDR XOR_OUT) xor2
 Xinv_xnr (VDD VSS XOR_OUT MATCH) inv
 Xmux (VDD VSS WL_NORMAL WL_SPARE MATCH WL_OUT) mux2
ends redun_mux

// 35. 1-bit Full Adder
subckt full_adder VDD VSS A B CIN SUM COUT
 Xxor1 (VDD VSS A B AB_XOR) xor2
 Xxor2 (VDD VSS AB_XOR CIN SUM) xor2
 Xand1 (VDD VSS A B AB_AND) and2
 Xand2 (VDD VSS AB_XOR CIN CXOR_AND) and2
 Xnor_c (VDD VSS AB_AND CXOR_AND COUT_NOR) nor2
 Xinv_c (VDD VSS COUT_NOR COUT) inv
ends full_adder

// 36. 4-bit Ripple Carry Adder
subckt adder_4bit VDD VSS A3 A2 A1 A0 B3 B2 B1 B0 CIN S3 S2 S1 S0 COUT
 Xfa0 (VDD VSS A0 B0 CIN S0 C0) full_adder
 Xfa1 (VDD VSS A1 B1 C0  S1 C1) full_adder
 Xfa2 (VDD VSS A2 B2 C1  S2 C2) full_adder
 Xfa3 (VDD VSS A3 B3 C2  S3 COUT) full_adder
ends adder_4bit

// 37. 8-bit Accumulator Register (for bit-serial MAC)
// ACC += partial_sum each clock cycle
subckt acc_8bit VDD VSS CLK PS3 PS2 PS1 PS0 ACC7 ACC6 ACC5 ACC4 ACC3 ACC2 ACC1 ACC0
 Xadd (VDD VSS PS3 PS2 PS1 PS0 ACC3 ACC2 ACC1 ACC0 VSS S3 S2 S1 S0 CARRY) adder_4bit
 Xdff0 (VDD VSS CLK S0 ACC0) dff
 Xdff1 (VDD VSS CLK S1 ACC1) dff
 Xdff2 (VDD VSS CLK S2 ACC2) dff
 Xdff3 (VDD VSS CLK S3 ACC3) dff
 Xdff4 (VDD VSS CLK CARRY ACC4) dff
 Xdff5 (VDD VSS CLK VSS ACC5) dff
 Xdff6 (VDD VSS CLK VSS ACC6) dff
 Xdff7 (VDD VSS CLK VSS ACC7) dff
ends acc_8bit

// 38. 8-bit WL DAC (Binary-Weighted Pull-Down)
// V_OUT = VDD modulated by binary-weighted NMOS conductance.
subckt wl_dac VDD VSS EN D7 D6 D5 D4 D3 D2 D1 D0 VOUT
 Xinv_en (VDD VSS EN EN_B) inv
 M_pu (VOUT EN_B VDD VDD) PMOS_VTL w=360n l=50n m=1
 Xand0 (VDD VSS EN D0 G0) and2
 Xand1 (VDD VSS EN D1 G1) and2
 Xand2 (VDD VSS EN D2 G2) and2
 Xand3 (VDD VSS EN D3 G3) and2
 Xand4 (VDD VSS EN D4 G4) and2
 Xand5 (VDD VSS EN D5 G5) and2
 Xand6 (VDD VSS EN D6 G6) and2
 Xand7 (VDD VSS EN D7 G7) and2
 M_d0 (VOUT G0 VSS VSS) NMOS_VTL w=90n   l=50n m=1
 M_d1 (VOUT G1 VSS VSS) NMOS_VTL w=180n  l=50n m=1
 M_d2 (VOUT G2 VSS VSS) NMOS_VTL w=360n  l=50n m=1
 M_d3 (VOUT G3 VSS VSS) NMOS_VTL w=720n  l=50n m=1
 M_d4 (VOUT G4 VSS VSS) NMOS_VTL w=1440n l=50n m=1
 M_d5 (VOUT G5 VSS VSS) NMOS_VTL w=2880n l=50n m=1
 M_d6 (VOUT G6 VSS VSS) NMOS_VTL w=5760n l=50n m=1
 M_d7 (VOUT G7 VSS VSS) NMOS_VTL w=11520n l=50n m=1
ends wl_dac

// 39. 8-bit ALU (for bank-level PE)
// OP=0: R = A + B. OP=1: R = A if B[0]=1, else 0 (conditional pass for MAC).
subckt alu_8bit VDD VSS OP A7 A6 A5 A4 A3 A2 A1 A0 B7 B6 B5 B4 B3 B2 B1 B0 R7 R6 R5 R4 R3 R2 R1 R0 COUT
 Xmux0 (VDD VSS B0 A0 OP MB0) mux2
 Xmux1 (VDD VSS B1 A1 OP MB1) mux2
 Xmux2 (VDD VSS B2 A2 OP MB2) mux2
 Xmux3 (VDD VSS B3 A3 OP MB3) mux2
 Xmux4 (VDD VSS B4 A4 OP MB4) mux2
 Xmux5 (VDD VSS B5 A5 OP MB5) mux2
 Xmux6 (VDD VSS B6 A6 OP MB6) mux2
 Xmux7 (VDD VSS B7 A7 OP MB7) mux2
 Xfa0 (VDD VSS A0 MB0 VSS R0 C0) full_adder
 Xfa1 (VDD VSS A1 MB1 C0  R1 C1) full_adder
 Xfa2 (VDD VSS A2 MB2 C1  R2 C2) full_adder
 Xfa3 (VDD VSS A3 MB3 C2  R3 C3) full_adder
 Xfa4 (VDD VSS A4 MB4 C3  R4 C4) full_adder
 Xfa5 (VDD VSS A5 MB5 C4  R5 C5) full_adder
 Xfa6 (VDD VSS A6 MB6 C5  R6 C6) full_adder
 Xfa7 (VDD VSS A7 MB7 C6  R7 COUT) full_adder
ends alu_8bit

// 40. Walker Register (8-bit, for bank-level PE)
subckt walker_8bit VDD VSS CLK D7 D6 D5 D4 D3 D2 D1 D0 Q7 Q6 Q5 Q4 Q3 Q2 Q1 Q0
 Xdff0 (VDD VSS CLK D0 Q0) dff
 Xdff1 (VDD VSS CLK D1 Q1) dff
 Xdff2 (VDD VSS CLK D2 Q2) dff
 Xdff3 (VDD VSS CLK D3 Q3) dff
 Xdff4 (VDD VSS CLK D4 Q4) dff
 Xdff5 (VDD VSS CLK D5 Q5) dff
 Xdff6 (VDD VSS CLK D6 Q6) dff
 Xdff7 (VDD VSS CLK D7 Q7) dff
ends walker_8bit

// 41. Mode Decoder (instruction interface)
// MODE[1:0]: 00=idle, 01=read, 10=write, 11=MACC
subckt mode_dec VDD VSS MODE1 MODE0 IDLE READ WRITE MACC
 Xinv_m1 (VDD VSS MODE1 MODE1_B) inv
 Xinv_m0 (VDD VSS MODE0 MODE0_B) inv
 Xand_idle  (VDD VSS MODE1_B MODE0_B IDLE) and2
 Xand_read  (VDD VSS MODE1_B MODE0   READ) and2
 Xand_write (VDD VSS MODE1   MODE0_B WRITE) and2
 Xand_macc  (VDD VSS MODE1   MODE0   MACC) and2
ends mode_dec
"""

import os
lib_path = os.path.expanduser("~/test01/sram_lib.inc")
with open(lib_path, 'a') as f:
    f.write(PERIPHERALS)
print(f"Added 14 new subcircuits to {lib_path}")
