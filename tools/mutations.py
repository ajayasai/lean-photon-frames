"""Change real RTL in isolation, prove a counterexample, then reject the original theorem."""

from dataclasses import dataclass
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

from verify import ROOT, synthesize


@dataclass(frozen=True)
class Fault:
    name: str
    rtl: str
    before: str
    after: str
    spec: str
    proof: str
    theorem: str
    witness: str


FAULTS = (
    Fault(
        "Full FIFO misses a simultaneous trailer retirement", "protocol.v",
        "!cut || count != 2'd2 || pop", "!cut || count != 2'd2",
        "Protocol", "ProtocolRefinement", "ring_refines", """
def good := ringStep 0 1 1 1 2 0 2 129
def bad := Net.ph_ring 0 1 1 1 2 0 2 129
example : good.1 = 1 ∧ Ring.didSeal good = 1 ∧ Ring.didPop good = 1 := by decide
example : bad.1 = 0 ∧ Ring.didSeal bad = 0 ∧ Ring.didPop bad = 1 := by decide
example : good.1 ≠ bad.1 := by decide
"""),
    Fault(
        "Second slot consults history from before the first slot", "ph_tile.v",
        "p1[j / 4] & m1[j % 4]", "p0[j / 4] & m1[j % 4]",
        "Tile", "TileRefinement", "tile_refines", """
def good := tileStep 0 0 0 0 1 1 0 1 1 1 2 0 1 65535 1
def bad := Net.ph_tile 0 0 0 0 1 1 0 1 1 1 2 0 1 65535 1
example : tileAt good.1 1 = 1 ∧ tileAt bad.1 1 = 0 := by decide
example : good ≠ bad := by decide
"""),
    Fault(
        "CRC matrix swaps the two least significant input bits", "datapath.v",
        "data[15:0]};", "data[15:2], data[0], data[1]};",
        "Data", "CRCMatrix", "basis_refines", """
def good := crcStep 0 1
def bad := Net.ph_crc 0 1
example : good = 0x1021 ∧ bad = 0x2042 := by decide
example : good ≠ bad := by decide
"""),
    Fault(
        "Writer omits the second tick from sealed metadata", "photon_frames.v",
        "closing_meta = {epoch_q,ticks_after}", "closing_meta = {epoch_q,ticks_q}",
        "Spec", "Wiring", "wiring_refines", """
def closing : Inputs := ⟨0,1,1,0,1,0,1,65535,255,0⟩
def good := (step initial closing).1.meta0_q
def bad := (Net.photon_frames initial closing).1.meta0_q
example : good = 1 ∧ bad = 0 := by decide
example : good ≠ bad := by decide
"""),
)


def run(cmd, cwd, env=None, check=True):
    result = subprocess.run(cmd, cwd=cwd, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            encoding="utf-8", errors="replace")
    if check and result.returncode:
        raise RuntimeError(f"{cmd} failed\n{result.stdout}")
    return result


def expect_rejection(result, proof, theorem):
    if result.returncode == 0:
        raise RuntimeError(f"corrupted hardware passed {theorem}")
    lines = proof.read_text(encoding="utf-8").splitlines()
    start = next(n for n, line in enumerate(lines, 1) if line.startswith(f"theorem {theorem} "))
    end = next((n for n, line in enumerate(lines[start:], start + 1)
                if re.match(r"^(?:private )?(?:theorem|def|end)\b", line)), len(lines) + 1)
    errors = re.findall(r"([\w]+\.lean):(\d+):\d+: error(?:\([^)]*\))?: ([^\n]*)", result.stdout)
    semantic = ("counterexample", "unsolved goals", "not definitionally equal",
                "tactic `rfl` failed", "tactic `decide` proved that the proposition")
    if not errors or any(name != proof.name or not start <= int(line) < end
                         or not any(reason in message.lower() for reason in semantic)
                         for name, line, message in errors):
        raise RuntimeError(f"unexpected failure for {theorem}\n{result.stdout[:15000]}")


def exercise(fault, project, lean, external):
    shutil.copytree(ROOT / "rtl", project / "rtl")
    shutil.copytree(ROOT / "Photon", project / "Photon", ignore=shutil.ignore_patterns("Extracted.lean"))
    source = project / "rtl" / fault.rtl
    text = source.read_text(encoding="utf-8")
    if text.count(fault.before) != 1:
        raise ValueError(f"mutation site did not match exactly once in {source}")
    source.write_text(text.replace(fault.before, fault.after), encoding="utf-8")
    netlist = synthesize(project)
    run([sys.executable, ROOT / "tools/import_rtl.py", netlist], project)

    # Only immutable external dependency oleans may be reused. Compile all local dependencies
    # against this mutant. Never put the original project's compiled declarations on LEAN_PATH.
    env = dict(os.environ, LEAN_PATH=os.pathsep.join([str(project), *external]))
    built = set()

    def dependencies(path):
        return re.findall(r"^import Photon\.([A-Za-z0-9_]+)$", path.read_text(encoding="utf-8"), re.M)

    def build(name):
        if name in built:
            return
        path = project / "Photon" / f"{name}.lean"
        for dep in dependencies(path):
            build(dep)
        run([lean, "-o", path.with_suffix(".olean"), path], project, env)
        built.add(name)

    proof = project / "Photon" / (fault.proof + ".lean")
    for dep in ["Extracted", fault.spec, *dependencies(proof)]:
        build(dep)
    witness = project / "Witness.lean"
    witness.write_text(f"import Photon.Extracted\nimport Photon.{fault.spec}\nopen Photon\n"
                       "set_option maxRecDepth 32768\n" + fault.witness, encoding="utf-8")
    run([lean, witness], project, env)
    result = run([lean, proof], project, env, check=False)
    expect_rejection(result, proof, fault.theorem)
    print(f"{fault.name}: counterexample checked, {fault.theorem} rejected.", flush=True)


def main():
    # Use the same pinned compiler and external packages as the known-good build.
    info = 'import json,os,shutil; print(json.dumps([shutil.which("lean"),os.environ["LEAN_PATH"]]))'
    lean, search = json.loads(run(["lake", "env", sys.executable, "-c", info], ROOT).stdout.splitlines()[-1])
    original = (ROOT / ".lake/build/lib/lean").resolve()
    external = [str(Path(p).resolve()) for p in search.split(os.pathsep)
                if p and Path(p).resolve() != original]
    if not any(Path(p, "BVS").is_dir() for p in external):
        raise RuntimeError("Build the pinned BVS dependency with tools/verify.py first")
    for fault in FAULTS:
        with tempfile.TemporaryDirectory(prefix="lean-photon-mutant-") as directory:
            exercise(fault, Path(directory), lean, external)


if __name__ == "__main__":
    main()
