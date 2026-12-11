#!/usr/bin/env python3
"""Compares lgec against GCC and Clang on bench/programs.

Wall time isn't used: on a shared machine it includes whatever else is running.
Reported instead are

  time    CPU time charged to the process (wait4). Variants run interleaved in
          random order on one core, and ratios are taken within a round, so
          drift in clock speed or cache pressure hits both sides. The interval
          is a 95% bootstrap interval on the median ratio.
  cycles  user-space cycles from perf, measured the same way, when the machine
          has counters. VMs usually hide them.
  instr   instructions executed, and
  D1, BM  first-level data cache misses and branch mispredictions, simulated by
          Cachegrind. These don't depend on load, but the model isn't this CPU.
  text    bytes of code. For LGE this includes its runtime, for C it doesn't.

usage: run.py [--rounds N] [--no-sim] [--json FILE] [--markdown FILE] [program...]
"""
import argparse
import json
import math
import os
import random
import re
import shutil
import statistics
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PROGRAMS = ROOT / "bench" / "programs"
BUILD = ROOT / "build" / "bench"
# GCC -O2 is the goal. The best settings are the fastest measured on these
# programs: -funroll-loops helps GCC, and Clang already unrolls at -O3.
VARIANTS = {
    "lge": None,
    "gcc-O2": ["gcc", "-O2"],
    "gcc-best": ["gcc", "-O3", "-mcpu=native", "-funroll-loops"],
    "clang-best": ["clang", "-O3", "-mcpu=native"],
}
LABELS = {"gcc-O2": "GCC -O2", "gcc-best": "GCC best", "clang-best": "Clang best"}
if not shutil.which("clang"):
    del VARIANTS["clang-best"]
# Smaller inputs for Cachegrind, which runs some 50 times slower.
SIM_ARGS = {
    "binarytrees": "14", "crc32": "100", "fannkuch": "8", "fasta": "500000", "gemm": "2", "intmm": "2",
    "knucleotide": "500000", "mandelbrot": "200", "nbody": "100000", "queens": "9", "quicksort": "200000",
    "richards": "20", "sha256": "20", "sieve": "3", "spectralnorm": "300", "towers": "18",
}
# This machine's cache geometry, as far as lscpu knows it.
CACHES = ["--I1=131072,8,64", "--D1=65536,8,64", "--LL=4194304,16,64"]


def sh(cmd):
    p = subprocess.run([str(c) for c in cmd], capture_output=True, text=True)
    if p.returncode:
        sys.exit(f"{' '.join(map(str, cmd))}\n{p.stdout}{p.stderr}")
    return p.stdout


def text_size(path):
    return sum(int(line.split()[1]) for line in sh(["size", "-A", path]).splitlines() if line.startswith(".text"))


def build(name):
    sizes = {}
    for variant, flags in VARIANTS.items():
        out = BUILD / f"{name}.{variant}"
        if flags is None:
            sh([ROOT / "build/lgec", "-o", out, ROOT / "lib/std.lge", ROOT / "lib/float.lge", PROGRAMS / f"{name}.lge"])
            sizes[variant] = text_size(out)
        else:
            obj = out.with_suffix(out.suffix + ".o")
            sh([*flags, "-c", "-o", obj, PROGRAMS / f"{name}.c"])
            sh(["gcc", "-static", "-o", out, obj, "-lm"])
            sizes[variant] = text_size(obj)
    return sizes


def measure(cmd, cpu):
    """Runs cmd on one core. Returns CPU seconds, involuntary switches and output."""
    r, w = os.pipe()
    pid = os.fork()
    if pid == 0:
        os.sched_setaffinity(0, {cpu})
        os.dup2(w, 1)
        os.close(r)
        os.execv(cmd[0], [str(c) for c in cmd])
    os.close(w)
    with os.fdopen(r, "rb") as f:
        out = f.read()
    _, status, usage = os.wait4(pid, 0)
    if status:
        sys.exit(f"{cmd} failed with status {status}")
    return usage.ru_utime + usage.ru_stime, usage.ru_nivcsw, out


