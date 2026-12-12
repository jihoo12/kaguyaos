#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
source tools/jihoo-env.sh
output="$PWD/target/jihoo-pipe-owner-test"
mkdir -p "$output"
for optimization in 0 2; do
    "$JIHOO_BIN" emit-obj --lib "-O$optimization" -mno-red-zone -mgeneral-regs-only \
        -I src/jihoo/runtime -I src/jihoo tools/jihoo-pipe-owner-root.jh -o "$output/pipe.o"
    "${CC:-cc}" -pthread -Wall -Wextra -Werror tools/jihoo-pipe-owner-test.c "$output/pipe.o" -o "$output/pipe-test"
    "$output/pipe-test"
done
