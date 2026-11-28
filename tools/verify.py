"""Re-elaborate the Verilog, check model freshness, and build the Lean proofs."""

import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys
import sysconfig

ROOT = Path(__file__).resolve().parents[1]


def synthesize(root: Path) -> Path:
    # Resolve the package alongside this Python, even if the venv was not activated.
    executable = "yowasp-yosys.exe" if os.name == "nt" else "yowasp-yosys"
    local = Path(sysconfig.get_path("scripts")) / executable
    yosys = str(local) if local.is_file() else shutil.which(executable)
    if not yosys:
        raise SystemExit("Install the dependencies with python -m pip install -r requirements.txt")
    output = root / "build" / "netlist.json"
    output.parent.mkdir(exist_ok=True)
    passes = (
        "read_verilog rtl/datapath.v rtl/protocol.v rtl/ph_tile.v rtl/photon_frames.v; "
        "hierarchy -check -top photon_frames; "
        "proc; opt_clean; check -assert; write_json build/netlist.json"
    )
    subprocess.run([yosys, "-Q", "-T", "-q", "-p", passes], cwd=root, check=True)
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--regenerate", action="store_true", help="update the tracked Lean RTL model")
    parser.add_argument("--mutation", action="store_true", help="also verify rejection of faulty RTL variants")
    args = parser.parse_args()
    netlist = synthesize(ROOT)
    extract = [sys.executable, "tools/import_rtl.py", str(netlist)]
    if not args.regenerate:
        extract.append("--check")
    subprocess.run(extract, cwd=ROOT, check=True)
    # Each kernel certificate can use a few GiB. Build the main proof modules one at a time.
    for target in ("Photon.DataRefinement", "Photon.ProtocolRefinement", "Photon.TileRefinement",
                   "Photon.Wiring", "Photon"):
        subprocess.run(["lake", "build", target], cwd=ROOT, check=True)
    subprocess.run(["lake", "env", "lean", "tools/audit.lean"], cwd=ROOT, check=True)
    if args.mutation:
        subprocess.run([sys.executable, "tools/mutations.py"], cwd=ROOT, check=True)


if __name__ == "__main__":
    main()
