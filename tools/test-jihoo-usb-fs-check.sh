#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
source tools/jihoo-env.sh
output="$PWD/target/jihoo-usb-fs-check-test"
mkdir -p "$output"
for optimization in 0 2; do
    "$JIHOO_BIN" build "-O$optimization" -mno-red-zone -mgeneral-regs-only \
        -I src/jihoo tools/jihoo-usb-fs-check-test.jh -o "$output/usb-fs-check-test"
    "$output/usb-fs-check-test" "$@"
done
