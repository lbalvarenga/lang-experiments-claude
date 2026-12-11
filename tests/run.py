#!/usr/bin/env python3
"""Runs the language tests and checks the compiler's diagnostics."""
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LGEC = ROOT / "build/lgec"
LIB = [ROOT / "lib/std.lge", ROOT / "lib/float.lge"]
OUT = ROOT / "build/test"
failures = 0


def run(*cmd):
    return subprocess.run([str(c) for c in cmd], capture_output=True, text=True, timeout=60)


def check(name, ok, detail=""):
    global failures
    if not ok:
        failures += 1
        print(f"FAIL {name}: {detail}")


def body(text):
    return f"fn main(args []str) int {{\n{text}\nreturn 0\n}}\n"


# Source, and what the error has to mention.
ERRORS = [
    (body("x := 1\nx = true"), "type mismatch"),
    (body("var x u8 = 300"), "cannot hold this constant"),
    (body("x := 1\ny := x + 2 as u8"), "type mismatch"),
    (body("y = 1"), "unknown name 'y'"),
    (body("f(1)"), "unknown function 'f'"),
    (body("exit()"), "too few arguments"),
    (body("exit(1, 2)"), "too many arguments"),
    (body("break"), "not inside a loop"),
    (body("x := nil"), "nil needs a type"),
    (body("1 + 2"), "does nothing"),
    (body("if 1 { }"), "expected bool"),
    (body("switch 3 { case 1: case 1: }"), "duplicate case"),
    (body("x := 1\nx.y = 2"), "no such field"),
    (body("x := \"abc"), "unterminated string"),
    (body("var a [3]int\nb := a"), "aggregate"),
    ("fn f() int { }\n" + body(""), "without a return value"),
    ("struct A { b B }\nstruct B { a A }\n" + body(""), "contains itself"),
    ("const A = B\nconst B = A\n" + body(""), "depends on itself"),
    ("fn f() { }\nfn f() { }\n" + body(""), "already declared"),
    ("fn f(a [3]int) { }\n" + body(""), "by pointer"),
    (body("x := (1"), "expected ')'"),
]

# Programs that have to trap under -check.
TRAPS = [
    body("var a [4]int\na[args.len + 3] = 1\nprint_int(a[0])"),
    body("var a [4]int\ni := -args.len\na[i] = 1\nprint_int(a[0])"),
    body("s := \"abc\"\nprint(s[:args.len + 3])"),
    body("s := \"abc\"\nprint(s[args.len + 1:1])"),
]

OUT.mkdir(parents=True, exist_ok=True)
src, exe = OUT / "t.lge", OUT / "t"

for test in sorted((ROOT / "tests").glob("*.lge")):
    want = test.with_suffix(".out").read_text()
    for flags in (["-verify"], ["-verify", "-check"], ["-verify", "-no-fuse"], ["-verify", "-few-regs"]):
        built = run(LGEC, *flags, "-o", exe, *LIB, test)
        check(test.name, built.returncode == 0, built.stderr)
        if built.returncode == 0:
            got = run(exe)
            check(f"{test.name} {flags}", got.returncode == 0 and got.stdout == want, "wrong output")

# Verifying, statistics and the line table must not change what comes out.
lines = OUT / "t.lines"
for program in [*sorted((ROOT / "bench/programs").glob("*.lge")), *sorted((ROOT / "tests").glob("*.lge"))]:
    outputs = []
    for flags in ([], ["-verify"], ["-lines", lines], ["-stats"]):
        built = run(LGEC, *flags, "-o", exe, *LIB, program)
        check(f"{program.name} {flags}", built.returncode == 0, built.stderr)
        outputs.append(exe.read_bytes())
    check(program.name, outputs[0] == outputs[1], "-verify changes the output")
    check(program.name, outputs[0] == outputs[2], "-lines changes the output")
    check(program.name, outputs[0] == outputs[3], "-stats changes the output")
    rows = [r.split(" ") for r in lines.read_text().splitlines()]
    addrs = [int(r[0], 16) for r in rows]
    check(f"{program.name} -lines", addrs == sorted(set(addrs)) and any(r[1] == str(program) for r in rows),
          "addresses out of order, or the program's own lines are missing")

for text, message in ERRORS:
    src.write_text(text)
    got = run(LGEC, "-o", exe, *LIB, src)
    check(repr(text), got.returncode == 1 and message in got.stderr, f"exit {got.returncode}, {got.stderr!r}")

for text in TRAPS:
    src.write_text(text)
    built = run(LGEC, "-check", "-o", exe, *LIB, src)
    check(repr(text), built.returncode == 0 and run(exe).returncode == -5, f"didn't trap {built.stderr}")

print("all tests passed" if not failures else f"{failures} failed")
sys.exit(bool(failures))
