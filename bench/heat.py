#!/usr/bin/env python3
"""Where a program spends its instructions, by source line.

The LGE side comes from lgec -lines, and for a benchmark the C side from
gcc -O2 -g, so the two versions can be read next to each other. Costs are
Callgrind's: instructions, mispredicted branches and D1 misses.

usage: heat.py [--min PERCENT] benchmark [args...]
       heat.py [--min PERCENT] file.lge... [-- args...]
       heat.py --serve [--port N] [target...]

With --serve, a local page shows every benchmark, or the given target. Its
refresh button runs make first, so a change to src/ shows up without restarting.
"""
import argparse
import bisect
import http.server
import json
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
    events, costs = callgrind.profile([binary, *args])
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
    return {"total": total, "files": files}


def display(path):
    p = Path(path)
    try:
        return str(p.resolve().relative_to(ROOT))
    except ValueError:
        return path


def lge_side(sources, args, out):
    binary, lines = out / "lge", out / "lge.lines"
    run.sh([LGEC, "-lines", lines, "-o", binary, *sources])
    starts, places = [], []
    for row in lines.read_text().splitlines():
        addr, path, line = row.split(" ")
        starts.append(int(addr, 16))
        places.append(("(unknown)", 0) if path == "-" else (display(path), int(line)))

    def locate(addrs):
        return {a: places[i] if (i := bisect.bisect_right(starts, a) - 1) >= 0 else ("(unknown)", 0) for a in addrs}
    return attribute(binary, args, locate)


def gcc_side(source, args, out):
    binary = out / "gcc"
    run.sh(["gcc", "-O2", "-g", "-static", "-o", binary, source, "-lm"])

    def locate(addrs):
        p = subprocess.run(["addr2line", "-e", binary], input="".join(f"{a:x}\n" for a in addrs),
                           capture_output=True, text=True, check=True)
        found = {}
        for a, row in zip(addrs, p.stdout.splitlines()):
            path, _, line = row.split(" ")[0].rpartition(":")
            found[a] = (display(path), int(line)) if line.isdigit() and path != "??" else ("(libc)", 0)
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


def profile(target):
    name, sources, args, c_file = resolve(target)
    out = OUT / name
    out.mkdir(parents=True, exist_ok=True)
    sides = {"lge": lge_side(sources, args, out)}
    if c_file:
        sides["gcc -O2"] = gcc_side(c_file, args, out)
    texts = {}
    for side in sides.values():
        for path in side["files"]:
            p = ROOT / path
            if path not in texts and p.is_file():
                texts[path] = p.read_text().splitlines()
    return {"name": name, "args": args, "metrics": METRICS, "sides": sides, "sources": texts}


def report(data, least):
    sides = data["sides"]
    totals = ", ".join(f"{side} {s['total'][0]:,} instructions" for side, s in sides.items())
    print(f"{data['name']} {' '.join(data['args'])}: {totals}")
    for side, s in sides.items():
        total = s["total"]
        for path, lines in sorted(s["files"].items(), key=lambda kv: -sum(e["cost"][0] for e in kv[1].values())):
            share = sum(e["cost"][0] for e in lines.values()) * 100 / max(total[0], 1)
            if share < least:
                continue
            print(f"\n{side}: {path}  {share:.1f}%\n   instr  mispred  D1 miss")
            text = data["sources"].get(path, [])
            gap = False
            for n in range(0 if not text else 1, max(len(text), max(lines)) + 1):
                e = lines.get(n)
                if e and e["cost"][0] * 100 >= total[0] * least:
                    ir, bm, d1 = e["cost"]
                    pct = lambda x, t: f"{x * 100 / t:6.2f}%" if t and x else "       "
                    src = text[n - 1] if 0 < n <= len(text) else ""
                    print(f"{pct(ir, total[0])} {pct(bm, total[1])}  {pct(d1, total[2])} {n:5} {src}")
                    gap = True
                elif gap:
                    print("   ...")
                    gap = False


class Handler(http.server.BaseHTTPRequestHandler):
    targets = []
    cache = {}
    lock = threading.Lock()

    def reply(self, code, body, kind):
        data = body.encode() if isinstance(body, str) else body
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        url = urllib.parse.urlparse(self.path)
        query = urllib.parse.parse_qs(url.query)
        if url.path == "/":
            self.reply(200, (Path(__file__).parent / "heat.html").read_bytes(), "text/html; charset=utf-8")
        elif url.path == "/targets":
            self.reply(200, json.dumps(self.targets), "application/json")
        elif url.path == "/profile":
            target = query.get("t", [""])[0]
            if target not in self.targets:
                return self.reply(404, json.dumps({"error": "unknown target"}), "application/json")
            # One at a time: Callgrind is slow and builds share build/.
            with self.lock:
                try:
                    if "fresh" in query:
                        p = subprocess.run(["make", "-s", "build/lgec"], cwd=ROOT, capture_output=True, text=True)
                        if p.returncode:
                            raise SystemExit(f"make failed:\n{p.stdout}{p.stderr}")
                        self.cache.pop(target, None)
                    if target not in self.cache:
                        self.cache[target] = json.dumps(profile(target.split(" ")))
                except SystemExit as e:
                    return self.reply(500, json.dumps({"error": str(e)}), "application/json")
            self.reply(200, self.cache[target], "application/json")
        else:
            self.reply(404, "not found", "text/plain")

    def log_message(self, *args):
        pass


def main():
    p = argparse.ArgumentParser(usage=__doc__.split("usage: ")[1].split("\n\n")[0])
    p.add_argument("--min", type=float, default=0.5, help="hide lines below this percentage of instructions")
    p.add_argument("--serve", action="store_true")
    p.add_argument("--port", type=int, default=8765)
    p.add_argument("target", nargs=argparse.REMAINDER)
    a = p.parse_args()
    if a.serve:
        Handler.targets = [" ".join(a.target)] if a.target else sorted(run.SIM_ARGS)
        server = http.server.ThreadingHTTPServer(("127.0.0.1", a.port), Handler)
        print(f"http://127.0.0.1:{a.port}/")
        server.serve_forever()
    else:
        report(profile(a.target), a.min)


if __name__ == "__main__":
    main()
