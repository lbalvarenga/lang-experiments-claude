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
