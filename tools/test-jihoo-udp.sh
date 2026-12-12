#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
source tools/jihoo-env.sh
output="$PWD/target/jihoo-udp-test"
mkdir -p "$output"
for optimization in 0 2; do
    "$JIHOO_BIN" emit-obj --lib "-O$optimization" -mno-red-zone -mgeneral-regs-only \
        -I drivers/net/e1000 -I src/jihoo/runtime -I src/jihoo tools/jihoo-udp-root.jh -o "$output/udp.o"
    "${CC:-cc}" -Wall -Wextra -Werror tools/jihoo-udp-test.c tools/jihoo-network-platform.c "$output/udp.o" -o "$output/udp-test"
    "$output/udp-test"
done
