#!/usr/bin/env python3
"""Compares two builds of lgec on bench/programs: is the new one faster?

Each side is an lgec binary or a git revision, which is built in a worktree
under build/ab/. lib/ belongs to a side, so it comes from the revision's tree,
or from the tree a build/lgec binary sits in; the programs are this tree's.
Programs are timed as run.py times them, interleaved in random order on one
core, with a 95% bootstrap interval on the median ratio.

On a shared machine that interval can exclude 1.00 when nothing changed, since
it only sees noise within a run and not drift between runs. So the comparison
is repeated, and a program counts as faster or slower only when every repeat
says so. Programs that compile to the same binary aren't timed.

usage: ab.py [--rounds N] [--repeats N] [--instr] OLD NEW [program...]
  e.g. ab.py HEAD build/lgec          the working tree against the last commit
       ab.py main HEAD richards towers
"""
import argparse
import os
import random
import statistics
import subprocess
import sys
from pathlib import Path

import callgrind
import run

ROOT = run.ROOT
OUT = ROOT / "build" / "ab"


def lgec(side):
    """An lgec binary for a path or a git revision, and the tree whose lib/ goes with it."""
    if Path(side).is_file():
        binary = Path(side).resolve()
        tree = binary.parent.parent
        return binary, tree if (tree / "lib/std.lge").is_file() else ROOT
    rev = subprocess.run(["git", "rev-parse", "--verify", "--quiet", f"{side}^{{commit}}"], cwd=ROOT,
                         capture_output=True, text=True)
    if rev.returncode:
        sys.exit(f"ab.py: {side} is neither a file nor a git revision")
    sha = rev.stdout.strip()
    tree = OUT / f"rev-{sha[:12]}"
    if not (tree / "build/lgec").is_file():
        if not tree.exists():
            run.sh(["git", "-C", ROOT, "worktree", "add", "--detach", "--quiet", tree, sha])
        print(f"building {side} ({sha[:12]})", file=sys.stderr)
        run.sh(["make", "-C", tree, "-s", "build/lgec"])
    return tree / "build/lgec", tree


def instructions(binary, name):
    _, costs = callgrind.profile([binary, run.SIM_ARGS[name]], sim=False)
    return sum(row[0] for row in costs.values())


def compare(bins, cpu, rounds, rng):
    times = {"old": [], "new": []}
    for _ in range(rounds):
        order = ["old", "new"]
        rng.shuffle(order)
        for side in order:
            times[side].append(run.measure([bins[side]], cpu)[0])
    ratios = [n / o for n, o in zip(times["new"], times["old"])]
    return [statistics.median(ratios), *run.bootstrap(ratios)]


def verdict(repeats):
    if all(hi < 1 for _, _, hi in repeats):
        return "faster"
    if all(lo > 1 for _, lo, _ in repeats):
        return "slower"
    return "no change"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("old")
    ap.add_argument("new")
    ap.add_argument("programs", nargs="*")
    ap.add_argument("--rounds", type=int, default=15)
    ap.add_argument("--repeats", type=int, default=2)
    ap.add_argument("--instr", action="store_true", help="also count instructions with Callgrind")
    a = ap.parse_args()
    names = a.programs or sorted(run.SIM_ARGS)
    compilers = {"old": lgec(a.old), "new": lgec(a.new)}
    OUT.mkdir(parents=True, exist_ok=True)
    cpu = max(os.sched_getaffinity(0))
    rng = random.Random()

    bins, rows = {}, {}
    for n in names:
        bins[n] = {}
        for side, (compiler, tree) in compilers.items():
            bins[n][side] = OUT / f"{n}.{side}"
            run.sh([compiler, "-o", bins[n][side], tree / "lib/std.lge", tree / "lib/float.lge", run.PROGRAMS / f"{n}.lge"])
        outputs = [run.measure([bins[n][side]], cpu)[2] for side in ("old", "new")]
        if not run.same_output(*outputs):
            sys.exit(f"{n}: the two builds print different things")
        rows[n] = {"same": bins[n]["old"].read_bytes() == bins[n]["new"].read_bytes(), "repeats": []}
        if a.instr and not rows[n]["same"]:
            rows[n]["instr"] = instructions(bins[n]["new"], n) / instructions(bins[n]["old"], n)

    # Each repeat goes over every program, so that the repeats are far apart in time.
    timed = [n for n in names if not rows[n]["same"]]
    for r in range(a.repeats):
        for n in timed:
            rows[n]["repeats"].append(compare(bins[n], cpu, a.rounds, rng))
            print(f"  {n} repeat {r + 1}: {rows[n]['repeats'][-1][0]:.3f}", file=sys.stderr)

    print("Ratios are new / old, so below 1.00 the new build is faster. Intervals are 95%.\n")
    print(f"| program | time, per repeat | verdict |{' instructions |' if a.instr else ''}")
    print(f"|---|---|---|{'--:|' if a.instr else ''}")
    for n in names:
        row = rows[n]
        if row["same"]:
            cells = ["", "same binary"] + ([""] if a.instr else [])
        else:
            cells = [", ".join(f"{m:.3f} ({lo:.3f}-{hi:.3f})" for m, lo, hi in row["repeats"]), verdict(row["repeats"])]
            if a.instr:
                cells.append(f"{row['instr']:.3f}")
        print(f"| {n} | " + " | ".join(cells) + " |")
    print(f"\n{a.rounds} interleaved rounds per repeat, {a.repeats} repeats, on CPU {cpu}.")


if __name__ == "__main__":
    main()
