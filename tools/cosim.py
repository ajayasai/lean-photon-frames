"""Check original Verilog pins against a sample-list instrument and immutable frame FIFO."""

import argparse
import binascii
from collections import Counter, deque
from dataclasses import dataclass
from pathlib import Path
import random
import shutil
import subprocess
import tempfile


ROOT = Path(__file__).resolve().parents[1]
SEED = 0x761DF00D
INPUTS = (("rst",1), ("in_valid",1), ("cut",1), ("v0",1), ("v1",1),
          ("m0",4), ("m1",4), ("next_pairs",16), ("next_lags",8), ("out_ready",1))


@dataclass(frozen=True)
class Beat:
    rst: int = 0
    in_valid: int = 0
    cut: int = 0
    v0: int = 0
    v1: int = 0
    m0: int = 0
    m1: int = 0
    next_pairs: int = 0xffff
    next_lags: int = 0xff
    out_ready: int = 1


def pack_input(i):
    value = 0
    for name, width in INPUTS:
        field = getattr(i, name)
        if not 0 <= field < (1 << width):
            raise ValueError(f"{name} is out of range")
        value = (value << width) | field
    return value


class Instrument:
    def __init__(self):
        self.coverage = Counter()
        self.nonzero_bins = set()
        self.reset()

    def reset(self):
        self.frames = deque()
        self.position = 0
        self.epoch = 0
        self.pairs = 0xffff
        self.lags = 0xff
        self.open_window()

    def open_window(self):
        self.samples = []
        self.counts = [0] * 128
        self.ticks = 0

    def sample(self, mask):
        # At most eight predecessor samples are examined. A missing tick has no predecessor.
        for lag, prior in enumerate(reversed(self.samples[-8:])):
            if not (self.lags >> lag) & 1:
                continue
            for source in range(4):
                if not (prior >> source) & 1:
                    continue
                for dest in range(4):
                    pair = 4 * source + dest
                    if (mask >> dest) & (self.pairs >> pair) & 1:
                        self.counts[16 * lag + pair] += 1
        self.samples.append(mask)
        self.ticks += 1

    def freeze(self):
        words = [(1 << 30) | (self.epoch << 16) | min(self.ticks, 65535)]
        for index, count in enumerate(self.counts):
            clipped = min(65535, count)
            words.append((2 << 30) | (index << 17) | (int(count > 65535) << 16) | clipped)
        body = b"".join(w.to_bytes(4, "big") for w in words)
        words.append((3 << 30) | binascii.crc_hqx(body, 0xffff))
        return tuple(words)

    def edge(self, i):
        if i.rst:
            if self.frames:
                self.coverage["reset_pending"] += 1
            self.reset()
            return 0

        out_valid = bool(self.frames)
        out_word = self.frames[0][self.position] if out_valid else 0
        send = out_valid and bool(i.out_ready)
        retire = send and self.position == 129
        room = not i.cut or len(self.frames) < 2 or retire
        take = room and i.in_valid
        closing = take and i.cut
        full = len(self.frames) == 2

        if out_valid and not send:
            self.coverage[("stall", out_word >> 30)] += 1
        if i.in_valid and not room:
            self.coverage["backpressure"] += 1
        if full and take and not closing:
            self.coverage["capture_at_capacity"] += 1
        if full and retire and closing:
            self.coverage["three_way_rotation"] += 1
        if send and out_word >> 30 == 2:
            index = (out_word >> 17) & 127
            if out_word & 0xffff:
                self.nonzero_bins.add(index)
            if index in (0, 16) and (out_word & 0xffff) == 65535:
                self.coverage[("limit", (out_word >> 16) & 1)] += 1

        if retire:
            self.frames.popleft()
            self.position = 0
            self.coverage["frames"] += 1
        elif send:
            self.position += 1
        if take:
            self.coverage[("lanes", i.v0, i.v1)] += 1
            if i.v0:
                self.sample(i.m0)
            if i.v1:
                self.sample(i.m1)
        if closing:
            self.frames.append(self.freeze())
            self.epoch = (self.epoch + 1) % 4096
            self.pairs, self.lags = i.next_pairs, i.next_lags
            self.open_window()
        return (int(room) << 33) | (int(out_valid) << 32) | out_word


