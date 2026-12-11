#!/usr/bin/env python3
"""Where a program spends its instructions, by source line.

Each side is one compiler: lgec, with -lines, or for a benchmark a C compiler
with -g. The versions are written in parallel, so they can be read next to
each other. Costs are Callgrind's: instructions, mispredicted branches and D1
misses, with the cache geometry run.py uses. Callgrind simulates, so a second
run gives the same numbers and there's nothing to average.

A side is given as
  lge [-check] [-no-fuse] [-few-regs] [-verify]   lgec, with options
  gcc-O2, gcc-best, clang-best                     a variant from run.py
  gcc FLAGS, clang FLAGS                           any optimization flags

usage: heat.py [--min PERCENT] [--vs SIDE]... benchmark [args...]
       heat.py [--min PERCENT] [--vs SIDE]... file.lge... [-- args...]
       heat.py --serve [--port N] [target...]

Without --vs, a benchmark is shown for lge and every variant in run.py. With
--serve, a local page shows every benchmark, or the given target, and sides can
be picked and added there. Its refresh button runs make first, so a change to
src/ shows up without restarting.
"""
import argparse
import bisect
import http.server
import json
import re
import shutil
import subprocess
import sys
import threading
import urllib.parse
from pathlib import Path

import callgrind
import run

ROOT = run.ROOT
LGEC = ROOT / "build/lgec"
LIB = [ROOT / "lib/std.lge", ROOT / "lib/float.lge"]
OUT = ROOT / "build/heat"
METRICS = ["instr", "mispredicts", "D1 misses"]
LGE_FLAGS = {"-check", "-no-fuse", "-few-regs", "-verify"}
# Flags that only change code generation. The page passes them on from the
# browser, so nothing that reads or writes other files, or loads plugins.
C_FLAG = re.compile(r"-(O[0-3sgz]?|g[0-3]?|m[a-z0-9-]+(=[a-z0-9.+-]+)?|f(no-)?([a-z0-9-]+)(=[a-z0-9.,-]+)?|std=[a-z0-9+]+)")
C_FLAG_UNSAFE = ("plugin", "pass-plugin", "profile", "auto-profile", "dump", "save", "record", "opt-record",
                 "crash", "debug-prefix", "file-prefix", "macro-prefix", "stack-usage", "callgraph", "coverage",
                 "embed", "lto", "diagnostics", "sanitize", "instrument", "xray", "modules", "plt")


class BadSide(ValueError):
    pass


def parse_side(spec):
    """Returns ("lge", lgec options, label) or ("c", compiler command, label)."""
    words = spec.split()
    if not words:
        raise BadSide("empty side")
    if words[0] == "lge":
        bad = [w for w in words[1:] if w not in LGE_FLAGS]
        if bad:
            raise BadSide(f"lge takes {', '.join(sorted(LGE_FLAGS))}, not {' '.join(bad)}")
        return "lge", words[1:], " ".join(words)
    if words[0] in run.VARIANTS and len(words) == 1 and run.VARIANTS[words[0]]:
        command = run.VARIANTS[words[0]]
        return "c", command, " ".join(command)
    if words[0] not in ("gcc", "clang"):
        raise BadSide(f"unknown side '{spec}'")
    if not shutil.which(words[0]):
        raise BadSide(f"{words[0]} isn't installed")
    for w in words[1:]:
        m = C_FLAG.fullmatch(w)
        if not m or m.group(4) and m.group(4).startswith(C_FLAG_UNSAFE) or w.startswith("-mllvm"):
            raise BadSide(f"flag {w} isn't allowed here")
    return "c", words, " ".join(words)


def default_sides(c_file):
    return ["lge", *(list(run.VARIANTS)[1:] if c_file else [])]


def metrics(events, row):
    get = lambda name: row[events.index(name)] if name in events else 0
    return [get("Ir"), get("Bcm") + get("Bim"), get("D1mr") + get("D1mw")]


def disassemble(binary):
    out = run.sh(["objdump", "-d", "--no-show-raw-insn", binary])
    asm = {}
    for line in out.splitlines():
        addr, sep, text = line.partition(":\t")
        if sep and addr.strip():
            asm[int(addr, 16)] = " ".join(text.split())
    return asm


