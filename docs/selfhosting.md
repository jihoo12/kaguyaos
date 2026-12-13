# Rebuild and boot kaguyaOS inside kaguyaOS

The QEMU system image lets you edit the kernel, rebuild it from source, reboot and use the new shell. The original kernel stays on a read-only boot volume. You can select it every time the VM starts.

[한국어 빠른 시작](selfhosting.ko.md) · [Compiler and userspace only](linux.md#rebuild-jihoo-inside-kaguyaos) · [Disk layout](tools.md#disk-image-tool)

## Prepare the system once

Start in the kaguyaOS checkout on x86-64 Linux with [the host tools](tools.md#build-environment). Use the same Jihoo 2 checkout for the host compiler and the sources installed on the guest disk. It needs `--target kaguya`, `JIHOO_ELF_BASE` and support for x86-64 COFF inputs in the tinyasm UEFI linker.

```sh
(cd ../jihoo2 && ./dev)
nix develop
unset KAGUYA_DISK_IMAGE
./tools/prepare-system.sh
./run.sh --prepared-system
```

For KVM acceleration use `KAGUYA_CPU=host ./run.sh --prepared-system -accel kvm`. The default is 1 GiB of guest RAM. A compiler rebuild needs more than the ordinary 256 MiB. The prepared launcher only needs the shell script, QEMU, OVMF and the files under `target/system/`. Set `OVMF_BIOS` to the firmware file outside the development shell.

You can also run `KAGUYA_JIHOO=system ./run.sh` to prepare and start QEMU in one command. This refreshes the host-built seed kernel and menu. Existing development disks retain their installed programs and sources.

## Build and reboot

1. Choose **1** or press **Enter** to boot the seed kernel.
2. Type `rebuild all` at the guest prompt. Wait for the byte comparison, then `Build complete in /build`.
3. Type `reboot`. Choose **2** to load `/build/os.efi` directly from NVMe.
4. Look for `Rebuilt shell`. Try the following commands.

```text
jihoo --version
ls /build
jogak status
run --kef /lib/native.jh Jihoo
df
```

![A complete Jihoo, assembler, userspace and kernel rebuild at the kaguyaOS prompt](screenshots/system-build.png)

The rebuilt shell prefers the programs in `/build` for its native commands, `jihoo`, `run` and `rebuild`. Explicit paths still work. For example, `/ls.kef` lists a directory using the original program and `/jihoo` runs the seed compiler. If the rebuilt shell is missing or cannot be loaded, the guest kernel tries the original shell. Use `reboot` and **1** to return to both the original kernel and its original tools. Use `shutdown` to finish.

## Edit and rebuild

Use `edit /src/standalone/platform.jh` to change the NVMe boot message. Press **Ctrl-G** to jump to a line number, **Ctrl-S** to save and **Ctrl-Q** to leave the editor. Run `rebuild kernel /build/jihoo3`, then reboot and choose **2**. Early boot messages also appear on the QEMU serial console.

| Guest command | Result |
|---|---|
| `rebuild compiler` | Build `/build/jihoo2` from `/compiler/main.jh`, use it to build `jihoo3`, compare both executables and print a SHA-256 digest. |
| `rebuild user /build/jihoo3` | Compile the eight native programs and `rebuild.kef` from `/user` using the installed `/lib/runtime.o`. Try `/build/init.kef` and type `exit` to leave the nested shell. |
| `rebuild kernel /build/jihoo3` | Compile the assembler, assemble the native runtime, compile the verification program, assemble all six kernel inputs and link the EFI application. |
| `rebuild all` | Rebuild Jihoo and use `jihoo3` to build the assembler, native runtime, all ten KEFs and the EFI kernel from source. |
| `rebuild all /build/jihoo3` | Repeat the entire build starting with the previously rebuilt compiler. |

The optional last argument supplies a compiler path. The default is `/jihoo`. A failed compiler comparison stops the build. The [native build tool](../user/jihoo/rebuild.jh) writes intermediates to `/build`. It links the kernel to `os-next.efi`, flushes the disk and renames it to `os.efi` only after a successful link. Other outputs are updated separately. A failed build can leave a mixture of old and new tools. The seed remains available.

## What is on the disk

- `/compiler` and `/lib` contain Jihoo 2 and the x86-64 library modules. The initial `/jihoo` is a static Linux ELF that uses the [guest ABI](linux.md#compatibility-boundaries). The rebuilt compilers and assembler also use this ABI.
- `/user` contains Jihoo KEF programs, syscall wrappers and `runtime.S`. The full build assembles the runtime from source. The installed runtime object in `/lib` supports quick standalone KEF builds.
- `/tools/guest-asm` contains [kas](../tools/guest-asm/README.md). It handles the AT&T assembly subset used by this tree. Jihoo's built-in linkers write the Linux ELF, native KEF and EFI programs.
- `/src` contains the kernel sources. The host generates `/src/probe.S` with the selected xHCI index and a reference to the guest-built `/build/verify.kef`. The kernel entry is `/src/standalone/system_shell.jh`.
- `/drivers/net` and `/drivers/display` contain the [Jogak](tools.md#jogak) providers chosen at installation. Read `/src/jogak.profile` for that selection. Host preference changes leave these guest sources in place.

The guest needs no network connection, BusyBox, Clang or external linker to rebuild. The initial compiler, installed seed programs, firmware menu and seed kernel come from the host. OVMF and the menu remain outside the guest build.

## Storage and recovery

The first install creates a separate sparse 1 GiB `target/system/nvme.img` with a large KAGFAT16 filesystem. It has about 255 MiB of data and 1,024 shared slots. The installer refuses legacy and unrecognized disks. It never reformats an existing image automatically. Keep the default disk separate from the USB workspace and ordinary NVMe disk. Use `-snapshot` to discard a session's writes when QEMU exits.

The [firmware menu](../tools/system-menu/main.jh) reads the guest kernel only for choice **2**. It requires a single whole NVMe namespace with ID 1, the large layout and a valid x86-64 UEFI application up to 32 MiB on disk and 64 MiB mapped. A missing or rejected image returns to the menu. If an experimental kernel hangs, restart QEMU and choose **1**. Both kernels need a usable NVMe filesystem. There is no journal. Keep separate backups.

Stop QEMU before working with the disk on the host. To start over while preserving the current disk, set a new path before preparing and running the system.

```sh
export KAGUYA_DISK_IMAGE="$PWD/target/system/another.img"
./tools/prepare-system.sh
./run.sh --prepared-system
```

To deliberately reinstall over a development disk, use `KAGUYA_JIHOO=system ./build_insert_run.sh`. It **overwrites matching installed paths**, including edited source files. Back them up first.

## Verify in a snapshot

Start from a matching, freshly installed system image with the default drivers. The tests use disposable QEMU disks or snapshots. Add `--kvm` to the last command when available.

```sh
./tools/prepare-system.sh
bash tools/test-jihoo-guest-asm.sh
python3 tools/system-menu/smoke.py
python3 tools/gpu-smoke.py --system --cpus 4 --abi --jogak --network --require-smp --shutdown
```

The last command edits the kernel through the guest editor, builds the system, requests a cold reset and checks the changed boot message. It compares the native programs with the originals, repeats the build with the new compiler and compares both kernels byte for byte. Finally it checks that a failed kernel build preserves the working EFI, then exercises the rebuilt system. For a custom disk, add `--disk-image PATH` to the last command. The display fallback can be tested with `--backend gop`.
