#!/usr/bin/env bash
# Add the kernel source tree to a development image with Jihoo already installed.
set -euo pipefail
cd "$(dirname "$0")/.."
source tools/jihoo-env.sh
image="${1:?Expected a prepared large development image}"
tool=target/jihoo-tools/kef-tool
"$tool" check-large "$image"
plan="$(./jogak resolve)"
mapfile -t selection <<< "$plan"
net="${selection[0]#net=}"
display="${selection[1]#display=}"

shopt -s globstar nullglob
install_sources() {
    local source=$1 target=$2 dir dest file
    for dir in "$source"/**/; do
        dest="$target/${dir#"$source"/}"
        "$tool" mkdir "$image" "${dest%/}"
        for file in "$dir"*.jh "$dir"*.S; do
            "$tool" insert "$image" "$file" "$dest${file##*/}"
        done
    done
}

mkdir -p target/guest-jihoo
python3 tools/kernel-probe.py target/guest-jihoo/probe.S nvme-shell /build
printf 'net=%s\ndisplay=%s\n' "$net" "$display" > target/guest-jihoo/jogak.profile
install_sources src/jihoo /src
"$tool" insert "$image" target/guest-jihoo/probe.S /src/probe.S
"$tool" insert "$image" target/guest-jihoo/jogak.profile /src/jogak.profile
"$tool" insert "$image" LICENSE /src/LICENSE
"$tool" mkdir "$image" /drivers
install_sources "drivers/net/$net" /drivers/net
install_sources "drivers/display/$display" /drivers/display
"$tool" mkdir "$image" /tools
install_sources tools/guest-asm /tools/guest-asm
