#!/usr/bin/env python3
"""Differential fuzzer: random programs, written out in LGE and in C, must print the same.

usage: fuzz.py [count] [first-seed]
Set LGEC to test a compiler other than build/lgec.
"""
import os
import random
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LGEC = ROOT / os.environ.get("LGEC", "build/lgec")
OUT = ROOT / "build" / "fuzz"
INTS = ["i8", "u8", "i16", "u16", "i32", "u32", "i64", "u64"]
SIZE = 16  # of every array, so that "& 15" is a safe index

C_PRELUDE = """
#include <stdint.h>
#include <stdio.h>
typedef int8_t i8; typedef uint8_t u8; typedef int16_t i16; typedef uint16_t u16;
typedef int32_t i32; typedef uint32_t u32; typedef int64_t i64; typedef uint64_t u64;
#define OPS(T, U, BITS) \\
  static T div_##T(T a, T b) { return b == 0 ? 0 : (T)-1 < 0 && b == (T)-1 ? (T)(0 - (U)a) : (T)(a / b); } \\
  static T rem_##T(T a, T b) { return b == 0 ? a : (T)-1 < 0 && b == (T)-1 ? 0 : (T)(a % b); } \\
  static T shl_##T(T a, u64 n) { return (T)((U)a << (n & (BITS - 1))); } \\
  static T shr_##T(T a, u64 n) { return (T)(a >> (n & (BITS - 1))); }
OPS(i8, u32, 32) OPS(u8, u32, 32) OPS(i16, u32, 32) OPS(u16, u32, 32)
OPS(i32, u32, 32) OPS(u32, u32, 32) OPS(i64, u64, 64) OPS(u64, u64, 64)
"""


