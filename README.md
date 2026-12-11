# lang-experiments

This repository aims to create custom programming language experiments to demonstrate
things such as codegen, ergonomics, interesting experiments and overall language
design. The primary objective is to have a concise subset that is capable of matching
or beating GCC on a well-defined set of fair benchmarks. There are no hard rules on
how the language should look like, and it's something we'll fine tune as we go.

## Rules

1. No LLVM or codegen outside of our own
2. Self-hosting comes first
3. Formal set of documents (such as EBNF) to maintain precision and clarity
4. No garbage collection or expensive runtime operations
5. Keep the targets short - for now linux-aarch64 or similar will do

## About

The language shall be called LanguageExperiment (extension .lge).

## Usage

Needs an AArch64 Linux machine with GCC, make and Python 3. The benchmarks also use Valgrind,
and Clang when it's installed.

    make            # bootstrap build/lgec from the C seed
    make test       # language tests, diagnostics, and differential fuzzing against GCC
    make bench      # compare with GCC and Clang and write bench/results.md

    build/lgec -o hello lib/std.lge hello.lge

`lgec -check` adds bounds checks, `-no-fuse` keeps multiplications and additions separate,
`-few-regs` stresses the register allocator, `-verify` checks the IR after every pass,
`-stats` prints what each pass changed, `-lines file` writes which source line each
instruction came from, and `-dump name` prints a function's IR.

    python3 bench/heat.py richards                            # hot lines, LGE next to GCC and Clang
    python3 bench/heat.py --vs lge --vs "lge -no-fuse" nbody  # what one flag changes
    python3 bench/heat.py --serve                             # the same as a local page
    python3 bench/ab.py HEAD build/lgec                       # faster than the last commit?
    python3 bench/selfhost.py                                 # lgec compiling itself

## Layout

| Path | Contents |
|---|---|
| `docs/` | [Grammar](docs/grammar.ebnf), [language](docs/language.md), [compiler](docs/compiler.md), [benchmarks](docs/benchmarks.md) |
| `seed/` | Bootstrap compiler in C |
| `src/` | The compiler, in LGE, one directory per stage |
| `lib/` | Arenas, output, files and program startup |
| `tests/` | Test runner, fuzzer, test-case reducer, and checks of the verifier and of `src/` |
| `editors/` | [VS Code extension](editors/vscode/README.md) |
| `bench/` | Benchmark programs in C and LGE, and the harness |
