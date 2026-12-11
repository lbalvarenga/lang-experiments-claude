#!/usr/bin/env python3
"""Disassembles the hottest code of a program with per-instruction execution counts.

usage: hot.py [--min PERCENT] binary [args...]
"""
import re
import subprocess
import sys

import callgrind

args = sys.argv[1:]
least = 0.3
if args[0] == "--min":
    least = float(args[1])
    args = args[2:]
_, costs = callgrind.profile(args, sim=False)
counts = {addr: row[0] for addr, row in costs.items()}
total = sum(counts.values())
listing = subprocess.run(["objdump", "-d", "--no-show-raw-insn", args[0]], capture_output=True, text=True).stdout.splitlines()
pattern = re.compile(r"\s+([0-9a-f]+):\s+(.*)")
frame = sum(counts.get(int(m.group(1), 16), 0) for m in map(pattern.match, listing) if m and "[sp" in m.group(2))
print(f"{total} instructions, {frame} of them access the frame")
gap = False
name = ""
for line in listing:
    m = pattern.match(line)
    if not m:
        if line.endswith(">:"):
            name = line.split()[1]
        continue
    n = counts.get(int(m.group(1), 16), 0)
    if n * 100 >= total * least:
        if name:
            print(name)
            name = ""
        print(f"{n * 100 / total:6.2f}%  {m.group(1)}  {m.group(2)}")
        gap = True
    elif gap:
        print("   ...")
        gap = False
