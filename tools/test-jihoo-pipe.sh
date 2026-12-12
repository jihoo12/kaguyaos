#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
source tools/jihoo-env.sh
output="$PWD/target/jihoo-pipe-test"
mkdir -p "$output"
for optimization in 0 2; do
    name="$output/pipe-O$optimization"
    "$JIHOO_BIN" build "-O$optimization" -mno-red-zone -mgeneral-regs-only \
        -I src/jihoo tools/jihoo-pipe-test.jh -o "$name"
    timeout 20 "$name"
done
