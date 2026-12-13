#!/usr/bin/env bash
# The existing linker script is an independent reference for the in-guest linker.
set -euo pipefail
cd "$(dirname "$0")/.."
source tools/jihoo-env.sh
output="$PWD/target/jihoo-kef-test"
programs=(init ls cat write rm ping wget edit verify rebuild)
KAGUYA_USER_OUTPUT="$output/reference" bash user/build-jihoo.sh "${programs[@]}"
mkdir -p "$output/lib"
cp "$output/reference/.jihoo/runtime.o" user/jihoo/kaguya.jh "$output/lib/"
for program in "${programs[@]}"; do
    JIHOO_LD="$output/no-external-linker" "$JIHOO_BIN" build --no-cache --target kaguya \
        "user/jihoo/$program.jh" "$output/lib/runtime.o" -o "$output/$program.kef"
    cmp "$output/reference/$program.kef" "$output/$program.kef"
done
"$JIHOO_BIN" build --target kaguya -I "$output/lib" examples/native.jh -o "$output/native.kef"
printf '%s\n' 'Jihoo KEF output matches ld.lld for all eight programs, verify.kef and rebuild.kef.'
