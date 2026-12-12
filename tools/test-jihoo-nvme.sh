#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
source tools/jihoo-env.sh
output="$PWD/target/jihoo-nvme-test"
mkdir -p "$output"
for optimization in 0 2; do
    "$JIHOO_BIN" emit-obj --lib "-O$optimization" -mno-red-zone -mgeneral-regs-only \
        -I src/jihoo/runtime -I src/jihoo tools/jihoo-nvme-root.jh -o "$output/nvme.o"
    "${CC:-cc}" -Wall -Wextra -Werror tools/jihoo-nvme-test.c "$output/nvme.o" -o "$output/nvme-test"
    "$output/nvme-test"
done
