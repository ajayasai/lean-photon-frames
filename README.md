# Photon Frames

Photon Frames is a synchronous digital acquisition core for a four-detector fluorescence instrument. It measures which detector fires one to eight sample ticks after another detector. All 16 ordered detector pairs are measured at each lag. Up to two ticks arrive per clock, including a pair of events whose correlation must be counted within the same beat.

The interface permits the host to pause a read for any length of time. Acquisition continues in a separate image. When both output slots are full, the same edge can transmit the oldest frame’s checksum, seal the current window, and recycle the retired bank for the next acquisition. There are 6,726 register bits across the three histogram images and control state.

Read the [final design specification](docs/specification.md) for timing, bit assignments, simultaneous events, the count equation and a worked example. The [plan and prior-art review](docs/plan.md) compares this requirement with public photon correlators and with Calibration Vault.

## What Lean proves

| Requirement | Checked result | Proof |
| --- | --- | --- |
| All binary states and inputs | Every rising edge agrees on all 6,726 next register bits and all 34 output bits. Induction preserves the final state and the complete pin sequence for any finite history. Designated recovery encodings and reset restore the specified initial state. | [Top-level refinement](Photon/Refinement.lean), [physical wiring](Photon/Wiring.lean) |
| Ordered sample ticks | From reset, the history and tick count agree with a list of accepted samples for every traffic history. Each of the 128 bins counts the directed pairs at its positive lag, including both slots of a closing beat. Counts saturate at 65,535 and overflow means the mathematical total exceeds that limit. | [Counting equation](Photon/Correlation.lean), [acquisition invariant](Photon/Acquisition.lean) |
| Window ownership and metadata | A closing edge captures the old epoch and the updated tick count, includes the final samples, and installs the next masks. Over any legal reset-free interval, the list of retired frame values followed by the remaining frame values equals the initially queued values followed by every newly sealed value. The equality covers the full images and their metadata. | [Frame conservation](Photon/FrameFIFO.lean), [queued snapshot stability](Photon/Snapshots.lean) |
| Stream ordering, stalls and service | A reachable pending header completes on the 130th receiver-ready edge, if reset stays low. Its 130 accepted pin words are exactly the reference header, 128 indexed counters and the folded CRC trailer. All intervening stall lengths and acquisition inputs are arbitrary. A stalled word remains stable. | [Receiver defined on RTL pins](Photon/Verification.lean), [stream invariants and service](Photon/Readout.lean) |

The RTL lives in [rtl/](rtl/). The independent [cycle specification](Photon/Spec.lean) uses indexed mathematical bins. The [importer](tools/import_rtl.py) reads the actual Yosys JSON connections, slicing, cells and rising-edge register inputs into [Lean bit-vector functions](Photon/Extracted.lean). The proof checks every instantiated bin and tile connection, the seven-stage physical output mux, and all state updates. The [axiom audit](tools/audit.lean) checks the transitive dependencies of every public project theorem against Lean’s standard foundations. Finite-domain decisions and SAT certificates are checked in the kernel.

The correspondence with the source Verilog relies on Yosys and on the semantics of the restricted JSON importer. The contract is two-state, synchronous RTL. Physical timing, asynchronous or unknown-value behavior, detector electronics, layout and fabricated silicon are outside that contract.

## Verified RTL iteration

The first implementation fed each of 32 word bits through the serial CRC recurrence. The revised hardware computes an equivalent GF(2) matrix with balanced XOR trees. The matrix proof establishes additivity and checks all 48 basis inputs, covering every 16-bit starting remainder and every 32-bit data word. Under identical Yosys generic gate mapping, maximum XOR depth falls from 16 to 6 and gate count rises from 96 to 181. These measures describe the CRC network before technology mapping to a particular chip library. [Matrix proof](Photon/CRCMatrix.lean) · [Reproducible comparison](tools/crc_cost.py)

## Reproduce

Use Elan with the [pinned Lean toolchain](lean-toolchain), Python 3.11 or newer, Git, and Icarus Verilog with both `iverilog` and `vvp` on PATH. From the repository root on Linux or macOS:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python tools/verify.py --mutation
.venv/bin/python tools/cosim.py
.venv/bin/python tools/crc_cost.py
```

On Windows, the virtual environment interpreter is `.venv\Scripts\python.exe`. The proof command re-elaborates the Verilog with the pinned Yosys package, checks that the committed Lean model matches extraction, builds the theorem suite and audits axioms. After an intentional RTL change, run `tools/verify.py --regenerate` using the same interpreter.

The mutation tests change actual Verilog in four isolated builds. Lean proves an explicit distinguishing input and then rejects the original refinement theorem in each build. The faults drop a cut during simultaneous retirement, use the wrong predecessor for the second sample slot, swap two input bits of the CRC matrix, and omit a closing tick from frame metadata.

The separate Icarus test drives only public inputs. An independent Python instrument stores unbounded counts and immutable frames and calculates the CRC with `binascii.crc_hqx`. It checks all 34 output bits on 38,505 clock edges across 36 complete frames. A 65,537-tick acquisition from reset produces an overflowing lag-one count and an exactly full lag-two count in the same frame. Other traces cover all 128 bins, mask changes, missing slots, simultaneous retirement and sealing, stalls at every word class and reset during readout. [Simulation and coverage checks](tools/cosim.py) · [Testbench](tests/tb.sv)
