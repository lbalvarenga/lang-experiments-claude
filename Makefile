CC = gcc
SRC = lib/std.lge $(sort $(shell find src -name '*.lge'))

all: build/lgec

build/seed: seed/seed.c
	@mkdir -p build
	$(CC) -O1 -g -Wall -Wextra -Wno-missing-field-initializers -o $@ $<

# stage1 is built by the seed, stage2 by stage1 and so on. The compiler has
# reached a fixed point when stage2 and stage3 are identical.
build/stage1: build/seed $(SRC)
	build/seed -o $@ $(SRC)

build/stage2: build/stage1
	build/stage1 -o $@ $(SRC)

build/stage3: build/stage2
	build/stage2 -o $@ $(SRC)

build/lgec: build/stage3
	cmp build/stage2 build/stage3
	cp build/stage3 $@

test: build/lgec
	python3 tests/layers.py
	python3 tests/run.py
	python3 tests/mutants.py
	python3 tests/fuzz.py 1000

bench: build/lgec
	python3 bench/run.py --markdown bench/results.md

vscode:
	@mkdir -p build
	python3 editors/vscode/package.py build/lge.vsix

clean:
	rm -rf build

.PHONY: all test bench vscode clean
