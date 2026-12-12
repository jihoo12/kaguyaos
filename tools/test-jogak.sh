#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
source tools/jihoo-env.sh

dir="$(mktemp -d)"
trap 'rm -rf -- "$dir"' EXIT
export JOGAK_PROFILE="$dir/profile with spaces"
./jogak list > "$dir/catalog"
for provider in e1000 none virtio-gpu gop; do
    grep -Fq "  $provider  " "$dir/catalog"
done

check_plan() {
    local net="$1" display="$2"
    printf 'net=%s\ndisplay=%s\n' "$net" "$display" > "$dir/expected"
    ./jogak resolve > "$dir/actual"
    cmp "$dir/actual" "$dir/expected"

    # Verify which modules the compiler actually sees, including transitive imports.
    local flags=(-I "drivers/net/$net" -I "drivers/display/$display" -I src/jihoo/runtime -I src/jihoo)
    "$JIHOO_BIN" deps "${flags[@]}" src/jihoo/standalone/nvme_shell.jh > "$dir/deps"
    grep -Fq "/drivers/net/$net/net_link.jh" "$dir/deps"
    grep -Fq "/drivers/display/$display/scanout.jh" "$dir/deps"
    if grep -F '/drivers/' "$dir/deps" | grep -Fv -e "/drivers/net/$net/" -e "/drivers/display/$display/"; then
        echo "Unexpected provider imported" >&2
        exit 1
    fi
    "$JIHOO_BIN" check "${flags[@]}" src/jihoo/standalone/nvme_shell.jh
}

check_plan e1000 virtio-gpu
[[ ! -e "$JOGAK_PROFILE" ]]
./jogak why net | grep -F 'Built-in default'
./jogak prefer net none
check_plan none virtio-gpu
./jogak prefer display gop
check_plan none gop
./jogak why display | grep -F 'drivers/display/gop'
./jogak independence | grep -F 'Linux providers  0'
./jogak prefer net e1000
check_plan e1000 gop
cp "$JOGAK_PROFILE" "$dir/before"
for pair in 'net gop' 'display e1000' 'net ../../src' 'net linux' 'extra none'; do
    read -r service provider <<< "$pair"
    if ./jogak prefer "$service" "$provider"; then exit 1; fi
    cmp "$JOGAK_PROFILE" "$dir/before"
done
./jogak reset
check_plan e1000 virtio-gpu
for malformed in 'net=e1000' $'net=none\nnet=e1000\ndisplay=gop' $'net=e1000\ndisplay=../gop' ''; do
    printf '%s\n' "$malformed" > "$JOGAK_PROFILE"
    if ./jogak resolve; then exit 1; fi
    if ./jogak prefer net none; then exit 1; fi
done
echo 'Jogak: four provider combinations, dependency isolation and invalid profiles passed'
