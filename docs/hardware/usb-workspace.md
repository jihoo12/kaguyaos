# kaguyaOS USB workspace

[한국어 부팅 안내](usb-quickstart.ko.md) · [Boot menu](../screenshots/usb-menu.png) · [Editor](../screenshots/usb-hangul.png) · [After a cold boot](../screenshots/usb-reboot.png)

The workspace is an experimental offline environment for notes and Jihoo development. A single USB drive holds a UEFI menu, three EFI applications, native tools and your files. The firmware must allow unsigned x86_64 EFI applications. Boot through the one-time UEFI menu. No firmware entry or internal disk installation is required.

## First boot

Use one direct USB 2.0 mass storage drive and a boot-protocol USB keyboard. Connect both to root ports of the same xHCI controller before starting the machine. Disconnect other USB storage devices. The temporary shell stops at the first boot keyboard, so use the wired keyboard alone for that test if a wireless receiver also advertises a keyboard. The workspace accepts input from multiple boot keyboards on the selected controller.

From Linux, run `python3 tools/usb-ports.py` to check the currently connected devices. Optionally add a whole USB disk link to check a specific drive, or `--controller 1` if you built for that controller. The tool checks active interfaces in sysfs without opening a disk. A pass only describes the port layout visible to Linux. Firmware boot, keyboard input and files on the drive still need testing.

