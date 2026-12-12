#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
source tools/jihoo-env.sh
mkdir -p target/jihoo-tools
"$JIHOO_BIN" build -O2 -I src/jihoo tools/kef-tool/main.jh -o target/jihoo-tools/kef-tool