def parse_cycles(text):
    """The count from perf stat -x, output, or None if the event wasn't counted."""
    for line in text.splitlines():
        fields = line.split(",")
        if len(fields) > 2 and fields[2].startswith("cycles") and fields[0].isdigit():
            return int(fields[0])
    return None


def count_cycles(cmd, cpu):
    """User-space cycles of cmd on one core, or None when there are no counters."""
    if not shutil.which("perf"):
        return None
    p = subprocess.run(["perf", "stat", "-x,", "-e", "cycles:u", "--", *map(str, cmd)], capture_output=True, text=True,
                       preexec_fn=lambda: os.sched_setaffinity(0, {cpu}))
    return parse_cycles(p.stderr) if p.returncode == 0 else None


def same_output(a, b):
    """Exact, except that floats may differ in the last digits from fused rounding."""
    if a == b:
        return True
    x, y = a.split(), b.split()
    try:
        return len(x) == len(y) and all(
            p == q or b"." in p and math.isclose(float(p), float(q), rel_tol=1e-8) for p, q in zip(x, y))
    except ValueError:
        return False


def simulate(name):
    out = {}
    for variant in VARIANTS:
        p = subprocess.run(
            ["valgrind", "--tool=cachegrind", "--cache-sim=yes", "--branch-sim=yes", *CACHES,
             "--cachegrind-out-file=/dev/null", BUILD / f"{name}.{variant}", SIM_ARGS[name]],
            capture_output=True, text=True)
        if p.returncode:
            print(f"  cachegrind failed on {name}.{variant}: {p.stderr[-300:]}", file=sys.stderr)
            return None

        def count(label):
            return int(re.search(label + r":\s+([\d,]+)", p.stderr).group(1).replace(",", ""))

        out[variant] = {"instr": count("I\\s+refs"), "d1": count("D1\\s+misses"), "mispredicts": count("Mispredicts")}
    return out


def bootstrap(xs, n=2000):
    rng = random.Random(1)
    meds = sorted(statistics.median(rng.choices(xs, k=len(xs))) for _ in range(n))
    return meds[int(n * 0.025)], meds[int(n * 0.975)]


def spin():
    """A fixed amount of work, to see how steady the machine is."""
    t = time.process_time()
    x = 0
    for i in range(300000):
        x += i * i
    return time.process_time() - t


