#!/usr/bin/env python3
"""Checks the checker: breaks one pass at a time and expects -verify to blame it.

The mutants leave malformed IR behind. Passes that compute the wrong thing with
well-formed IR are out of the verifier's reach, and the fuzzer's job.

Each mutant is an edit to src/. An edit that no longer applies is an error, so
keep them in step with the code.
"""
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "build/mutants"
LIB = [ROOT / "lib/std.lge", ROOT / "lib/float.lge"]
SRC = sorted((ROOT / "src").rglob("*.lge"))
INPUTS = [[ROOT / "lib/std.lge", *SRC]] + [
    [*LIB, p] for p in [*sorted((ROOT / "bench/programs").glob("*.lge")), *sorted((ROOT / "tests").glob("*.lge"))]]

# Name, file (names are unique across src/), original text, broken text, the pass to blame.
MUTANTS = [
    ("value numbering ignores dominance", "gvn", " && dominates(x.block, v.block)", "", "gvn"),
    ("dead code removal forgets control operands", "dead_code", "      mark_live(b.ctl[j], &work)\n", "", "remove_dead"),
    ("removing an edge leaves the phi argument", "cfg", "    v.args = v.args[0:b.preds.n - 1]\n", "", None),
    ("merging blocks leaves the old predecessor", "cfg_cleanup", "    t.preds.at[pred_index(t, s)] = b\n", "", "cleanup_cfg"),
    ("promotion carries values into sibling branches", "promote", "    undo.v.cur = undo.old\n", "", "promote"),
    ("inlining loses the second result", "inline", "    replace(second, results[1])\n", "", "inline_calls"),
    ("load merging reads an address too early", "loads", "v.args[0].block == b || clobbered_before(v)",
     "clobbered_before(v)", "optimize_memory"),
    ("hoisting ignores where operands come from", "hoist", "    if !outside(v.args[i], l) { return false }\n", "",
     "hoist_invariants"),
    ("widened values keep their scalar type", "vector_widening", "    c.type = MQ\n", "", "vectorize"),
    ("joining branches leaves dominators stale", "branch_joining",
     "if join_branch(f.blocks.at[i]) { any = true }", "join_branch(f.blocks.at[i])", "join_branches"),
    ("jump threading doesn't repair SSA", "jump_threading", "        x.args[j] = l\n", "", "thread_once"),
    ("splats forget their lanes", "vector_widening", "  d.lane = lane_of(v)\n", "", "vectorize"),
    ("constants shared between widths (had this bug)", "constants",
     "(a.type == b.type || a.op == O_CONST && a.imm >= 0)", "(a.type == MD) == (b.type == MD)", "select_func"),
    ("a move's own use isn't counted (had this bug)", "block_layout", "    prepend(s, m)\n    v.uses++\n", "    prepend(s, m)\n",
     "allocate_registers"),
    ("coalescing ignores interference", "coalescing", "if overlap(x.segs, y.segs) || x.fp != y.fp {", "if x.fp != y.fp {",
     "allocate_registers"),
    ("calls don't clobber anything", "costs", "        w.avoid |= calls[k].clobbers\n", "", "allocate_registers"),
    ("vectors survive calls in half-saved registers (had this bug)", "costs", "if w.quad && crosses {", "if w.quad && w.avoid != 0 {",
     "allocate_registers"),
    ("occupied registers look free", "assignment", "    if reg_busy(r + base, w.segs) { continue }\n", "", "allocate_registers"),
    ("splitting cuts a value where it isn't defined", "splitting", "if l == nil || in_loop(v.block, l) ||", "if l == nil ||",
     "allocate_registers"),
]


def build(n, mutant):
    name, file, old, new, _ = mutant
    work = OUT / str(n)
    work.mkdir(parents=True, exist_ok=True)
    sources = []
    for p in SRC:
        text = p.read_text()
        if p.stem == file:
            if text.count(old) < 1:
                return None, "the edit no longer applies"
            text = text.replace(old, new, 1)
        (work / p.name).write_text(text)
        sources.append(work / p.name)
    built = subprocess.run([ROOT / "build/lgec", "-o", work / "lgec", ROOT / "lib/std.lge", *sources], capture_output=True, text=True)
    return (work / "lgec", "") if built.returncode == 0 else (None, built.stderr)


def check(job):
    n, mutant = job
    compiler, problem = build(n, mutant)
    if compiler is None:
        return f"can't build: {problem}"
    crashed = False
    for flags, files in [(f, i) for i in INPUTS for f in ([], ["-few-regs"])]:
        try:
            got = subprocess.run([compiler, "-verify", *flags, "-o", OUT / str(n) / "out", *files], capture_output=True, text=True, timeout=60)
        except subprocess.TimeoutExpired:
            crashed = True
            continue
        m = re.search(r"internal error: (\w+) broke (\w+): (.*)", got.stderr)
        if m:
            right = mutant[4] in (None, m[1])
            return "" if right else f"blamed {m[1]} ({m[3]}) instead of {mutant[4]}"
        crashed = crashed or got.returncode != 0
    return "crashed the compiler without a report" if crashed else "went unnoticed"


with ThreadPoolExecutor(8) as pool:
    results = list(pool.map(check, enumerate(MUTANTS)))
for mutant, problem in zip(MUTANTS, results):
    if problem:
        print(f"MISSED {mutant[0]}: {problem}")
caught = results.count("")
print(f"{caught}/{len(MUTANTS)} broken compilers caught")
sys.exit(caught != len(MUTANTS))
