#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
source tools/jihoo-env.sh
output="$PWD/target/jihoo-linux-net-test"
mkdir -p "$output"
for optimization in 0 2; do
    "$JIHOO_BIN" build "-O$optimization" -mno-red-zone -mgeneral-regs-only \
        -I tools/linux-net -I tools/linux-fs-fixture -I src/jihoo/standalone -I src/jihoo \
        tools/linux-net/test.jh -o "$output/net-test"
    "$output/net-test"
done
