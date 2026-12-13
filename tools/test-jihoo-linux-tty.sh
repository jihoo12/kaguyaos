#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
source tools/jihoo-env.sh
output="$PWD/target/jihoo-linux-tty-test"
mkdir -p "$output"
# Resolve sibling modules against the simulated terminal and user memory fixture.
cp src/jihoo/standalone/linux_tty.jh "$output/"
for optimization in 0 2; do
    "$JIHOO_BIN" build "-O$optimization" -mno-red-zone -mgeneral-regs-only \
        -I "$output" -I tools/linux-tty -I tools/linux-time tools/linux-tty/test.jh -o "$output/tty-test"
    "$output/tty-test"
done