def geomean(xs):
    return math.exp(sum(map(math.log, xs)) / len(xs))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("programs", nargs="*")
    ap.add_argument("--rounds", type=int, default=15)
    ap.add_argument("--no-sim", action="store_true")
    ap.add_argument("--json")
    ap.add_argument("--markdown")
    args = ap.parse_args()
    names = args.programs or sorted(p.stem for p in PROGRAMS.glob("*.c"))
    BUILD.mkdir(parents=True, exist_ok=True)
    sim = not args.no_sim and shutil.which("valgrind")
    if not args.no_sim and not sim:
        print("valgrind isn't installed, skipping the simulated counts", file=sys.stderr)
    if "clang-best" not in VARIANTS:
        print("clang isn't installed, comparing with GCC only", file=sys.stderr)

    rng = random.Random()
    cpu = max(os.sched_getaffinity(0))
    load = os.getloadavg()[0]
    cycles = count_cycles(["true"], cpu) is not None
    others = list(VARIANTS)[1:]
    results, spins, preempted, runs = {}, [], 0, 0
    sizes = {n: build(n) for n in names}
    for n in names:
        expected = None
        for v in VARIANTS:
            out = measure([BUILD / f"{n}.{v}"], cpu)[2]
            expected = expected or out
            if not same_output(expected, out):
                sys.exit(f"{n}: {v} printed something different")
        times = {v: [] for v in VARIANTS}
        counts = {v: [] for v in VARIANTS}
        for _ in range(args.rounds):
            order = list(VARIANTS)
            rng.shuffle(order)
            spins.append(spin())
            for v in order:
                t, switches, _ = measure([BUILD / f"{n}.{v}"], cpu)
                times[v].append(t)
                preempted += switches
                runs += 1
                if cycles:
                    counts[v].append(count_cycles([BUILD / f"{n}.{v}"], cpu))
        r = {"times": times, "cycles": counts if cycles else None, "text": sizes[n],
             "sim": simulate(n) if sim else None, "ratio": {}, "cycle_ratio": {}}
        for v in others:
            ratios = [a / b for a, b in zip(times["lge"], times[v])]
            r["ratio"][v] = [statistics.median(ratios), *bootstrap(ratios)]
            if cycles:
                ratios = [a / b for a, b in zip(counts["lge"], counts[v])]
                r["cycle_ratio"][v] = [statistics.median(ratios), *bootstrap(ratios)]
        results[n] = r
        print(f"  {n}: " + ", ".join(f"{LABELS[v]} {r['ratio'][v][0]:.2f}" for v in others), file=sys.stderr)

    def cell(m, lo, hi):
        return f"{m:.2f} ({lo:.2f}-{hi:.2f})"

    head = ["program", "LGE s", *[f"time vs {LABELS[v]}" for v in others]]
    if cycles:
        head += [f"cycles vs {LABELS[v]}" for v in others]
    head += [*[f"instr vs {LABELS[v]}" for v in others], "D1 vs GCC -O2", "BM vs GCC -O2", "text"]
    lines = ["Ratios are LGE / the other compiler, so below 1.00 LGE is better. Intervals are 95%.", "",
             "| " + " | ".join(head) + " |", "|---|" + "--:|" * (len(head) - 1)]
    for n, r in results.items():
        row = [n, f"{statistics.median(r['times']['lge']):.3f}", *[cell(*r["ratio"][v]) for v in others]]
        if cycles:
            row += [cell(*r["cycle_ratio"][v]) for v in others]
        if r["sim"]:
            a, b = r["sim"]["lge"], r["sim"]["gcc-O2"]
            row += [f"{a['instr'] / r['sim'][v]['instr']:.2f}" for v in others]
            # Below one event per thousand instructions, libc's startup dominates.
            row += [f"{a[k] / b[k]:.2f}" if max(a[k], b[k]) * 1000 > b["instr"] else "rare" for k in ("d1", "mispredicts")]
        else:
            row += ["-"] * (len(others) + 2)
        row.append(f"{r['text']['lge']} / {r['text']['gcc-O2']}")
        lines.append("| " + " | ".join(row) + " |")
    mean = ["**geometric mean**", "", *[f"**{geomean([r['ratio'][v][0] for r in results.values()]):.3f}**" for v in others]]
    if cycles:
        mean += [f"**{geomean([r['cycle_ratio'][v][0] for r in results.values()]):.3f}**" for v in others]
    if all(r["sim"] for r in results.values()):
        mean += [f"**{geomean([r['sim']['lge']['instr'] / r['sim'][v]['instr'] for r in results.values()]):.3f}**"
                 for v in others]
    else:
        mean += ["-"] * len(others)
    lines.append("| " + " | ".join(mean + ["", "", ""]) + " |")
    flags = ", ".join(f"{LABELS[v]} is `{' '.join(VARIANTS[v])}`" for v in others)
    lines += ["", f"{flags}. " + ("Cycles are user-space cycles from perf." if cycles else
                                  "This machine has no cycle counters, so there's no cycles column.")]
    spread = statistics.quantiles(spins, n=20)
    lines += [f"{args.rounds} interleaved rounds on CPU {cpu}. Load average at start {load:.2f}, "
              f"{preempted / runs:.1f} involuntary context switches per run. A fixed calibration loop took between "
              f"{spread[0] / statistics.median(spins):.2f} and {spread[-1] / statistics.median(spins):.2f} times its median "
              "(5th and 95th percentile)."]
    report = "\n".join(lines)
    print(report)
    if args.markdown:
        Path(args.markdown).write_text(report + "\n")
    if args.json:
        Path(args.json).write_text(json.dumps(results, indent=1))


if __name__ == "__main__":
    main()
