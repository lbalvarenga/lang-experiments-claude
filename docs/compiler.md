# Compiler

`lgec` is a whole-program optimizing compiler for linux-aarch64. It's written in LGE, encodes
its own instructions and writes its own ELF files, so nothing outside this repository touches
a program after its source is read. GCC builds the seed and the C side of the benchmarks, and
nothing else.

## Bootstrapping

`seed/seed.c` compiles the subset of LGE that `src/` uses: no floats and no initialized
globals. It's a one-pass stack-machine compiler and isn't meant to grow. `make` builds

    seed(C)  ->  stage1  ->  stage2  ->  stage3 = lgec

and fails unless stage2 and stage3 are identical. When a change to `src/` breaks that, stage1
is the place to look: it contains the new optimizer but was compiled by the simple seed.
`LGEC=build/stage1 python3 tests/fuzz.py` tests it.

## Pipeline

| File | Job |
|---|---|
| `lex`, `float`, `parse` | Tokens, exact decimal-to-double conversion, syntax tree |
| `types`, `lower` | Type checking and lowering to IR in one walk. Locals start as stack slots |
| `ir`, `cfg` | SSA values in basic blocks. Order, dominators, loops, cleanup |
| `promote` | Stack slots to SSA values |
| `gvn` | Value numbering, algebraic simplification, division by constants, dead code |
| `inline` | Inlining, callees first, and expansion of small recursive functions |
| `memory` | Alias analysis, load elimination, loop-invariant motion, if-conversion, branch joining |
| `thread` | Branches decided by an earlier test or by the incoming edge |
| `vector` | NEON vectorization of inner loops, and of outer loops around uniform inner ones |
| `select` | Folding into AArch64 operand forms, placement of constants |
| `regalloc` | Liveness, phi coalescing, block frequencies, priority-based register assignment |
| `split` | Live-range splitting around the allocator |
| `emit`, `elf` | Encoding, shrink-wrapped frames, copying of small blocks, the executable |

`main.lge` has the order the passes run in. `lgec -dump name` prints a function's IR after
optimization and again after instruction selection.

## Choices worth knowing

- **Loops are rotated during lowering.** The condition is lowered twice, before the loop and
  at its bottom, so no pass has to do it later.
- **SSA repair goes through memory.** Jump threading copies blocks, which breaks SSA. It
  stores the affected values to fresh stack slots and lets `promote` rebuild the phis.
- **Alias analysis uses names, types and escapes.** An access that starts from a global
  variable remembers which one. A global whose address is never taken can't be reached
  through a pointer. Types of different classes don't alias (see [language.md](language.md)).
- **Clobbers are known per function.** Callees are generated first, so a call only costs the
  registers its callee really overwrites. Functions in a recursive cycle assume the worst.
- **Unallocated constants and stack addresses are recomputed**, not spilled. x16-x18 and v29-v31 are kept free for
  that and for reloading spilled values.
- **Splitting wraps the allocator instead of living inside it.** When a web finds no register,
  `split` inserts moves that cut it at the innermost loop around its uses, around a loop that
  changes it, or before a run of uses between calls, and allocation starts over. Pieces that
  still fail are put back together, and if the estimated cost hasn't gone down, all of them
  are. `lgec -few-regs` leaves five integer and three floating-point registers so that tests
  reach this code. Ordinary programs rarely do.
- **Small blocks are copied instead of jumped to.** This happens at emission, after
  registers are assigned. It matters for branch prediction: each copy gets its own history.

## Known limits

- The induction variable of a vectorized loop has to be a 64-bit signed integer that steps by
  one. There are no runtime alias checks, so loops over slices passed as parameters are only
  vectorized when their element types can't alias. Minimum, maximum and conditional updates
  aren't vectorized.
- Block frequencies are guesses from the shape of the code. There's no profile to correct them.
- Instructions aren't scheduled.
- LGE defines signed overflow as wrapping, so `x / 2` needs a correction that C compilers can
  drop when they prove `x` positive from undefined behaviour. `spectralnorm` shows that cost.
