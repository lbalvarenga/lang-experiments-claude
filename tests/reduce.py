#!/usr/bin/env python3
"""Shrinks an LGE program that lgec miscompiles or crashes on.

Wrong code is judged against lgec -check, whose extra branches keep most loop
optimizations from applying. usage: reduce.py file.lge > small.lge"""
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LGEC = os.environ.get("LGEC", "build/lgec")
CRASH = False
TMP = Path(tempfile.mkdtemp(dir=ROOT / "build"))


def run(cmd):
    try:
        p = subprocess.run([str(c) for c in cmd], capture_output=True, timeout=5)
        return p.returncode, p.stdout
    except subprocess.TimeoutExpired:
        return None


def compile_and_run(tool, src):
    """The program's exit code and output, or None if it can't be built."""
    out = TMP / "out"
    built = run([ROOT / tool[0], *tool[1:], "-o", out, ROOT / "lib/std.lge", ROOT / "lib/float.lge", src])
    if built is None or built[0]:
        return "crash" if built and built[0] < 0 else None
    return run([out])


def differs(text):
    src = TMP / "r.lge"
    src.write_text(text)
    got = compile_and_run([LGEC], src)
    if got == "crash" or CRASH:
        return got == "crash" and CRASH
    if got is None:
        return False
    want = compile_and_run([LGEC, "-check"], src)
    return want is not None and want[0] == 0 and want != got


def shrink_lines(lines):
    size = max(1, len(lines) // 2)
    while size:
        i = 0
        while i < len(lines):
            trial = lines[:i] + lines[i + size:]
            if differs("\n".join(trial) + "\n"):
                lines = trial
            else:
                i += size
        size //= 2
    return lines


def groups(s):
    stack, found = [], []
    for i, c in enumerate(s):
        if c == "(":
            stack.append(i)
        elif c == ")" and stack:
            found.append((stack.pop(), i + 1))
    return sorted(found, key=lambda g: g[0] - g[1])


def shrink_exprs(lines):
    for n in range(len(lines)):
        again = True
        while again:
            again = False
            for a, b in groups(lines[n]):
                old = lines[n][a:b]
                inner = [old[x:y] for x, y in groups(old)[1:8]]
                casts = re.findall(r" as (\w+)\)$", old)
                simple = [f"({k} as {t})" for t in casts for k in (0, 1)]
                for new in ["1", *inner, *simple]:
                    if len(new) >= len(old):
                        continue
                    trial = lines[:n] + [lines[n][:a] + new + lines[n][b:]] + lines[n + 1:]
                    if differs("\n".join(trial) + "\n"):
                        lines, again = trial, True
                        break
                if again:
                    break
    return lines


text = Path(sys.argv[1]).read_text()
if not differs(text):
    CRASH = True
    if not differs(text):
        sys.exit("lgec agrees with itself on this program")
lines = text.splitlines()
while True:
    before = "\n".join(lines)
    lines = shrink_exprs(shrink_lines(lines))
    if "\n".join(lines) == before:
        break
print("\n".join(lines))
