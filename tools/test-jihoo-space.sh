#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
source tools/jihoo-env.sh
output="$PWD/target/jihoo-space-test"
mkdir -p "$output"
for optimization in 0 2; do
    "$JIHOO_BIN" emit-obj --lib "-O$optimization" -mno-red-zone -mgeneral-regs-only \
        -I src/jihoo/runtime -I src/jihoo tools/jihoo-space-root.jh -o "$output/space.o"
    "${CC:-cc}" -Wall -Wextra -Werror tools/jihoo-space-test.c "$output/space.o" -o "$output/space-test"
    "$output/space-test"
done