def generate(path):
    model = Instrument()
    rng = random.Random(SEED)
    length = 0
    with path.open("w", encoding="ascii", newline="\n") as output:
        def drive(**kwargs):
            nonlocal length
            i = Beat(**kwargs)
            pins = model.edge(i)
            output.write(f"{pack_input(i):010x} {pins:09x}\n")
            length += 1

        def drain():
            while model.frames:
                drive()

        # A single channel fires on 65,537 consecutive ticks from reset. Lag one
        # overflows at 65,536 pairs; lag two reaches exactly 65,535 on the same edge.
        drive(rst=1)
        for _ in range(32768):
            drive(in_valid=1, v0=1, v1=1, m0=1, m1=1)
        drive(in_valid=1, cut=1, v1=1, m1=1)
        drain()

        # Every lag and ordered pair receives at least one contribution. Distinct
        # mask sequences before the cut also distinguish source from destination.
        drive(rst=1)
        for _ in range(5):
            drive(in_valid=1, v0=1, v1=1, m0=15, m1=15, out_ready=0)
        for mask in (1, 2, 8, 5, 12, 7, 4, 10):
            drive(in_valid=1, v1=1, m1=mask, out_ready=0)
        drive(in_valid=1, cut=1, next_pairs=0x8421, next_lags=0x55, out_ready=0)
        drive(in_valid=1, cut=1, v0=1, m0=3, next_pairs=0, next_lags=0, out_ready=0)
        drive(in_valid=1, cut=1, out_ready=0)
        drive(in_valid=1, v0=1, m0=15, out_ready=0)
        drive()
        drive(out_ready=0)
        while model.position != 129:
            drive()
        drive(in_valid=1, cut=1, out_ready=0)
        drive(in_valid=1, cut=1)
        drain()

        drive(in_valid=1, cut=1)
        drive(in_valid=1, cut=1, out_ready=0)
        drive(rst=1)
        for _ in range(5000):
            drive(in_valid=rng.randrange(10) < 9, cut=rng.randrange(29) == 0,
                  v0=rng.getrandbits(1), v1=rng.getrandbits(1),
                  m0=rng.getrandbits(4), m1=rng.getrandbits(4),
                  next_pairs=rng.getrandbits(16), next_lags=rng.getrandbits(8),
                  out_ready=rng.randrange(5) != 0)
        drive(in_valid=1, cut=1)
        drain()

    required = ["reset_pending","backpressure","capture_at_capacity","three_way_rotation",
                ("limit",0), ("limit",1), *(("stall", kind) for kind in (1,2,3)),
                *(("lanes", x, y) for x in range(2) for y in range(2))]
    if any(not model.coverage[key] for key in required) or len(model.nonzero_bins) != 128:
        raise AssertionError(f"missing coverage: {model.coverage}, bins={len(model.nonzero_bins)}")
    return length, model.coverage


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--vectors", type=Path, help="write stimulus and expected pins without running Icarus")
    args = parser.parse_args()
    if args.vectors:
        count, cov = generate(args.vectors)
    else:
        compiler, runtime = shutil.which("iverilog"), shutil.which("vvp")
        if not compiler or not runtime:
            raise SystemExit("Install Icarus Verilog with iverilog and vvp on PATH.")
        with tempfile.TemporaryDirectory(prefix="photon-frames-") as directory:
            work = Path(directory)
            count, cov = generate(work / "vectors.txt")
            subprocess.run([compiler, "-g2012", "-s", "tb", "-o", "sim.vvp",
                            *sorted((ROOT / "rtl").glob("*.v")), ROOT / "tests/tb.sv"], cwd=work, check=True)
            subprocess.run([runtime, "sim.vvp"], cwd=work, check=True)
    print(f"{count} edges; {cov['frames']} complete frames; "
          f"{cov['three_way_rotation']} full-bank rotations; "
          f"{cov['backpressure']} blocked closing beats; seed 0x{SEED:08x}")


if __name__ == "__main__":
    main()
