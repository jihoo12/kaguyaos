#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
source tools/jihoo-env.sh
mkdir -p target/system-menu
"$JIHOO_BIN" build -O2 -mno-red-zone -mgeneral-regs-only -I src/jihoo tools/system-menu/main.jh -o target/system-menu/BOOTX64.EFI
printf '%s\n' 'QEMU system menu EFI: target/system-menu/BOOTX64.EFI'
