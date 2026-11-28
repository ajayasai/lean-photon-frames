# Execution plan and prior art

| Stage | Exit criterion |
| --- | --- |
| Select and freeze | Document the science equation, both interfaces, simultaneous retirement and sealing, readout format and every recovery condition. |
| Implement in parallel | Build independent Lean models and Verilog for the acquisition datapath, physical ring protocol, readout, and the hierarchy of 128 bins. |
| Connect source to proof | Elaborate the Verilog with pinned Yosys. Recover the actual registered state, module connections and combinational cells as typed Lean functions. |
| Prove components and integration | Relate weighted bin updates to the mathematical counts, establish bank and FIFO invariants, verify serialized CRC, and compose the actual wiring to an all-input, arbitrary-length trace theorem. |
| Iterate | Measure a hardware datapath improvement, regenerate the model and rerun the same proofs. Challenge changed hardware with concrete counterexamples. |
| Replay and publish | Check the dependency closure for unapproved axioms. Run source-Verilog simulation with an independent frame scoreboard and clean GitHub Actions against the private repository. |

## Public comparison

The Moore FPGA correlator provides VHDL for linear and multiple-tau correlation. Swabian Instruments publishes a Time Tagger FPGA link reference with histogram processing. A published 32-channel photon-counting module also performs simultaneous auto- and cross-correlation. Photon correlation itself is established technology. A public literature and repository search on 2026-11-28 found no open-source chip implementing this complete interface: two independently present ordered ticks per accepted beat, per-window masks, all 128 exact sticky-saturating bins, and a three-bank FIFO permitting same-edge trailer retirement, frame sealing and bank reuse with CRC-framed output. Unindexed and private implementations cannot be ruled out. [Open VHDL correlator](https://github.com/chmoore889/FPGA-Correlator) · [Time Tagger reference](https://github.com/swabianinstruments/TimeTagger-FPGALink-Reference) · [32-channel research instrument](https://pmc.ncbi.nlm.nih.gov/articles/PMC4185060/)

Calibration Vault had 650 register bits and one accepted command per edge. This design has 6,726 register bits. Acquisition and readout transfer independently. The correctness argument must connect ordered samples to every lagged bin, ownership to an ordered queue of complete images, and 130 backpressure-sensitive transfers to one frame checksum.
