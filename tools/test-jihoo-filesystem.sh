#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
source tools/jihoo-env.sh
output="$PWD/target/jihoo-filesystem-test"
mkdir -p "$output"
for optimization in 0 2; do
    "$JIHOO_BIN" emit-obj --lib "-O$optimization" -mno-red-zone -mgeneral-regs-only \
        -I src/jihoo/runtime -I src/jihoo tools/jihoo-filesystem-root.jh -o "$output/fs.o"
    "${CC:-cc}" -Wall -Wextra -Werror tools/jihoo-filesystem-test.c "$output/fs.o" -o "$output/fs-test"
    "$output/fs-test"
done
