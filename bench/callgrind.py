"""Per-instruction costs from Callgrind, and the functions they belong to.

Valgrind doesn't read the symbols lgec writes, so costs are kept by address
and resolved here with nm.
"""
import bisect
import re
import subprocess
import tempfile

COST = re.compile(r"(0x[0-9a-f]+|[+-]\d+|\*)((?: \d+)*)\s*$")


def profile(cmd, sim=True, caches=()):
    """Runs cmd under Callgrind. Returns the event names and {address: [counts]}, self cost only.

    caches are Valgrind's --I1, --D1 and --LL options, for the geometry to simulate."""
    with tempfile.NamedTemporaryFile() as tmp:
        flags = ["--cache-sim=yes", "--branch-sim=yes", *caches] if sim else []
        p = subprocess.run(["valgrind", "--tool=callgrind", "--dump-instr=yes", "--dump-line=no", *flags,
                            f"--callgrind-out-file={tmp.name}", *map(str, cmd)], capture_output=True, text=True)
        if p.returncode:
            raise SystemExit(f"callgrind failed on {cmd[0]}:\n{p.stderr[-500:]}")
        text = open(tmp.name).read()
    events, costs, addr, after_call = [], {}, 0, False
    for line in text.splitlines():
        if line.startswith("events:"):
            events = line.split()[1:]
        elif line.startswith("calls="):
            after_call = True
        elif m := COST.match(line):
            a = m.group(1)
            addr = int(a, 16) if a.startswith("0x") else addr if a == "*" else addr + int(a)
            # The line after calls= is the inclusive cost of the call, not this instruction's.
            if after_call:
                after_call = False
                continue
            row = costs.setdefault(addr, [0] * len(events))
            for i, n in enumerate(m.group(2).split()):
                row[i] += int(n)
    return events, costs


class Symbols:
    def __init__(self, binary):
        out = subprocess.run(["nm", "-n", str(binary)], capture_output=True, text=True, check=True).stdout
        pairs = [(int(a, 16), name) for a, kind, name in (l.split() for l in out.splitlines() if l.count(" ") == 2)
                 if kind in "Tt"]
        self.starts = [a for a, _ in pairs]
        self.names = [n for _, n in pairs]

    def __getitem__(self, addr):
        i = bisect.bisect_right(self.starts, addr) - 1
        return self.names[i] if i >= 0 else "?"


def by_function(binary, costs):
    syms = Symbols(binary)
    out = {}
    for addr, row in costs.items():
        acc = out.setdefault(syms[addr], [0] * len(row))
        for i, n in enumerate(row):
            acc[i] += n
    return out
