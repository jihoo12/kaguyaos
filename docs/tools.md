# kaguyaOS host tools

Run these commands from the checkout root. See the [build instructions](../README.md#build-and-run) for the Jihoo 2 compiler and assembly tools.

## Build environment

The tested compiler is Jihoo 0.6.0 with tinyasm. Scripts use `JIHOO_BIN` when set, then `../jihoo2/out/dev-jihoo`, then `jihoo` on PATH. The optional guest compiler also needs a Jihoo source checkout at `JIHOO_SOURCE` or `../jihoo2`.

`nix develop` provides Clang, LLVM `ld.lld`, binutils, Python 3, QEMU and OVMF. For a manual setup, install these tools and set `OVMF_BIOS` to the firmware file. `CC` selects the assembler driver and `JIHOO_LD` selects the linker. The host tests also need a C compiler, selectable with `HOST_CC`.

| Command | Effect |
|---|---|
| `./user/build.sh` | Build the native programs into `target/jihoo-user/`. Set `KAGUYA_USER_OUTPUT` to change this directory. |
| `./user/insert.sh` | Install the programs on the disk selected by `KAGUYA_DISK_IMAGE` (default `nvme.img`). Stop QEMU first. |
| `./build.sh` | Build the EFI image in `target/kaguya/os.efi` and copy it to `esp/EFI/BOOT/BOOTX64.EFI`. |
| `./run.sh` | Rebuild the kernel, prepare native programs if the disk is missing, then start QEMU. Existing disks keep their installed programs. |
| `KAGUYA_JIHOO=selfhost ./run.sh` | [Rebuild Jihoo in the guest](linux.md#rebuild-jihoo-inside-kaguyaos). The default disk becomes `target/selfhost/nvme.img` and includes the compiler sources on first use. |
| `KAGUYA_JIHOO=system ./run.sh` | [Rebuild and boot kaguyaOS in QEMU](selfhosting.md). Build the seed and menu, populate `target/system/nvme.img` on first use, then launch QEMU. |
| `./tools/prepare-system.sh` | Prepare the same system image and EFI files without launching QEMU. Preserve the sources on an existing development disk. |
| `./run.sh --prepared-system` | Start the prepared system using QEMU and OVMF. The host compiler, assembler and linker are unnecessary for this command. |
| `./build_insert_run.sh` | Rebuild and install the programs, then run the normal kernel build and boot. |
| `./tools/build-usb-workspace.sh [SECTORS]` | Create a new [USB workspace image](hardware/usb-workspace.md) as a sparse file with an EFI menu and two GPT partitions. Requires mtools and util-linux. |
| `python3 tools/usb-workspace-smoke.py` | Test the image in disposable QEMU processes with a USB keyboard, a boot drive and an unused NVMe disk. |
| `python3 tools/install-usb.py /dev/disk/by-id/usb-…` | Check a selected Linux removable device and image. Only the explicit `--erase` option replaces partitions. |

## QEMU settings

The default machine has two CPUs, 256 MiB of RAM, VirtIO VGA, NVMe, an xHCI USB keyboard and user-mode networking with an E1000 NIC. Firmware writes go to a temporary overlay over the EFI boot directory. NVMe changes persist across boots unless you pass `-snapshot`.

| Setting | Effect |
|---|---|
| `KAGUYA_CPUS=4` | Boot four virtual CPUs |
| `KAGUYA_MEMORY=1024` | Give QEMU 1 GiB of RAM. This is the default for the selfhost and system profiles. |
| `KAGUYA_CPU=qemu64,+rdrand` | Select the default CPU model with RDRAND for Linux programs |
| `GPU=gop` | Present standard VGA hardware to exercise GOP fallback |
| `KAGUYA_SERIAL=file:serial.log` | Save serial output to a file. The default is stdio. |
| `KAGUYA_TRACE=1` | Record interrupt and CPU reset events in `qemu.log` |
| `KAGUYA_HOSTFWD=udp:127.0.0.1:5555-:5555` | Forward local UDP port 5555 to the guest. Forwarding is off by default. |

## Jogak

`./jogak` builds [the manager](../tools/jogak/main.jh) as a host program. It reads the [local package catalog](../drivers/catalog.jh) and a profile containing one name per service. The profile is data. The kernel builder uses only names returned by the catalog and never evaluates the file as shell commands.

```sh
./jogak status
./jogak prefer net none
./jogak why net
./jogak build
cat target/kaguya/jogak.profile
./jogak reset
```

The final reset applies to future builds. To check a running kernel, type `jogak status` in the guest. A previously prepared NVMe image needs the updated `init.kef` from `./user/build.sh` and `./user/insert.sh` to recognize this command.

The local preference file defaults to `target/jogak/profile`. Set `JOGAK_PROFILE` for another path. The build records the selected network and display providers in `target/kaguya/jogak.profile`. The guest reports the actual providers using [syscall 42](syscall.md#system). Isolated diagnostic and hardware shell builds always use `none` and `gop`.

A network package exports the Ethernet frame, IRQ and lifecycle functions in [net_link.jh](../drivers/net/e1000/net_link.jh). A display package provides [scanout.jh](../drivers/display/virtio-gpu/scanout.jh) with initialization, presentation and an active backend name. The kernel retains its own network protocols and software surface. The compiler receives one directory per service through `-I`. Run `bash tools/test-jogak.sh` to check the dependency graph.

`./jogak independence` reports on these two services. Packages are local Jihoo modules. Driver changes take effect after rebuilding and rebooting.

## KEF user binaries

[The linker script](../user/linker.ld) places a 32-byte header before the code. Its first four bytes are `KEF` followed by version 1. The following four little-endian 32-bit fields describe the entry offset, file offset, in-memory size and stored size. The remaining header bytes are reserved. The stored payload ends before alignment of the zero-filled BSS. The build checks the file size before insertion. [The loader](../src/jihoo/kef.jh) maps private pages and copies only the stored part.

## Disk image tool

[The host program](../tools/kef-tool/main.jh) uses the same Jihoo filesystem modules as the kernel. The following example creates a disposable image under `target/`, inserts the eight KEFs and verifies a round trip.

```sh
mkdir -p target
work="$(mktemp -d target/kef-check.XXXXXXXX)"
export KAGUYA_DISK_IMAGE="$work/nvme.img"
export KAGUYA_USER_OUTPUT="$work/user"
./user/build.sh
./user/insert.sh
tool=target/jihoo-tools/kef-tool
"$tool" check "$KAGUYA_DISK_IMAGE"
"$tool" list "$KAGUYA_DISK_IMAGE"
"$tool" extract "$KAGUYA_DISK_IMAGE" init.kef "$work/init.kef"
cmp "$work/init.kef" "$KAGUYA_USER_OUTPUT/init.kef"
"$tool" mkdir "$KAGUYA_DISK_IMAGE" projects
"$tool" insert "$KAGUYA_DISK_IMAGE" examples/hello.jh projects/hello.jh
"$tool" list "$KAGUYA_DISK_IMAGE" projects
```

With QEMU stopped, use `insert-linux IMAGE SOURCE NAME` to validate a [Linux ELF](linux.md) before installation. Use `delete IMAGE PATH` for files or `rmdir IMAGE PATH` for empty directories. The explicit `format IMAGE` operation destroys the previous filesystem. The preparation script initializes only a newly created regular file and rejects an unrecognized existing volume. Use disposable files for testing.

The standard KAGFAT16 layout has 256 slots shared by all files and directories. A 1 GiB image exposes at most 16,382 data clusters of 4 KiB each. Paths are limited to 255 bytes, file names to 21 bytes and directory names to 27 bytes. The original root file records remain readable. Directories and nested files add record kinds 2 and 3 with a parent slot reference.

The large NVMe development layout uses the distinct `KAGFATLG` signature, 1,024 slots and 65,278 data clusters (about 255 MiB) starting at sector 320. `check` recognizes both layouts. `check-large` requires a regular file containing the large layout. The destructive `format-large IMAGE` command is for a new disposable regular file of at least 522,544 sectors. There is no automatic migration. USB and RAM volumes keep the standard layout. Use matching kernel and host tools on these images.

Inserting or saving a whole file temporarily needs room for both versions. The filesystem writes the replacement chain before switching the directory entry. An early write or allocation failure leaves the previous file in place. In-place descriptor writes and shell truncation have different semantics. There is no journal or guarantee against power loss. Keep separate backups.
