#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
source tools/jihoo-env.sh
mkdir -p target/usb-menu
"$JIHOO_BIN" build -O2 -mno-red-zone -mgeneral-regs-only -I src/jihoo tools/usb-menu/main.jh -o target/usb-menu/BOOTX64.EFI
printf '%s\n' 'USB boot menu EFI: target/usb-menu/BOOTX64.EFI'
