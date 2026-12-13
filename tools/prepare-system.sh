#!/usr/bin/env bash
# Build the recovery kernel and menu. Populate the development disk once.
set -euo pipefail
cd "$(dirname "$0")/.."
export KAGUYA_JIHOO=system
source tools/jihoo-env.sh
image="$KAGUYA_DISK_IMAGE"
bash build.sh
bash tools/build-system-menu.sh
if [[ -e "$image" || -L "$image" ]]; then
    bash tools/build-kef-tool.sh
    target/jihoo-tools/kef-tool check-large "$image"
else
    KAGUYA_USER_OUTPUT="$PWD/target/jihoo-kernel/nvme-shell/user" bash user/insert.sh
fi
esp=target/system/esp
mkdir -p "$esp/EFI/BOOT" "$esp/EFI/KAGUYA"
cp target/system-menu/BOOTX64.EFI "$esp/EFI/BOOT/BOOTX64.EFI"
cp target/kaguya/os.efi "$esp/EFI/KAGUYA/SEED.EFI"
cp target/kaguya/jogak.profile target/system/jogak.profile
printf 'System disk ready at %s. Start it with ./run.sh --prepared-system\n' "$image"
