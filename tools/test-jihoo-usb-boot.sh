#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
source tools/jihoo-env.sh
output=target/jihoo-usb-boot-test
mkdir -p "$output"
for optimization in 0 2; do
    name="$output/usb-boot-O$optimization"
    "$JIHOO_BIN" build "-O$optimization" -mno-red-zone -mgeneral-regs-only \
        -I src/jihoo tools/jihoo-usb-boot-test.jh -o "$name"
    "$name"
done
