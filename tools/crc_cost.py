"""Measure the pre-ABC one-bit XOR networks in the serial and parallel CRC implementations."""

from functools import cache
import json
import os
from pathlib import Path
import shutil
import subprocess
import sysconfig
import tempfile

ROOT = Path(__file__).resolve().parents[1]
SERIAL_REVISION = "60ecc1ff772af5741aa362338eea0d633e4dcd6c"
PASSES = ("read_verilog datapath.v; hierarchy -check -top ph_crc; proc; "
          "flatten; opt; techmap; opt; write_json gates.json")


def measure(yosys, source):
    with tempfile.TemporaryDirectory(prefix="photon-crc-") as directory:
        work = Path(directory)
        (work / "datapath.v").write_bytes(source)
        subprocess.run([yosys, "-Q", "-T", "-q", "-p", PASSES], cwd=work, check=True)
        mod = json.loads((work / "gates.json").read_text())["modules"]["ph_crc"]

    ports = mod["ports"]
    inputs = set(ports["crc"]["bits"] + ports["data"]["bits"])
    drivers = {}
    for cell in mod["cells"].values():
        if cell["type"] != "$_XOR_":
            raise ValueError(f"unexpected technology-mapped gate {cell['type']}")
        pins = cell["connections"]
        output, = pins["Y"]
        drivers[output] = (pins["A"][0], pins["B"][0])

    @cache
    def depth(net):
        if net in inputs or net in ("0", "1"):
            return 0
        return 1 + max(depth(pin) for pin in drivers[net])

    return len(drivers), max(depth(net) for net in ports["updated_crc"]["bits"])


def main():
    executable = "yowasp-yosys.exe" if os.name == "nt" else "yowasp-yosys"
    local = Path(sysconfig.get_path("scripts")) / executable
    yosys = str(local) if local.is_file() else shutil.which(executable)
    if not yosys:
        raise SystemExit("Install requirements.txt with this Python first.")
    original = subprocess.check_output(
        ["git", "show", f"{SERIAL_REVISION}:rtl/datapath.v"], cwd=ROOT)
    parallel = (ROOT / "rtl/datapath.v").read_bytes()
    for name, source, expected in (("serial", original, (96, 16)), ("parallel", parallel, (181, 6))):
        gates, depth = measure(yosys, source)
        print(f"{name:8s}  {gates:3} XOR gates  {depth:2} XOR stages")
        if (gates, depth) != expected:
            raise SystemExit(f"{name} netlist differs from recorded (gates, depth) {expected}")


if __name__ == "__main__":
    main()
