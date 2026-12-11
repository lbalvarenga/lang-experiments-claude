#!/usr/bin/env python3
"""Checks the structure of src/, which the language can't yet do itself.

Directories are layers: code may use functions, variables and constants from its
own layer or from one listed before it. Struct types are exempt, since records
point at each other across layers. The verifier looks at everything and can be
called from anywhere. File names have to be unique, whatever their directory.
"""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent / "src"
LAYERS = ["support", "syntax", "types", "ir", "lower", "opt",
          "codegen/select", "codegen/regalloc", "codegen/emit", "verify", "."]
ANYONE_MAY_CALL = {"verify", "verify_func"}

problems = []
declared = {}   # name -> layer
bodies = []     # file, layer, function text


def clean(text):
    return re.sub(r'//.*|"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])\'', " ", text)


seen = {}
for path in sorted(ROOT.rglob("*.lge")):
    layer = str(path.parent.relative_to(ROOT))
    name = path.relative_to(ROOT)
    if layer not in LAYERS:
        problems.append(f"{name}: directory isn't a known layer")
        continue
    if not re.fullmatch(r"[a-z][a-z0-9_]*", path.stem):
        problems.append(f"{name}: file names are lower_snake_case")
    if path.name in seen:
        problems.append(f"{name}: same file name as {seen[path.name]}")
    seen[path.name] = name
    text = clean(path.read_text())
    if not path.read_text().startswith("//"):
        problems.append(f"{name}: doesn't start by saying what it's for")
    for n in re.findall(r"^(?:fn|var|const) (\w+)", text, re.M):
        declared[n] = layer
    for body in re.findall(r"^enum \{(.*?)\}", text, re.M | re.S):
        for item in body.split(","):
            if item.strip():
                declared[item.split()[0]] = layer
    for body in re.findall(r"^fn .*?(?:^\}|\}$)", text, re.M | re.S):
        bodies.append((name, layer, body))
    for line in re.findall(r"^const .*", text, re.M):
        bodies.append((name, layer, line))

for name, layer, body in bodies:
    title = re.match(r"\w+ (\w+)", body)[1]
    signature = body.split("{", 1)[0]
    local = set(re.findall(r"\b(\w+)\s*:=", body)) | set(re.findall(r"\bvar (\w+)", body))
    local |= set(re.findall(r"[(,]\s*(\w+) ", signature))
    for m in re.finditer(r"(?<![.\w])([A-Za-z_]\w*)(\()?", body):
        used = m[1]
        if used not in declared or used in ANYONE_MAY_CALL or used in local and not m[2]:
            continue
        if LAYERS.index(declared[used]) > LAYERS.index(layer):
            problems.append(f"{name}: {title} uses {used} from {declared[used]}, a later layer")

for p in sorted(set(problems)):
    print(p)
print(f"{len(seen)} files in {len(LAYERS)} layers, {len(set(problems))} problems")
sys.exit(bool(problems))
