#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
source tools/jihoo-env.sh

output="$PWD/target/jihoo-ramfs-test"
mkdir -p "$output"
for optimization in 0 2; do
    "$JIHOO_BIN" build "-O$optimization" -mno-red-zone -mgeneral-regs-only \
        -I src/jihoo tools/ramfs-test.jh -o "$output/ramfs-test"
    "$output/ramfs-test"
done