class Gen:
    def __init__(self, seed):
        self.r = random.Random(seed)
        self.names = 0
        self.funcs = []
        self.lge, self.c = [], []

    def fresh(self, prefix):
        self.names += 1
        return f"{prefix}{self.names}"

    def const(self, t):
        bits = int(t[1:])
        lo, hi = (-(1 << bits - 1), (1 << bits - 1) - 1) if t[0] == "i" else (0, (1 << bits) - 1)
        pick = self.r.random()
        if pick < 0.5:
            v = self.r.randint(max(lo, -8), min(hi, 20))
        elif pick < 0.7:
            v = self.r.choice([lo, hi, lo + 1, hi - 1])
        elif pick < 0.85:
            v = min(hi, max(lo, (1 << self.r.randrange(bits)) + self.r.randint(-1, 1)))
        else:
            v = self.r.randint(lo, hi)
        if t in ("i64", "i32") and v == lo:
            v += 1
        return f"({v} as {t})", f"(({t}){v}{'ull' if t == 'u64' else 'll'})"

    def leaf(self, t, env):
        vs = [v for v, vt in env if vt == t]
        k = self.r.random()
        if vs and k < 0.65:
            v = self.r.choice(vs)
            return v, v
        if k < 0.8:
            i = self.r.choice([str(self.r.randrange(SIZE))] + [f"({v} & 15)" for v, vt in env if vt == "i64"])
            if self.r.random() < 0.5:
                return f"g_{t}[{i}]", f"g_{t}[{i}]"
            f = self.r.choice("pq")
            return f"{f}.f_{t}", f"{f}->f_{t}"
        return self.const(t)

    def expr(self, t, env, depth):
        if depth == 0 or self.r.random() < 0.15:
            return self.leaf(t, env)
        k = self.r.random()
        if k < 0.6:
            a, ca = self.expr(t, env, depth - 1)
            b, cb = self.expr(t, env, depth - 1)
            if self.r.random() < 0.35:
                b, cb = self.const(t)
            op = self.r.choice(["+", "-", "*", "&", "|", "^", "+", "-", "/", "%", "<<", ">>"])
            fn = {"/": "div", "%": "rem", "<<": "shl", ">>": "shr"}.get(op)
            if fn:
                return f"({a} {op} {b})", f"{fn}_{t}({ca}, {'(u64)' if fn in ('shl', 'shr') else ''}{cb})"
            u = "u64" if t[1:] == "64" else "u32"
            return f"({a} {op} {b})", f"(({t})(({u}){ca} {op} ({u}){cb}))"
        if k < 0.7:
            a, ca = self.expr(t, env, depth - 1)
            op = self.r.choice("-~")
            return f"({op}{a})", f"(({t})({op}(u64){ca}))"
        if k < 0.9:
            s = self.r.choice(INTS)
            a, ca = self.expr(s, env, depth - 1)
            return f"({a} as {t})", f"(({t}){ca})"
        return self.leaf(t, env)

    # Calls have side effects and C doesn't order them against their siblings,
    # so a call is always a whole initializer.
    def call(self, env):
        name, t, params = self.r.choice(self.funcs)
        args = [self.expr(p, env, 2) for p in params]
        return t, f"{name}(p, q, {', '.join(a for a, _ in args)})", f"{name}(p, q, {', '.join(c for _, c in args)})"

    def cond(self, env, depth):
        k = self.r.random()
        if depth and k < 0.3:
            a, ca = self.cond(env, depth - 1)
            b, cb = self.cond(env, depth - 1)
            op = self.r.choice(["&&", "||"])
            return f"({a} {op} {b})", f"({ca} {op} {cb})"
        if depth and k < 0.4:
            a, ca = self.cond(env, depth - 1)
            return f"!{a}", f"!{ca}"
        t = self.r.choice(INTS)
        a, ca = self.expr(t, env, depth)
        b, cb = self.expr(t, env, depth) if self.r.random() < 0.5 else self.const(t)
        op = self.r.choice(["==", "!=", "<", "<=", ">", ">="])
        return f"({a} {op} {b})", f"({ca} {op} {cb})"

    def put(self, pad, l, c=None):
        self.lge.append(pad + l)
        self.c.append(pad + (c if c is not None else l + ";"))

    def block(self, env, depth, pad, loops, writable):
        env = list(env)
        writable = list(writable)
        for _ in range(self.r.randint(2, 5)):
            k = self.r.random()
            if k < 0.25:
                v = self.fresh("v")
                if self.funcs and self.r.random() < 0.3:
                    t, e, ce = self.call(env)
                else:
                    t = self.r.choice(INTS)
                    e, ce = self.expr(t, env, 3)
                self.put(pad, f"var {v} {t} = {e}", f"{t} {v} = {ce};")
                env.append((v, t))
                writable.append((v, t))
            elif k < 0.5 and writable:
                v, t = self.r.choice(writable)
                e, ce = self.expr(t, env, 3)
                self.put(pad, f"{v} = {e}", f"{v} = {ce};")
            elif k < 0.7:
                t = self.r.choice(INTS)
                e, ce = self.expr(t, env, 2)
                if self.r.random() < 0.5:
                    i, ci = self.expr("i64", env, 1)
                    arr = self.r.choice([f"g_{t}", f"l_{t}"]) if t in ("i64", "u8", "i32") else f"g_{t}"
                    self.put(pad, f"{arr}[{i} & 15] = {e}", f"{arr}[{ci} & 15] = {ce};")
                else:
                    f = self.r.choice("pq")
                    self.put(pad, f"{f}.f_{t} = {e}", f"{f}->f_{t} = {ce};")
            elif k < 0.85 and depth:
                c, cc = self.cond(env, 1)
                self.put(pad, f"if {c} {{", f"if ({cc}) {{")
                self.block(env, depth - 1, pad + "  ", loops, writable)
                if self.r.random() < 0.5:
                    self.put(pad, "} else {", "} else {")
                    self.block(env, depth - 1, pad + "  ", loops, writable)
                self.put(pad, "}", "}")
            elif depth and loops < 2:
                i = self.fresh("k")
                n = self.r.randint(1, 12)
                step = self.r.choice([1, 1, 2, 3])
                self.put(pad, f"for {i} := 0; {i} < {n}; {i} += {step} {{", f"for (i64 {i} = 0; {i} < {n}; {i} += {step}) {{")
                self.block(env + [(i, "i64")], depth - 1, pad + "  ", loops + 1, writable)
                if self.r.random() < 0.3:
                    c, cc = self.cond(env, 1)
                    w = self.r.choice(["break", "continue"])
                    self.put(pad + "  ", f"if {c} {{ {w} }}", f"if ({cc}) {{ {w}; }}")
                self.put(pad, "}", "}")
            elif depth:
                e, ce = self.expr("i64", env, 2)
                self.put(pad, f"switch {e} & 7 {{", f"switch ({ce} & 7) {{")
                for j in self.r.sample(range(8), self.r.randint(1, 7)):
                    self.put(pad, f"case {j}:", f"case {j}: {{")
                    self.block(env, 0, pad + "  ", 2, writable)
                    self.c.append(pad + "} break;")
                self.put(pad, "}", "}")

    def function(self):
        name = self.fresh("fn")
        t = self.r.choice(INTS)
        params = [self.r.choice(INTS) for _ in range(self.r.randint(1, 5))]
        env = [(self.fresh("a"), p) for p in params]
        self.put("", f"fn {name}(p *S, q *S, {', '.join(f'{v} {p}' for v, p in env)}) {t} {{",
                 f"static {t} {name}(S *p, S *q, {', '.join(f'{p} {v}' for v, p in env)}) {{")
        for lt in ("i64", "u8", "i32"):
            self.put("  ", f"var l_{lt} [{SIZE}]{lt}", f"{lt} l_{lt}[{SIZE}] = {{0}};")
        self.block(env, 3, "  ", 0, env)
        e, ce = self.expr(t, env, 3)
        i = self.r.randrange(SIZE)
        self.put("  ", f"return {e} + (l_i64[{i}] + l_u8[{i}] as i64 + l_i32[{i}] as i64) as {t}",
                 f"return (u64){ce} + (u64)(l_i64[{i}] + (u64)l_u8[{i}] + (u64)l_i32[{i}]);")
        self.put("", "}", "}")
        self.funcs.append((name, t, params))

    # ---- Loops over arrays, the kind that get vectorized ----

    def kernel_expr(self, t, idx, depth):
        k = self.r.random()
        if depth == 0 or k < 0.3:
            k = self.r.random()
            if k < 0.6:
                a = self.r.choice("AB")
                i = self.index(idx)
                return f"{a}_{t}[{i}]", f"{a}_{t}[{i}]"
            if k < 0.8:
                return f"x_{t}", f"x_{t}"
            if t == "f64":
                v = self.r.randint(-3, 5)
                return f"({v}.0)", f"({v}.0)"
            v = self.r.randint(0, 100)
            return f"({v} as {t})", f"(({t}){v})"
        a, ca = self.kernel_expr(t, idx, depth - 1)
        b, cb = self.kernel_expr(t, idx, depth - 1)
        if t == "f64":
            op = self.r.choice("+-*") if depth < 2 else self.r.choice("+-")
            return f"({a} {op} {b})", f"({ca} {op} {cb})"
        op = self.r.choice(["+", "-", "*", "&", "|", "^", "<<", ">>"])
        if op in ("<<", ">>"):
            n = self.r.randrange(int(t[1:]))
            return f"({a} {op} {n})", f"{'shl' if op == '<<' else 'shr'}_{t}({ca}, {n})"
        u = "u64" if t[1:] == "64" else "u32"
        return f"({a} {op} {b})", f"(({t})(({u}){ca} {op} ({u}){cb}))"

    def index(self, idx):
        c = self.r.choice([0, 0, 0, 0, 1, 2, 16, -1, -3])
        return f"{idx} + {c + 8}"

    def kernel(self):
        t = self.r.choice(INTS + ["f64", "f64", "i32", "u8"])
        name = self.fresh("loop")
        self.put("", f"fn {name}(lo i64, hi i64, x_{t} {t}) {t} {{", f"static {t} {name}(i64 lo, i64 hi, {t} x_{t}) {{")
        self.put("  ", f"sum := {'0.0' if t == 'f64' else f'3 as {t}'}", f"{t} sum = {0 if t == 'f64' else 3};")
        nest = self.r.random() < 0.4
        cmp = self.r.choice(["<", "<", "<="])
        self.put("  ", f"i := lo", "i64 i = lo;")
        self.put("  ", f"for ; i {cmp} hi; i++ {{", f"for (; i {cmp} hi; i++) {{")
        if nest:
            rows = self.r.randint(1, 9)
            self.put("    ", f"acc := x_{t}", f"{t} acc = x_{t};")
            self.put("    ", f"for k := 0; k < {rows}; k++ {{", f"for (i64 k = 0; k < {rows}; k++) {{")
            a, b = self.r.choice([("M_{t}[k][i]", "M_{t}[k][i]"), ("B_{t}[k]", "M_{t}[k][i]"), ("M_{t}[k][i]", "A_{t}[i + 8]")])
            op = self.r.choice("+-") if t == "f64" else self.r.choice("+-^")
            a, b = a.format(t=t), b.format(t=t)
            if t == "f64":
                self.put("      ", f"acc = acc {op} {a} * {b}", f"acc = acc {op} {a} * {b};")
            else:
                u = "u64" if t[1:] == "64" else "u32"
                self.put("      ", f"acc = acc {op} {a} * {b}", f"acc = ({t})(({u})acc {op} ({u}){a} * ({u}){b});")
            self.put("    ", "}", "}")
            self.put("    ", f"C_{t}[i + 8] = acc", f"C_{t}[i + 8] = acc;")
        for _ in range(self.r.randint(0 if nest else 1, 2)):
            e, ce = self.kernel_expr(t, "i", 2)
            dst = self.r.choice("ABCC")
            i = self.index("i")
            self.put("    ", f"{dst}_{t}[{i}] = {e}", f"{dst}_{t}[{i}] = {ce};")
        if self.r.random() < 0.5:
            e, ce = self.kernel_expr(t, "i", 1)
            self.put("    ", f"sum += {e}", f"sum = sum + {ce};" if t == "f64" else f"sum = ({t})((u64)sum + (u64){ce});")
        self.put("  ", "}", "}")
        if t == "f64":
            self.put("  ", "return sum + i as f64", "return sum + (double)i;")
        else:
            self.put("  ", f"return sum + i as {t}", f"return (u64)sum + (u64)i;")
        self.put("", "}", "}")
        return name, t

    def kernels(self):
        types = INTS + ["f64"]
        for t in types:
            c = "double" if t == "f64" else t
            for a in "ABC":
                self.put("", f"var {a}_{t} [128]{t}", f"{c} {a}_{t}[128];")
            self.put("", f"var M_{t} [10][128]{t}", f"{c} M_{t}[10][128];")
        ks = [self.kernel() for _ in range(6)]
        self.put("", "fn main(args []str) int {", "int main(void) {")
        self.put("  ", "h := 7 as u64", "u64 h = 7;")
        self.put("  ", "n := args.len - 1", "i64 n = 0;")
        for name, t in ks:
            u = (lambda e: f"bits({e})") if t == "f64" else (lambda e: f"{e} as u64")
            cu = (lambda e: f"as_bits({e})") if t == "f64" else (lambda e: f"(u64){e}")
            for hi in self.r.sample(range(0, 100), 3) + [self.r.randint(0, 9)]:
                # Small integers keep every float operation exact, so fused
                # and separate rounding agree.
                self.put("  ", "for i := 0; i < 128; i++ {", "for (i64 i = 0; i < 128; i++) {")
                for j, a in enumerate("ABC"):
                    e = f"i * {j * 2 + 3} % 17 - 6"
                    self.put("    ", f"{a}_{t}[i] = ({e}) as {t}", f"{a}_{t}[i] = ({e});")
                self.put("    ", f"for j := 0; j < 10; j++ {{ M_{t}[j][i] = (i * j % 13) as {t} }}",
                         f"for (i64 j = 0; j < 10; j++) M_{t}[j][i] = i * j % 13;")
                self.put("  ", "}", "}")
                x = f"{self.r.randint(0, 9)}" + (".0" if t == "f64" else "")
                lo = self.r.choice([0, 0, 0, 1, 3, 50])
                dyn = "" if self.r.random() < 0.5 else " + n"
                call = f"{name}({lo}, {hi}{dyn}, {x})"
                self.put("  ", f"h = h * 31 + {u(call)}", f"h = h * 31 + {cu(call)};")
                self.put("  ", "for i := 0; i < 128; i++ {", "for (i64 i = 0; i < 128; i++) {")
                for a in "ABC":
                    self.put("    ", f"h = h * 31 + {u(f'{a}_{t}[i]')}", f"h = h * 31 + {cu(f'{a}_{t}[i]')};")
                self.put("  ", "}", "}")
                self.put("  ", 'print_hex(h, 16)\n  print("\\n")', 'printf("%016llx\\n", (unsigned long long)h);')
        self.put("  ", "return 0", "return 0;")
        self.put("", "}", "}")
        prelude = C_PRELUDE + "typedef double f64;\nstatic u64 as_bits(double d) { union { double d; u64 u; } x = {d}; return x.u; }\n"
        return "\n".join(self.lge) + "\n", prelude + "\n".join(self.c) + "\n"

    def program(self):
        if self.r.random() < 0.5:
            return self.kernels()
        for t in INTS:
            self.put("", f"var g_{t} [{SIZE}]{t}", f"{t} g_{t}[{SIZE}];")
        fields = INTS[:]
        self.r.shuffle(fields)
        self.put("", "struct S {", "typedef struct {")
        for t in fields:
            self.put("  ", f"f_{t} {t}", f"{t} f_{t};")
        self.put("", "}", "} S;")
        for _ in range(self.r.randint(2, 5)):
            self.function()
        self.put("", "fn main(args []str) int {", "int main(void) {")
        self.put("  ", "var s S", "S s = {0};")
        self.put("  ", "var t S", "S t = {0};")
        for name, t, params in self.funcs:
            for _ in range(3):
                args = [self.const(p) for p in params]
                second = self.r.choice("st")
                self.put("  ", f"print_hex({name}(&s, &{second}, {', '.join(a for a, _ in args)}) as u64, 16)",
                         f"printf(\"%016llx\", (unsigned long long)(u64){name}(&s, &{second}, {', '.join(c for _, c in args)}));")
        self.put("  ", "h := 0 as u64", "u64 h = 0;")
        self.put("  ", f"for i := 0; i < {SIZE}; i++ {{", f"for (int i = 0; i < {SIZE}; i++) {{")
        for t in INTS:
            self.put("    ", f"h = h * 31 + g_{t}[i] as u64", f"h = h * 31 + (u64)g_{t}[i];")
        self.put("  ", "}", "}")
        for t in INTS:
            self.put("  ", f"h = h * 31 + s.f_{t} as u64 * 3 + t.f_{t} as u64", f"h = h * 31 + (u64)s.f_{t} * 3 + (u64)t.f_{t};")
        self.put("  ", 'print_hex(h, 16)', 'printf("%016llx", (unsigned long long)h);')
        self.put("  ", "return 0", "return 0;")
        self.put("", "}", "}")
        return "\n".join(self.lge) + "\n", C_PRELUDE + "\n".join(self.c) + "\n"