| Key | What happens | How to exit |
| --- | --- | --- |
| Enter or 1 | The [firmware diagnostic](README.md#1-check-the-firmware-handoff) reports GOP and memory information and stops before driver initialization. | Reset or power off at `HARDWARE TEST READY`. |
| 2 | The [diskless shell](README.md#2-try-the-diskless-shell) tests keyboard input in a temporary 8 MiB filesystem. Try `ls` and `cat welcome.txt`. | Type `shutdown`. |
| 3 | The workspace tries to mount the boot drive's KAGUYA partition and starts a ring-3 shell. | Type `sync`, check the response and type `shutdown`. Leave the drive connected until power-off. |
| Esc | Return to the firmware. | Choose another boot option. |

Start with options 1 and 2. In option 3, check for **USB workspace** and run `df`. The first word should be `usb`. If it is `ram`, the session is temporary and files disappear on shutdown.

## Use the workspace

```text
df
cat welcome.txt
cd work
edit notes.txt
cat notes.txt
run main.jh Jihoo
jihoo build --freestanding main.jh -o hello
./hello Jihoo > greeting
cat greeting
sync
shutdown
```

The editor starts in English. Press **Ctrl-K** for Korean two-set input. Typing `gksrmf` produces 한글. Press Ctrl-K again to return to English. Ctrl-S saves and Ctrl-Q quits. The editor supports ASCII, modern Hangul syllables and compatibility jamo in UTF-8, up to 512 KiB per file. Press Ctrl-G and enter a line number to jump to it. Page Up and Page Down move by one screen. Use ASCII names. The shell command line uses the US layout. After a cold boot, try `cat work/notes.txt` and `work/hello again`.

The compiler and optional BusyBox run using the [static Linux ELF compatibility layer](../linux.md). Try `ls -1 | sort` with BusyBox. The USB profile has no networking, NVMe driver initialization, timer interrupts or secondary CPUs. The scheduler polls the USB controller and reads a calibrated timestamp counter. One core can stay busy. A program that never yields can monopolize the CPU. Ctrl-C during a blocking terminal read or sleep can still interrupt a Linux program. Use trusted programs and keep copies of important work.

## Build and test without a device

Set up [Jihoo 2 and the build tools](../tools.md#build-environment). The image builder also needs mtools and util-linux including `sfdisk`. Installer tests and kernel updates use `fsck.fat` from dosfstools. The default sparse image is 256 MiB and works in QEMU.

```sh
./tools/build-usb-workspace.sh
python3 tools/test-usb-install.py
python3 tools/test-usb-ports.py
python3 tools/usb-menu/smoke.py
python3 tools/usb-workspace-smoke.py
```

The image is `target/usb-workspace/kaguya-usb.img`. Each build replaces this file with a fresh one. The default build includes the compiler and library from `../jihoo2` and `work/main.jh`. Set `KAGUYA_JIHOO=0` to omit them, or `KAGUYA_BUSYBOX=/path/to/static/busybox` to add your own x86_64 Linux executable. Set `KAGUYA_XHCI_INDEX=1` at build time to select the second PCI xHCI controller instead of the first.

On Linux, launch the image in a window with `python3 tools/usb_vm.py`. By default the session is disposable. Add `--session` to create a private `target/usb-workspace/session.img` on first use and keep changes there across launches. Rebuilding the source image leaves an existing session alone. The launcher attaches only an emulated USB disk and input devices. Use `--qhd` for 2560×1440 or `--headless` for the serial console and QEMU monitor.

The smoke test uses a private sparse copy and separate QEMU processes. It exercises the menu, Korean text, pipes, power-off, reading saved files after a cold boot with reversed ports, and the compiler and BusyBox if present. It checks block write counts, a second disk, a keyboard on another controller, damaged files and metadata, and compares boot regions. Screenshots and serial logs are under `target/usb-workspace/smoke/`.

When your account can access `/dev/kvm`, add `--kvm` to the launcher or either smoke script to exercise the host CPU. This covers hardware differences in system call returns and fault handling. QEMU still emulates the devices.

Use `--large-workspace` to repeat the two workspace boots on Q35 with 32 GiB of guest RAM, 12 virtual CPUs, four xHCI controllers and two devices advertising a keyboard. The test types on a different keyboard on each boot. Secondary CPUs and other controllers stay unused by kaguyaOS.

### Rebuild the compiler on a virtual USB drive

Use a Jihoo checkout with `JIHOO_ELF_BASE` support. This creates a separate image with the compiler sources and runs the [two guest builds](../linux.md#rebuild-jihoo-inside-kaguyaos) on a disposable copy.

```sh
KAGUYA_JIHOO=selfhost ./tools/build-usb-workspace.sh
python3 tools/usb-workspace-smoke.py --selfhost
```

The test compares the files in the guest, checks the size and SHA-256 of each compiler executable on the host, then verifies them again after a cold boot. It also rebuilds the native KEFs, compares the installed offline programs and tries the rebuilt shell. The new `ping` and `wget` are in `/build`, but the USB kernel still has no networking. Screenshots and logs are in `target/selfhost/smoke/`. Add `--kvm` when available.

For an interactive session, run the following command, choose **3** and enter the same build commands in the guest. The launcher gives the VM 1 GiB of RAM and keeps changes in `target/selfhost/session.img`, separate from the ordinary USB workspace. Leave off `--session` to discard changes on exit.

```sh
python3 tools/usb_vm.py --selfhost --session
```

## Install a fresh drive from Linux

**The explicit erase step replaces every partition on the selected USB disk.** Preserve anything you need first. Use the exact whole-disk link, with no partition suffix. Unmount all its filesystems before installing. The size must match the full device because the backup GPT belongs at its last sector.

```sh
lsblk -o NAME,MODEL,SIZE,TRAN,RM,LOG-SEC,LABEL,MOUNTPOINTS
ls -l /dev/disk/by-id/usb-*
drive=/dev/disk/by-id/usb-REPLACE_WITH_THE_EXACT_WHOLE_DISK_ID
sectors=$(cat "/sys/class/block/$(basename "$(readlink -e "$drive")")/size")
./tools/build-usb-workspace.sh "$sectors"
python3 tools/install-usb.py "$drive"
```

The last command only checks the target and image. Review the model and sector count. To replace the selected USB and verify the installed bytes, use the following command once.

```sh
python3 tools/install-usb.py "$drive" --erase --readback target/usb-readback.img
python3 tools/usb-workspace-smoke.py --image target/usb-readback.img --output target/usb-readback-test
```

The installer requires a writable removable USB disk with 512-byte sectors. It checks the kernel device number, disk sequence and capacity again after exclusive open. If direct access is unavailable, it requests [UDisks OpenDevice](https://storaged.org/udisks/docs/gdbus-org.freedesktop.UDisks2.Block.html) through Python's PyGObject bindings and the desktop authentication agent. The optional readback destination must be new. It contains the verified installed regions from the USB, with a sparse gap. Use `--verify` to compare a freshly installed disk to its exact image. Editing files or rebuilding generates differences. Reinstalling destroys saved work.

## Update the kernel on a matching drive

Keep the verified installation readback as your baseline. This maintenance operation requires an exact match for the GPTs, boot area and both partitions, including all files in KAGUYA. Any edits since installation will stop the update before it writes. Keep the drive unmounted and the old image available. A power failure during a FAT update can leave the workspace unable to boot.

Build and boot a preview first. The following commands operate on regular files only.

```sh
bash tools/build-jihoo-kernel.sh usb-workspace
kernel=target/jihoo-kernel/usb-workspace/os.efi
python3 tools/install-usb.py --image target/usb-readback.img --update-workspace-efi "$kernel" \
    --preview-update target/usb-preview.img
python3 tools/usb-workspace-smoke.py --image target/usb-preview.img --output target/usb-preview-test
```

Use the updated SHA256 printed by the preview command. It covers the installed regions and excludes the unallocated gap. The following command writes the changed FAT32 sectors for `EFI/KAGUYA/WORK.EFI`, verifies the result and saves a new baseline. The menu, diagnostic, temporary shell, GPTs and KAGUYA data stay unchanged.

```sh
python3 tools/install-usb.py "$drive" --image target/usb-readback.img --update-workspace-efi "$kernel" \
    --expect-updated-sha256 REPLACE_WITH_PREVIEW_HASH --readback target/usb-updated.img
```

To update the temporary shell in the same operation, run `./tools/build-hardware-shell.sh` first. Include `--update-shell-efi target/hardware-shell/esp/EFI/BOOT/BOOTX64.EFI` in **both** installer commands. Test that combined preview and use its hash. This also updates `EFI/KAGUYA/SHELL.EFI`. It leaves the menu and diagnostic untouched.

## Storage and recovery

The disk has a protective MBR, two GPT copies, a 128 MiB FAT32 EFI partition labeled KAGUYABOOT and a 65 MiB KAGUYA data partition. KAGFAT16 exposes 16,382 data clusters of 4 KiB and 256 slots shared by files and directories. `df` reports free space and free slots. All remaining space stays unallocated. Installation writes both GPT copies, the initial boot area and both partitions. Bytes in the unallocated gap are left alone. The operation does not securely sanitize a drive.

The loader uses the [UEFI loaded image's device handle](https://uefi.org/specs/UEFI/2.11/09_Protocols_EFI_Loaded_Image.html) and [device path nodes](https://github.com/tianocore/edk2/blob/master/MdePkg/Include/Protocol/DevicePath.h) to bind the session to the boot ESP's partition GUID. The kernel checks both GPT headers, partition arrays and CRCs, KAGFAT16 geometry, parent directories, cluster chains and the shell header before enabling the workspace. It restricts filesystem I/O to the data partition and refuses formatting. The cache writes through to the device. There is no journal.

- **USB workspace unavailable** means the kernel found an unsupported boot path, an ambiguous or unusable disk, damaged metadata or an invalid shell. The message explains the failure. An embedded shell and editor run from a new RAM filesystem. No automatic repair runs.
- **No boot keyboard** means the selected controller has no working boot keyboard. Turn the machine off and check the root ports. Hubs, hotplug, native SuperSpeed storage and UAS are unsupported. The driver uses USB bulk-only SCSI, LUN 0, 512-byte sectors and 32-bit LBAs.
- **Sync failed** means the device did not confirm the flush. Keep the disk connected through shutdown. Verify the files before relying on them.

## Extract files on the host

After shutting down the guest, return to Linux and unmount any automatically mounted USB partitions. To read current files, use the same whole-disk link as before. These two actions open the drive read-only and can request access through UDisks. They do not require the original image.

```sh
bash tools/build-kef-tool.sh
python3 tools/install-usb.py "$drive" --list work
python3 tools/install-usb.py "$drive" --extract work/notes.txt recovered-notes.txt
```

For a saved image or a readable, inactive whole device, the custom filesystem can also be inspected with the Jihoo host tool directly. Use a new destination for extraction.

```sh
bash tools/build-kef-tool.sh
tool=target/jihoo-tools/kef-tool
source_disk=target/usb-readback.img
"$tool" check-usb "$source_disk"
"$tool" list-usb "$source_disk" work
"$tool" extract-usb "$source_disk" work/main.jh recovered-main.jh
```

A readback from installation only contains the original files. To recover later edits, select the current USB device with read access instead. The USB inspection commands open the source read-only. The regular image mutation commands refuse block devices.