def attribute(binary, args, locate):
    """Profiles binary and groups its costs by the (file, line) that locate() gives each address."""
    events, costs = callgrind.profile([binary, *args], caches=run.CACHES)
    asm, syms = disassemble(binary), callgrind.Symbols(binary)
    where = locate(sorted(costs))
    total = [0] * len(METRICS)
    files = {}
    for addr in sorted(costs):
        m = metrics(events, costs[addr])
        total = [a + b for a, b in zip(total, m)]
        path, line = where[addr]
        entry = files.setdefault(path, {}).setdefault(line, {"cost": [0] * len(METRICS), "asm": []})
        entry["cost"] = [a + b for a, b in zip(entry["cost"], m)]
        entry["asm"].append([f"{addr:x}", syms[addr], asm.get(addr, "?"), m])
    # Code without source, such as libc, is listed by function instead of by line.
    names = {}
    for path in [p for p in files if p.startswith("(")]:
        by_fn = {}
        for e in files[path].values():
            for row in e["asm"]:
                by_fn.setdefault(row[1], []).append(row)
        names[path] = list(by_fn)
        files[path] = {i + 1: {"cost": [sum(r[3][k] for r in rows) for k in range(len(METRICS))], "asm": rows}
                       for i, rows in enumerate(by_fn.values())}
    return {"total": total, "files": files, "names": names}


def display(path):
    p = Path(path)
    try:
        return str(p.resolve().relative_to(ROOT))
    except ValueError:
        return path


def lge_side(options, sources, args, out):
    binary, lines = out / "lge", out / "lge.lines"
    run.sh([LGEC, *options, "-lines", lines, "-o", binary, *sources])
    starts, places = [], []
    for row in lines.read_text().splitlines():
        addr, path, line = row.split(" ")
        starts.append(int(addr, 16))
        places.append(("(unknown)", 0) if path == "-" else (display(path), int(line)))

    def locate(addrs):
        return {a: places[i] if (i := bisect.bisect_right(starts, a) - 1) >= 0 else ("(unknown)", 0) for a in addrs}
    return attribute(binary, args, locate)


def c_side(command, source, args, out):
    binary = out / "c"
    obj = out / "c.o"
    run.sh([*command, "-g", "-c", "-o", obj, source])
    run.sh(["gcc", "-static", "-o", binary, obj, "-lm"])

    def locate(addrs):
        p = subprocess.run(["addr2line", "-e", binary], input="".join(f"{a:x}\n" for a in addrs),
                           capture_output=True, text=True, check=True)
        found, real = {}, {}
        for a, row in zip(addrs, p.stdout.splitlines()):
            path, _, line = row.split(" ")[0].rpartition(":")
            # libc only names its object files. In a real source file, line 0 or ?
            # is code the compiler couldn't pin to one line.
            if path not in real:
                real[path] = Path(path).is_file()
            found[a] = (display(path), int(line) if line.isdigit() else 0) if real[path] else ("(libc)", 0)
        return found
    return attribute(binary, args, locate)


def resolve(target):
    """A benchmark name, or .lge files followed by -- and arguments. Returns name, sources, args, C file."""
    if target and (run.PROGRAMS / f"{target[0]}.lge").exists():
        name = target[0]
        args = target[1:] or [run.SIM_ARGS.get(name, "")]
        return name, [*LIB, run.PROGRAMS / f"{name}.lge"], [a for a in args if a], run.PROGRAMS / f"{name}.c"
    split = target.index("--") if "--" in target else len(target)
    files = [Path(f).resolve() for f in target[:split]]
    if not files:
        sys.exit(__doc__)
    sources = [*[l for l in LIB if l not in files], *files]
    return files[-1].stem, sources, target[split + 1:], None


def profile(target, sides=None):
    name, sources, args, c_file = resolve(target)
    found = {}
    for spec in sides or default_sides(c_file):
        kind, command, label = parse_side(spec)
        out = OUT / name / "sides" / re.sub(r"[^\w.=-]+", "_", label)
        out.mkdir(parents=True, exist_ok=True)
        if kind == "lge":
            found[label] = lge_side(command, sources, args, out)
        elif c_file:
            found[label] = c_side(command, c_file, args, out)
        else:
            raise BadSide("C compilers only apply to benchmarks, which have a C version")
    texts = {}
    for side in found.values():
        for path in side["files"]:
            p = ROOT / path
            if path not in texts and p.is_file():
                texts[path] = p.read_text().splitlines()
    return {"name": name, "args": args, "metrics": METRICS, "sides": found, "sources": texts}


def rare(total):
    """Metrics below one event per thousand instructions, where libc's startup dominates."""
    return [k > 0 and x * 1000 < total[0] for k, x in enumerate(total)]


