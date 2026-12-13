#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
source tools/jihoo-env.sh
image="${KAGUYA_DISK_IMAGE:-nvme.img}"
destination=
output="${KAGUYA_USER_OUTPUT:-$PWD/target/jihoo-user}"
for program in init ls cat write rm ping wget edit; do
    if [[ ! -f "$output/$program.kef" ]]; then
        echo "Missing $output/$program.kef; run ./user/build.sh first" >&2
        exit 1
    fi
done
if [[ "${KAGUYA_JIHOO:-}" == system && ! -e "$image" && ! -L "$image" ]]; then
    # A failed first install must not leave an apparently ready disk behind.
    destination="$image"
    parent="$(dirname -- "$image")"
    mkdir -p -- "$parent"
    scratch="$(mktemp -d "$parent/.system.XXXXXXXX")"
    trap 'rm -f -- "$scratch/new.img"; rmdir -- "$scratch"' EXIT
    image="$scratch/new.img"
fi
bash tools/prepare-image.sh "$image"
for program in init ls cat write rm ping wget edit; do
    target/jihoo-tools/kef-tool insert "$image" "$output/$program.kef" "$program.kef"
done
if [[ -n "${KAGUYA_BUSYBOX:-}" ]]; then
    target/jihoo-tools/kef-tool insert-linux "$image" "$KAGUYA_BUSYBOX" busybox
fi
case "${KAGUYA_JIHOO:-0}" in
    1|selfhost|system) bash tools/install-jihoo.sh "$image" ;;
esac
if [[ -n "${destination:-}" ]]; then
    # Publish without overwriting a file that appeared during the build.
    ln -T -- "$image" "$destination"
    image="$destination"
fi
printf 'All programs inserted into %s\n' "$image"
