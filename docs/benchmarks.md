# Benchmarks

The goal is to match or beat `gcc -O2`. Reports also compare with the best each C compiler
can do: `gcc -O3 -mcpu=native -funroll-loops` and `clang -O3 -mcpu=native`. Those were the
fastest settings measured on these programs; `-funroll-loops` helped GCC, and Clang already
unrolls at `-O3`. Settings that change results, such as `-ffast-math`, and profile-guided
builds aren't used, since LGE has neither. Current numbers are in
[results.md](../bench/results.md).

Clang is there as a second opinion. When LGE loses to both compilers, they probably know a
technique LGE lacks. When it loses to one, that may be a heuristic that happens to fit the
program. It's left out when it isn't installed.

## Programs

The list was fixed before the first measurement, and programs aren't dropped for being slow.

| Source | Programs |
|---|---|
| Computer Language Benchmarks Game | `nbody`, `fannkuch`, `spectralnorm`, `mandelbrot`, `binarytrees`, `fasta`, `knucleotide` |
| Stanford integer benchmarks (Hennessy and Nye) | `queens`, `quicksort`, `towers`, `intmm` |
| PolyBench/C | `gemm` |
| Martin Richards | `richards` |
| BYTE (Gilbreath) | `sieve` |
| FIPS 180-4 and RFC 1952 | `sha256`, `crc32` |

They were rewritten for this repository in both languages rather than copied, so results can't
be compared with numbers published for the originals. Some are reduced to the part that does
the work: `fasta` counts bases, `mandelbrot` prints a checksum, `knucleotide` is only its hash
table, and `richards` picks task bodies with a `switch` because LGE has no function pointers.

## Keeping it fair

- Each pair uses the same algorithm, data layout and integer widths.
- Both sides allocate from the same arena design. `bench/programs/common.h` is
  `lib/std.lge` in C.
- C is a single file of `static` functions, so GCC sees the whole program too.
- C is linked statically, so neither side pays for dynamic loading. Both C compilers link
  through GCC against the same libc.
- The harness refuses to report on a program whose outputs differ.
- LGE wraps on signed overflow and C is compiled without `-fwrapv`, so GCC keeps the freedom
  its users normally have.

## Measuring on a shared machine

`bench/run.py` never uses wall time. It reports CPU time charged to the process, with variants
interleaved in random order on one core and compared within each round. Cachegrind supplies
instruction counts, cache misses and mispredictions, which don't depend on load at all.

Neither is enough alone. CPU time still drifts with clock speed and with neighbours using the
shared cache, so read the interval and not only the median: if it spans 1.00, that run doesn't
show a difference. Instruction counts are repeatable, but say nothing about latency or
prediction on the real core. `richards` once executed 8% more instructions than GCC's version
and took 47% longer. Cycles would be the better measure. When `perf` can count them, reports
add a cycles column, measured in the same interleaved rounds. This VM has no counters, so it
doesn't.

The C side pays for libc's startup, about 120,000 instructions, and LGE's runtime for about
6,000. That's about 1% of the smallest simulated run (`mandelbrot`), and far less of the timed
ones.

Every report ends with how often processes were preempted and how steady a calibration loop
was.

## Did a change make it faster?

`bench/ab.py OLD NEW` compares two builds of lgec, each a binary or a git revision, as in
`ab.py HEAD build/lgec` for the working tree against the last commit. Revisions are built in
worktrees under `build/ab/`. Programs that compile to the same binary aren't timed.

A single interval isn't enough to decide. It only sees the noise within one run, and on this
VM `richards` once came out 3.6% slower with an interval clear of 1.00, when the only code that
had changed was in `put_str`. So `ab.py` repeats the whole comparison and calls a program faster
or slower only when every repeat agrees.

Fewer instructions often don't mean less time. Removing tail calls cut 15% of the instructions
in `towers` and made it 2% slower; removing a move and a branch from `gemm`'s inner loop cut 8%
and changed nothing, because that loop waits on its loads and stores. `--instr` shows the count
next to the time, but only the time decides.

## The compiler as a benchmark

The programs above are small. `bench/selfhost.py` times the biggest program there is: lgec
compiling itself, about 10,000 lines, in 0.11 s of CPU time. lgec built by itself runs 4.8 times
faster than lgec built by the seed, with the same output.

lgec isn't written in C, so GCC and Clang can't build it. As a rough point of comparison, the
script builds `seed/seed.c` with both, at `-O0` and optimized, and reports each optimizer's gain
over its own unoptimized build. These gains don't rank the optimizers: the seed's code executes
8.5 times the instructions of lgec's own, while `gcc -O0` executes only twice what `-O2` does. A
direct comparison would need lgec as C, from a C backend.

## Finding where the time goes

The compilers inline nearly every benchmark into `main`, so a profile by function says
little. `bench/heat.py name` profiles the builds under Callgrind and charges instructions,
mispredicted branches and D1 misses to source lines: through `lgec -lines` for LGE and DWARF
for C, built with each variant's flags and `-g`. The versions are written in parallel, so
their hot lines can be read side by side. It also takes any `.lge` files, `heat.py a.lge b.lge -- args`.

Each column is a side: `lge` with any of `-check`, `-no-fuse`, `-few-regs` and `-verify`, a
variant from `run.py`, or `gcc` or `clang` with optimization flags. `--vs` picks them, as in
`heat.py --vs lge --vs "lge -no-fuse" --vs "clang -O1" nbody`. Callgrind simulates, so a
second run gives the same counts and there's nothing to average; input size is what changes
the picture, and it's the program's arguments.

libc has no line information, so it's listed by function. Code a C compiler couldn't pin to
one line, which Clang has a lot of, is a "no line" row at the top of the file. Metrics below
one event per thousand instructions are marked as too rare for percentages, as in `run.py`.

Totals are exact, but on the C side Callgrind can charge loop instructions to a nearby call
into libc. In `sieve` it mistakes the return from `memset`, reached through an IFUNC, for a
call, and a million inner-loop iterations show up on the `memset` line. LGE programs don't
call libc, so their side isn't affected.

`heat.py --serve` shows the same on a page at `http://127.0.0.1:8765/`, where sides are
ticked, added and removed, and the program's arguments can be changed. Each side is profiled
once and cached. Clicking a line lists its instructions. The Assembly view lists every
executed instruction by function, each tagged with its source line, and clicking one goes back
to that line.

The refresh button runs `make` and profiles the LGE sides again, so a change to `src/` can be
checked without leaving the page. Pinning a baseline first shows how much each line's cost
changed since.

The server only listens on 127.0.0.1. Since any page in the browser can send it requests, it
wants a header other origins can't send, checks the `Host` header, and only passes on
compiler flags that change code generation.

`bench/hot.py` lists the hottest machine instructions directly, without source.
