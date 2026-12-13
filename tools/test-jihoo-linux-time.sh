#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
source tools/jihoo-env.sh
output="$PWD/target/jihoo-linux-time-test"
mkdir -p "$output"
# Resolve the kernel module's sibling imports against the host fixtures.
cp src/jihoo/standalone/linux_time.jh "$output/"
for optimization in 0 2; do
    "$JIHOO_BIN" build "-O$optimization" -mno-red-zone -mgeneral-regs-only \
        -I tools/linux-time -I "$output" tools/linux-time/test.jh -o "$output/time-test"
    "$output/time-test"
done
