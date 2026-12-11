# Working on lang-experiments

Read `README.md`, `STYLE.md` and `docs/compiler.md` first. This file adds what isn't obvious
from them.

## Building and testing

- `make` bootstraps seed → stage1 → stage2 → stage3 and fails unless stage2 and stage3 are
  identical. Takes a few seconds. If a change to `src/` breaks the fixed point, debug with
  `build/stage1` (new optimizer, compiled by the simple seed).
- `make test` takes a few minutes, mostly the 1000-program fuzz run. For a quick loop, run
  `python3 tests/layers.py` and `python3 tests/run.py`.
- To compile `src/` by hand in the same order as the Makefile, sort in the C locale:
  `LC_ALL=C find src -name '*.lge' | LC_ALL=C sort`. A different order gives a different binary.
- The machine is an AArch64 VM with no hardware counters. Measure with Callgrind and
  Cachegrind (Valgrind), never wall time. See `docs/benchmarks.md`.

## Rules the tests enforce

- `tests/layers.py`: directories in `src/` are layers (support, syntax, types, ir, lower,
  opt, codegen/select, codegen/regalloc, codegen/emit, verify, .). Code only uses its own
  layer and earlier ones. File names are unique across `src/`, lower_snake_case, and start
  with a `//` line saying what the file is for.
- Every pass in `pipeline.lge` is followed by `verify(f, "name")`. `-verify` and `-stats` both
  hook in there.
- `-verify`, `-stats` and `-lines` must not change the output binary. `tests/run.py` checks
  this on every benchmark and test.
- `tests/mutants.py` breaks passes on purpose and expects the verifier to name the right one.

## Gotchas in src/

- LGE has no modules: every top-level name is global, so pick specific names.
- New `Value` fields: `clone_value` in `ir/build.lge` copies them one by one, so add yours
  there.
- New `Block` fields that belong to the terminator: blocks are copied or merged in
  `ir/cfg_cleanup.lge` (merge), `opt/inline.lge` (`split_after`, `copy_exit`),
  `opt/jump_threading.lge` (`copy_for_pred`) and `opt/vector_widening.lge`. Update all of them.
- Values are created through `new_value`, and inserted through `append`, `prepend` and
  `insert_before`. These are the hooks for anything every value should carry (see `src` for
  `-lines`).
- Globals are addressed absolutely, and `.bss` starts at 0x20000000, which one `mov` builds; most
  other addresses need a `movk` too. A global added to `lib/std.lge` shifts every program's
  globals, and once made towers 7% slower. Check `ab.py` after touching globals in `lib/`.
- Emission is driven by `emit_value` and `emit_terminator`. Every instruction word goes
  through `put()` in `codegen/emit/encoder.lge`. Small blocks are copied at their jump sites,
  so one block can be emitted more than once.

## Inspection tools

- `bench/heat.py name` gives costs by source line, LGE next to every C variant in `run.py`.
  `--vs SIDE` picks sides, such as `"lge -no-fuse"` or `"clang -O1"`. `parse_side` decides which
  flags the server accepts; keep it to flags that only change code generation. Add `--serve`
  for a local page (port 8765) whose refresh button runs `make` first.
- `bench/hot.py binary args` lists the hottest machine instructions.
- `bench/ab.py OLD NEW [program...]` decides whether a compiler change is faster: OLD and NEW are
  lgec binaries or git revisions, e.g. `ab.py HEAD build/lgec`. Judge changes by its verdict,
  not by instruction counts; both towers (15% fewer instructions, 2% slower) and gemm (8% fewer,
  no change) showed the two disagree. After `make clean`, run `git worktree prune`.
- `bench/selfhost.py` times lgec compiling itself (about 0.11 s), the one large program to track.
  Its comparison with GCC and Clang goes through seed.c and is only indicative; see
  docs/benchmarks.md.
- `lgec -stats` shows what each pass changed in each function, plus totals per pass.
- `lgec -dump name` prints a function's IR after optimization and after selection.
- `bench/callgrind.py` is the shared Callgrind parser. Valgrind doesn't read lgec's symbol
  table, so addresses are resolved with `nm`. Cachegrind charges everything to `???` because
  there's no debug info; use Callgrind with `--dump-instr=yes`.
- On GCC's static binaries, Callgrind sometimes charges loop instructions to a nearby libc
  call (seen with `memset` in sieve). Totals stay right. Read GCC line counts near libc calls
  with suspicion.
- Both compilers inline nearly every benchmark into `main`/`rt_start`, so profiles by
  function say little. Use source lines instead.
- `bench/run.py` is importable (it has a `__main__` guard) for `SIM_ARGS`, `PROGRAMS`, `VARIANTS`
  and `sh`. To try other flags, override `run.VARIANTS` and `run.BUILD` from a script.
- This VM has no PMU (`/sys/bus/event_source/devices` has no `armv8_pmuv3`), so perf can't
  count cycles here. `run.py` adds its cycles column only where it can.
- Don't `pkill -f` with a pattern that also appears in your own command line: it kills the
  shell running it.

## Conventions

- LGE uses 2-space indentation, as STYLE.md says. The existing Python uses 4 spaces; match
  the file you're in.
- Comments are few and assume an experienced reader. Docs are direct prose, not bullet dumps.
- Commit subjects are short and imperative ("Add …", "Split …"), one topic per commit.
