#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
source tools/jihoo-env.sh
output="$PWD/target/jihoo-runtime-test"
mkdir -p "$output"
for optimization in 0 2; do
    name="$output/runtime-O$optimization"
    "$JIHOO_BIN" emit-obj --lib "-O$optimization" -mno-red-zone -mgeneral-regs-only \
        -I src/jihoo/runtime -I src/jihoo tools/jihoo-runtime-root.jh -o "$name.o"
    objdump -d "$name.o" > "$name.disassembly"
    if grep -Eq '\bsyscall\b|%[xyz]mm[0-9]' "$name.disassembly"; then
        echo 'Unexpected Linux syscall or vector register in kernel runtime object' >&2
        exit 1
    fi
    "$JIHOO_BIN" build "-O$optimization" tools/jihoo-runtime-test.jh "$name.o" -o "$name"
    "$name"
done
