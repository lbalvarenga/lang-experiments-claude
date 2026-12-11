# Language

The syntax is in [grammar.ebnf](grammar.ebnf). This document covers what the grammar can't.

## Types

| Type | Meaning |
|---|---|
| `i8 i16 i32 i64`, `u8 u16 u32 u64` | Two's complement integers |
| `int`, `uint` | Other names for `i64` and `u64` |
| `f64` | IEEE 754 binary64 |
| `bool` | `true` or `false`, one byte in memory |
| `*T` | Pointer, possibly `nil` |
| `[]T` | Slice: a pointer and an `int` length, available as `.ptr` and `.len` |
| `[N]T` | Array of `N` elements, stored inline |
| `str` | Another name for `[]u8` |

Struct fields are laid out in declaration order with natural alignment.

There are no implicit conversions between typed values. Integer and float literals, and
constants built from them, are untyped and take the type of the other operand. They default
to `int` and `f64`. Everything else is converted with `as`: integers truncate or extend
according to the source type, floats truncate toward zero and saturate, and pointers convert
to and from each other and 64-bit integers.

## Values and storage

Variables start zeroed. Structs and arrays are copied by assignment, but can't be passed or
returned by value: pass a pointer. Scalars, pointers and slices go through registers.
A function takes at most 16 argument words, where a slice is two words, and at most 8 of them
can be `f64`.

`.` and `[]` see through one pointer, so `p.x` works on a `*Vec` and `p[i]` indexes memory
starting at a `*T`. A pointer to an array indexes the array.

## Defined behaviour

Less is left undefined than in C, and none of these cost an instruction on AArch64:

- Integer arithmetic wraps.
- `x / 0` is `0` and `x % 0` is `x`. Dividing the minimum integer by `-1` wraps.
- Shift counts are taken modulo the operand width (modulo 32 for types under 32 bits).

Still undefined:

- Indexing outside an object. `lgec -check` traps on slice and array indexing that is out of
  range, at a cost, and is what the tests run with.
- Accessing memory through a type of a different class than it was written with. The classes
  are `f64`, pointers, and integers by size. `u8` may alias anything.
- Using a pointer to a local after its function returns.

A multiplication feeding an addition may be fused into one rounding step, as GCC does by
default for GNU C. `lgec -no-fuse` turns that off.

## Control flow

`for` is the only loop. `switch` cases don't fall through and their labels are constants.
`break` and `continue` always refer to the enclosing `for`, including from inside a `switch`.

## Memory

There is no garbage collector and no `free`. Memory comes from arenas (`lib/std.lge`):

    var a Arena
    p := new(&a, Node)          // *Node, zeroed
    xs := make(&a, int, 1000)   // []int, zeroed
    arena_reset(&a)             // keeps the newest chunk for reuse
    arena_free(&a)              // returns everything to the OS

## Builtins

| Builtin | Result |
|---|---|
| `len(x)` | Length of a slice or array |
| `sizeof(T)` | Size in bytes, an untyped constant |
| `new(arena, T)`, `make(arena, T, n)` | `*T` and `[]T` |
| `sqrt(x)`, `fabs(x)` | `f64` |
| `bits(x)`, `from_bits(u)` | Reinterpret `f64` as `u64` and back |
| `clz(x)`, `ctz(x)` | Zero count for `u64`; 64 when `x` is zero |
| `mulhi(a, b)` | High half of a `u64` product |
| `trap()` | Abort. Doesn't return |
| `syscall(n, a, b, c, d, e, f)` | Raw Linux system call |
| `dczid()` | `DCZID_EL0`: the size of what `dc_zva` zeroes, and whether it's allowed |
| `dc_zva(p)` | Zero the aligned block that contains `p` (`dc zva`) |

## Programs

`lgec -o out a.lge b.lge ...` compiles all its inputs as one program. There are no modules:
every top-level name is visible everywhere, in any order. The entry point is
`fn main(args []str) int`, called by `rt_start` in `lib/std.lge`.