def run(cmd):
    try:
        p = subprocess.run([str(c) for c in cmd], capture_output=True, timeout=20)
        return p.returncode, p.stdout, p.stderr
    except subprocess.TimeoutExpired:
        return -99, b"", b"timeout"


def check(seed):
    lge, c = Gen(seed).program()
    base = OUT / str(seed)
    lf, cf = base.with_suffix(".lge"), base.with_suffix(".c")
    lf.write_text(lge)
    cf.write_text(c)
    cbin, lbin = base.with_suffix(".cbin"), base.with_suffix(".lbin")
    files = [cf, lf, cbin, lbin]
    code, _, err = run(["gcc", "-w", "-O1", "-fwrapv", "-fno-strict-aliasing", "-ffp-contract=off", "-o", cbin, cf])
    if code:
        return seed, "gcc: " + err.decode()[:300]
    want = run([cbin])
    result = None
    for flags in (["-verify", "-no-fuse"], ["-verify", "-no-fuse", "-few-regs"], ["-verify", "-no-fuse", "-check"]):
        code, out, err = run([LGEC, *flags, "-o", lbin, ROOT / "lib/std.lge", lf])
        if code:
            result = f"lgec {flags}: exit {code} {err.decode()[-300:]}"
            break
        got = run([lbin])
        if got[:2] != want[:2]:
            result = f"{flags}: output differs (exit {got[0]} vs {want[0]})"
            break
    if result is None:
        for f in files:
            f.unlink(missing_ok=True)
    return seed, result


def main():
    count = int(sys.argv[1]) if len(sys.argv) > 1 else 200
    first = int(sys.argv[2]) if len(sys.argv) > 2 else 1
    OUT.mkdir(parents=True, exist_ok=True)
    bad = []
    with ThreadPoolExecutor(8) as pool:
        for seed, problem in pool.map(check, range(first, first + count)):
            if problem:
                bad.append(seed)
                if len(bad) <= 10:
                    print(f"seed {seed}: {problem}")
    print(f"{count - len(bad)}/{count} programs agree with GCC")
    sys.exit(bool(bad))


main()
