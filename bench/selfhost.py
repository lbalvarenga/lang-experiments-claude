#!/usr/bin/env python3
"""How much each optimizer gains on a compiler: the one in this repository.

lgec isn't written in C, so it can't be built by GCC or Clang. What can be
compared is the gain over an unoptimized build of the same program:

  lgec     built by the seed (simple stack-machine code) and by itself
  seed.c   built by GCC and by Clang at -O0, -O2 and their best settings

Every build compiles lgec's own source, so the work is the same for all of
them, and the lgec builds produce the same output. The seed does less than lgec
(one pass, no optimization), which is why only the gains are compared and not
lgec's time against the seed's. Timing is as in run.py: CPU time, builds
interleaved in random order on one core, 95% bootstrap intervals.

The gains don't rank the optimizers, because the baselines aren't equally
naive: the seed's stack-machine code is much slower than gcc -O0's. The report
says by how much, from instruction counts. Its last line is what to track: how
long lgec takes to compile itself.

usage: selfhost.py [--rounds N]
"""
import argparse
import os
import random
import shutil
import statistics
import sys

import callgrind
import run

ROOT = run.ROOT
OUT = ROOT / "build" / "self"
SOURCE = [ROOT / "lib/std.lge", *sorted((ROOT / "src").rglob("*.lge"), key=lambda p: str(p).encode())]


def seed_builds():
    builds = {}
    for compiler in ("gcc", "clang"):
        if not shutil.which(compiler):
            continue
        best = next(v for k, v in run.VARIANTS.items() if v and k.startswith(compiler) and k.endswith("best"))
        for label, flags in (("-O0", ["-O0"]), ("-O2", ["-O2"]), ("best", best[1:])):
            out = OUT / f"seed.{compiler}{label}"
            run.sh([compiler, *flags, "-w", "-o", out, ROOT / "seed/seed.c"])
            builds[f"seed by {compiler} {label}"] = out
    return builds


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--rounds", type=int, default=15)
    a = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    builds = {"lgec by the seed": ROOT / "build/stage1", "lgec by lgec": ROOT / "build/lgec", **seed_builds()}
    for b in builds.values():
        if not b.is_file():
            sys.exit(f"{b} is missing; run make first")
    cmd = lambda name: [builds[name], "-o", OUT / f"out.{name.replace(' ', '_')}", *SOURCE]

    outputs = {}
    for name in builds:
        run.measure(cmd(name), max(os.sched_getaffinity(0)))
        outputs[name] = (OUT / f"out.{name.replace(' ', '_')}").read_bytes()
    for kind in ("lgec", "seed"):
        if len({outputs[n] for n in builds if n.startswith(kind)}) != 1:
            sys.exit(f"the builds of {kind} disagree about what they produce")

    cpu = max(os.sched_getaffinity(0))
    rng = random.Random()
    times = {n: [] for n in builds}
    for r in range(a.rounds):
        order = list(builds)
        rng.shuffle(order)
        for n in order:
            times[n].append(run.measure(cmd(n), cpu)[0])
        print(f"  round {r + 1}", file=sys.stderr)

    def gain(slow, fast):
        ratios = [s / f for s, f in zip(times[slow], times[fast])]
        lo, hi = run.bootstrap(ratios)
        return f"{statistics.median(ratios):.2f}x ({lo:.2f}-{hi:.2f})"

    instr = {}
    for n in builds:
        _, costs = callgrind.profile(cmd(n), sim=False)
        instr[n] = sum(row[0] for row in costs.values())

    print("Each build compiles lgec's source. Gains are how many times faster the optimized build is.\n")
    print("| build | CPU s | instructions |")
    print("|---|--:|--:|")
    for n in builds:
        print(f"| {n} | {statistics.median(times[n]):.3f} | {instr[n]:,} |")
    print("\n| optimizer | gain over its unoptimized build |")
    print("|---|--:|")
    print(f"| lgec, over the seed's code | {gain('lgec by the seed', 'lgec by lgec')} |")
    for compiler in ("gcc", "clang"):
        for level in ("-O2", "best"):
            name = f"seed by {compiler} {level}"
            if name in builds:
                print(f"| {compiler} {level}, over {compiler} -O0 | {gain(f'seed by {compiler} -O0', name)} |")
    naive = [f"lgec's {instr['lgec by the seed'] / instr['lgec by lgec']:.1f}x"]
    for compiler in ("gcc", "clang"):
        if f"seed by {compiler} -O0" in builds:
            naive.append(f"{compiler} -O0's {instr[f'seed by {compiler} -O0'] / instr[f'seed by {compiler} -O2']:.1f}x")
    print(f"\nThe baselines aren't equally naive, so these gains don't rank the optimizers. In instructions, "
          f"each unoptimized build against the optimized one: {', '.join(naive)}.")
    print(f"\n{a.rounds} interleaved rounds on CPU {cpu}. Best settings are run.py's: "
          + ", ".join(f"`{' '.join(v)}`" for k, v in run.VARIANTS.items() if v and k.endswith("best")) + ".")
    print(f"lgec compiles itself, {sum(len(f.read_text().splitlines()) for f in SOURCE):,} lines, "
          f"in {statistics.median(times['lgec by lgec']):.3f} s of CPU time.")


if __name__ == "__main__":
    main()