def report(data, least):
    sides = data["sides"]
    totals = ", ".join(f"{side} {s['total'][0]:,} instructions" for side, s in sides.items())
    print(f"{data['name']} {' '.join(data['args'])}: {totals}")
    for side, s in sides.items():
        total = s["total"]
        hidden = rare(total)
        if any(hidden):
            print(f"\n{side}: " + ", ".join(f"{total[k]:,} {METRICS[k]}" for k in range(len(METRICS)) if hidden[k])
                  + " in total, too rare for percentages")
        for path, lines in sorted(s["files"].items(), key=lambda kv: -sum(e["cost"][0] for e in kv[1].values())):
            share = sum(e["cost"][0] for e in lines.values()) * 100 / max(total[0], 1)
            if share < least:
                continue
            print(f"\n{side}: {path}  {share:.1f}%\n   instr  mispred  D1 miss")
            text = s["names"].get(path) or data["sources"].get(path, [])
            gap = False
            for n in range(0, max(len(text), max(lines)) + 1):
                e = lines.get(n)
                if e and e["cost"][0] * 100 >= total[0] * least:
                    pct = lambda k: f"{e['cost'][k] * 100 / total[k]:6.2f}%" if total[k] and e["cost"][k] and not hidden[k] else "       "
                    src = text[n - 1] if 0 < n <= len(text) else "(no line)"
                    print(f"{pct(0)} {pct(1)}  {pct(2)} {n or '':5} {src}")
                    gap = True
                elif gap:
                    print("   ...")
                    gap = False


class Handler(http.server.BaseHTTPRequestHandler):
    targets = []
    hosts = set()
    cache = {}
    lock = threading.Lock()

    def reply(self, code, body, kind="application/json"):
        data = body.encode() if isinstance(body, str) else body
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def fail(self, code, message):
        self.reply(code, json.dumps({"error": message}))

    def do_GET(self):
        # Any page the browser has open can send requests here. Other origins
        # can't add a header without a preflight, which this server never
        # answers, and the Host check stops DNS rebinding.
        if self.headers.get("Host") not in self.hosts:
            return self.fail(403, "unexpected Host")
        url = urllib.parse.urlparse(self.path)
        query = {k: v[0] for k, v in urllib.parse.parse_qs(url.query).items()}
        if url.path == "/":
            return self.reply(200, (Path(__file__).parent / "heat.html").read_bytes(), "text/html; charset=utf-8")
        if self.headers.get("X-Heat") != "1":
            return self.fail(403, "missing X-Heat header")
        if url.path == "/config":
            known = {k: " ".join(v) for k, v in run.VARIANTS.items() if v}
            return self.reply(200, json.dumps({"targets": self.targets, "sides": {"lge": "lge", **known},
                                               "lge_flags": sorted(LGE_FLAGS)}))
        if url.path != "/profile":
            return self.fail(404, "not found")
        target, side, args = query.get("t", ""), query.get("s", "lge"), query.get("a", "").split()
        if target not in self.targets:
            return self.fail(404, "unknown target")
        if not all(a.isdigit() for a in args):
            return self.fail(400, "arguments have to be numbers")
        key = (target, " ".join(args), side)
        # One at a time: Callgrind is slow and builds share build/.
        with self.lock:
            try:
                if "fresh" in query:
                    p = subprocess.run(["make", "-s", "build/lgec"], cwd=ROOT, capture_output=True, text=True)
                    if p.returncode:
                        raise SystemExit(f"make failed:\n{p.stdout}{p.stderr}")
                    # make only changes lgec, so the C sides stay cached.
                    for k in [k for k in self.cache if k[0] == target and k[2].split()[0] == "lge"]:
                        del self.cache[k]
                if key not in self.cache:
                    self.cache[key] = json.dumps(profile([*target.split(" "), *args], [side]))
            except BadSide as e:
                return self.fail(400, str(e))
            except SystemExit as e:
                return self.fail(500, str(e))
            except Exception as e:
                return self.fail(500, f"{type(e).__name__}: {e}")
        self.reply(200, self.cache[key])

    def log_message(self, *args):
        pass


def main():
    p = argparse.ArgumentParser(usage=__doc__.split("usage: ")[1].split("\n\n")[0])
    p.add_argument("--min", type=float, default=0.5, help="hide lines below this percentage of instructions")
    p.add_argument("--vs", action="append", metavar="SIDE", help="a side to show; repeat for more")
    p.add_argument("--serve", action="store_true")
    p.add_argument("--port", type=int, default=8765)
    p.add_argument("target", nargs=argparse.REMAINDER)
    a = p.parse_args()
    if a.serve:
        Handler.targets = [" ".join(a.target)] if a.target else sorted(run.SIM_ARGS)
        Handler.hosts = {f"127.0.0.1:{a.port}", f"localhost:{a.port}"}
        server = http.server.ThreadingHTTPServer(("127.0.0.1", a.port), Handler)
        print(f"http://127.0.0.1:{a.port}/")
        server.serve_forever()
    else:
        try:
            report(profile(a.target, a.vs), a.min)
        except BadSide as e:
            sys.exit(f"heat.py: {e}")


if __name__ == "__main__":
    main()
