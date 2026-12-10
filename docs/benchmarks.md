# Benchmarks

The goal is to match or beat `gcc -O2`. Reports also show `-O3 -mcpu=native`. Current numbers
are in [results.md](../bench/results.md).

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
- C is linked statically, so neither side pays for dynamic loading.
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
and took 47% longer. This VM exposes no hardware counters, or cycles would be the better
measure.

Every report ends with how often processes were preempted and how steady a calibration loop
was. `bench/hot.py` shows where a program's instructions are spent.
